import { useCallback, useEffect, useRef, useState } from "react";
import { SINGLE_CHAT } from "../data/chatbotApi";
import { openChatId, storeOpenChatId } from "../data/chatbotStorage";
import chatbotData from "../data/json/chatbotData.json";

const NEW = "new"; // the chat that starts with the first question

/**
 * The open chat and, when the server keeps history, the list of chats.
 * `history: false` (widget) always starts with an empty chat and lists none.
 */
export function useChat(api, mode, { history = mode !== SINGLE_CHAT } = {}) {
  const [sessions, setSessions] = useState([]);
  const [currentId, setCurrentId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [waiting, setWaiting] = useState({}); // chats with a question still being answered
  const [progress, setProgress] = useState({}); // stage and text so far of answers being made, by chat
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(history);
  const [newChats, setNewChats] = useState(0); // clicks on New chat: each puts the cursor in the question box
  const current = useRef(null); // the chat on screen, for answers that arrive later
  const shown = useRef(messages);
  shown.current = messages;

  const setCurrent = useCallback(
    (id) => {
      current.current = id;
      setCurrentId(id);
      if (history) storeOpenChatId(id);
    },
    [history]
  );

  const show = useCallback(
    (id, items = []) => {
      setCurrent(id);
      setMessages(items);
      setError(null);
    },
    [setCurrent]
  );

  const refreshList = useCallback(async () => {
    if (!history) return [];
    const list = await api.listSessions();
    setSessions(list);
    return list;
  }, [api, history]);

  const open = useCallback(
    async (id) => {
      show(id);
      setLoading(true);
      try {
        const items = await api.getMessages(id);
        if (current.current === id) setMessages(items);
      } catch (problem) {
        if (current.current !== id) return;
        if (problem.status === 404) {
          show(null);
          refreshList().catch(() => {});
        }
        setError(problem.status === 404 ? chatbotData.errors.chatGone : problem.message);
      } finally {
        if (current.current === id || current.current === null) setLoading(false);
      }
    },
    [api, refreshList, show]
  );

  // After a refresh, open the chat that was open, otherwise the one at the top of the list.
  // Never creates one.
  const started = useRef(false);
  useEffect(() => {
    if (started.current || !history) return;
    started.current = true;
    refreshList()
      .then((list) => {
        if (list.length && current.current === null) {
          const last = list.find((session) => session.session_id === openChatId());
          return open((last ?? list[0]).session_id);
        }
        setLoading(false);
      })
      .catch((problem) => {
        setError(`Could not load your chats. ${problem.message}`);
        setLoading(false);
      });
  }, [history, open, refreshList]);

  const creating = useRef(false);
  const isNew = Boolean(currentId) && !messages.length && !loading;
  const newChat = useCallback(async () => {
    setNewChats((n) => n + 1);
    if (!history) {
      show(null); // the next question starts another conversation
      return;
    }
    // The open chat is still empty: use that one. So a double click starts one chat, not two.
    if (creating.current || isNew) return;
    creating.current = true;
    try {
      const { session_id: id } = await api.createSession();
      show(id);
      setLoading(false);
      await refreshList();
    } catch (problem) {
      setError(problem.message);
    } finally {
      creating.current = false;
    }
  }, [api, history, isNew, refreshList, show]);

  const remove = useCallback(
    async (id) => {
      try {
        await api.deleteSession(id);
      } catch (problem) {
        if (problem.status !== 404) {
          setError(problem.message);
          return;
        }
      }
      if (current.current === id) {
        show(null);
        setLoading(false);
      }
      await refreshList().catch(() => {});
    },
    [api, refreshList, show]
  );

  /** Resolves to true when answered; on false the question can be sent again. */
  const send = useCallback(
    async (question) => {
      let id = current.current;
      const before = new Set(shown.current.map((message) => message.id));
      const mark = (key, on) => setWaiting((w) => ({ ...w, [key]: on }));
      setError(null);
      setMessages((items) => [...items, { id: `asked-${Date.now()}`, role: "user", content: question }]);
      try {
        if (!id) {
          mark(NEW, true);
          try {
            id = (await api.createSession()).session_id;
          } finally {
            mark(NEW, false);
          }
          if (current.current === null) {
            setCurrent(id);
          }
        }
        mark(id, true);
        const update = (news) => setProgress((all) => ({ ...all, [id]: { ...all[id], ...news } }));
        const result = await api.ask(id, question, update);
        const saved = await api.getMessages(id).catch(() => null);
        if (current.current === id) {
          setMessages(
            (items) => saved ?? [...items, { id: `answer-${Date.now()}`, role: "assistant", content: result.answer }]
          );
        }
        return true;
      } catch (problem) {
        // The server saves the message about a failed question; without a connection it cannot.
        const saved = id && problem.status >= 500 ? await api.getMessages(id).catch(() => null) : null;
        const last = saved?.at(-1);
        if (current.current !== id) return false;
        if (last?.failed && !before.has(last.id)) setMessages(saved);
        else setError(problem.message);
        return false;
      } finally {
        if (id) {
          mark(id, false);
          setProgress(({ [id]: finished, ...others }) => others);
        }
        refreshList().catch(() => {});
      }
    },
    [api, refreshList, setCurrent]
  );

  return {
    sessions,
    currentId,
    messages,
    error,
    loading,
    newChats,
    thinking: Boolean(waiting[currentId ?? NEW]),
    stage: progress[currentId]?.stage,
    partial: progress[currentId]?.text ?? "",
    open,
    newChat,
    remove,
    send,
  };
}
