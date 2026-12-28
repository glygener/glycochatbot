import { useCallback, useEffect, useRef, useState } from "react";
import { SINGLE_CHAT } from "../data/chatbotApi";
import { openChatId, storeOpenChatId, storeWaitingChat, waitingChat } from "../data/chatbotStorage";
import chatbotData from "../data/json/chatbotData.json";

const NEW = "new"; // the chat that starts with the first question
const CHECK = 1000; // ms between two looks at an answer that is made for an earlier page
const LONGEST = 300000; // ms, as long as the page waits for its own questions

/**
 * The open chat and, when the server keeps history, the list of chats.
 * `history: false` (single chat, widget) lists none and starts with an empty chat. After a refresh
 * it shows a question that was still waiting, with its answer, but nothing from before it.
 * `isOpen: false`: the widget is closed, so an answer that arrives now has not been seen yet.
 */
export function useChat(api, mode, { history = mode !== SINGLE_CHAT, isOpen = true } = {}) {
  const [sessions, setSessions] = useState([]);
  const [currentId, setCurrentId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [waiting, setWaiting] = useState({}); // chats with a question still being answered
  const [progress, setProgress] = useState({}); // stage and text so far of answers being made, by chat
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(history);
  const [newChats, setNewChats] = useState(0); // clicks on New chat: each puts the cursor in the question box
  const current = useRef(null); // the chat on screen, for answers that arrive later
  const awaited = useRef(new Set()); // chats whose answer this page is already waiting for
  const gone = useRef(false); // the page is closed or signed out
  const hidden = useRef({}); // number of messages before the question shown after a refresh, by chat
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

  const visible = (id, items) => items.slice(hidden.current[id] ?? 0);

  const visibleNow = useRef(isOpen);
  const unseen = useRef(null); // the chat whose answer arrived while the widget was closed

  /** The answer is there. Once the visitor sees it, a refresh starts an empty chat again. */
  const answered = useCallback(
    (id) => {
      if (history || gone.current) return; // gone: the next page shows it
      if (!visibleNow.current) unseen.current = id;
      else if (waitingChat()?.id === id) storeWaitingChat(null);
    },
    [history]
  );

  useEffect(() => {
    visibleNow.current = isOpen;
    if (!isOpen || !unseen.current) return;
    answered(unseen.current);
    unseen.current = null;
  }, [answered, isOpen]);

  const refreshList = useCallback(async () => {
    if (!history) return [];
    const list = await api.listSessions();
    setSessions(list);
    return list;
  }, [api, history]);

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  /** Shows an answer that was asked for before a refresh, or in another tab, until it is done. */
  const follow = useCallback(
    async (id, chat) => {
      if (awaited.current.has(id)) return;
      awaited.current.add(id);
      setWaiting((w) => ({ ...w, [id]: true }));
      const end = Date.now() + LONGEST;
      let problem = null;
      while (chat.pending && !gone.current) {
        const { stage, text, corrected_question } = chat.pending;
        setProgress((all) => ({ ...all, [id]: { stage, text, corrected_question } }));
        await new Promise((resolve) => setTimeout(resolve, CHECK));
        try {
          chat = await api.getChat(id);
          problem = null;
        } catch (failure) {
          problem = failure; // a short interruption is no reason to give up
          if (failure.status === 404 || failure.blocked) break;
        }
        if (Date.now() > end) break;
      }
      awaited.current.delete(id);
      if (gone.current) return;
      setWaiting((w) => ({ ...w, [id]: false }));
      setProgress(({ [id]: finished, ...others }) => others);
      if (!problem && !chat.pending) answered(id);
      if (current.current !== id) return;
      setMessages(visible(id, chat.messages));
      if (problem) setError(problem.status === 404 ? chatbotData.errors.chatGone : problem.message);
      else if (chat.messages.at(-1)?.role === "user") setError(chatbotData.errors.noAnswer);
    },
    [answered, api]
  );

  const open = useCallback(
    async (id) => {
      show(id);
      setLoading(true);
      try {
        const chat = await api.getChat(id);
        const { messages: items, pending } = chat;
        if (current.current === id) {
          // The question may not be saved yet.
          const asked = pending && items.at(-1)?.role !== "user";
          setMessages(asked ? [...items, { id: "asked", role: "user", content: pending.question }] : items);
        }
        if (pending) follow(id, chat);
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
    [api, follow, refreshList, show]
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

  // Without history, only a question that was still waiting comes back.
  useEffect(() => {
    const waited = history ? null : waitingChat();
    if (started.current || !waited) return;
    started.current = true;
    const { id, from } = waited;
    show(id);
    setLoading(true);
    api
      .getChat(id)
      .then((chat) => {
        const { messages: items, pending } = chat;
        const last = items.findLastIndex((message) => message.role === "user");
        // The question may not be saved yet, or never have arrived.
        const saved = last >= from && !(pending && items.at(-1).role !== "user");
        if (!saved && !pending) {
          answered(id);
          if (current.current === id) show(null);
          return;
        }
        hidden.current[id] = saved ? last : items.length;
        if (current.current !== id) return;
        setMessages(saved ? visible(id, items) : [{ id: "asked", role: "user", content: pending.question }]);
        follow(id, chat);
      })
      .catch((problem) => {
        if (problem.status === 404) answered(id);
        if (current.current !== id) return;
        show(null);
        if (problem.status !== 404) setError(problem.message);
      })
      .finally(() => setLoading(false));
  }, [answered, api, follow, history, show]);

  const creating = useRef(false);
  const isNew = Boolean(currentId) && !messages.length && !loading;
  const newChat = useCallback(async () => {
    setNewChats((n) => n + 1);
    if (!history) {
      show(null); // the next question starts another conversation
      storeWaitingChat(null);
      setLoading(false);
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
      const saved = shown.current.filter((message) => !/^(asked|answer)/.test(message.id)).length;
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
        awaited.current.add(id);
        if (!history && current.current === id) {
          storeWaitingChat({ id, from: (hidden.current[id] ?? 0) + saved });
        }
        const update = (news) => setProgress((all) => ({ ...all, [id]: { ...all[id], ...news } }));
        const result = await api.ask(id, question, update);
        const all = await api.getMessages(id).catch(() => null);
        answered(id);
        if (current.current === id) {
          setMessages(
            (items) => (all && visible(id, all)) ?? [...items, { id: `answer-${Date.now()}`, role: "assistant", content: result.answer }]
          );
        }
        return true;
      } catch (problem) {
        // The server saves the message about a question that failed or was over the limit (429);
        // without a connection it cannot.
        const saves = problem.status >= 500 || problem.status === 429;
        const all = id && saves ? await api.getMessages(id).catch(() => null) : null;
        const last = all?.at(-1);
        // Without a connection, also when the page is being refreshed, the server still answers.
        if (id && problem.status) answered(id);
        if (current.current !== id) return false;
        if (last?.failed && !before.has(last.id)) setMessages(visible(id, all));
        else setError(problem.message);
        return false;
      } finally {
        if (id) {
          awaited.current.delete(id);
          mark(id, false);
          setProgress(({ [id]: finished, ...others }) => others);
        }
        refreshList().catch(() => {});
      }
    },
    [answered, api, history, refreshList, setCurrent]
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
    corrected: progress[currentId]?.corrected_question, // the waiting question, if its spelling was corrected
    open,
    newChat,
    remove,
    send,
  };
}
