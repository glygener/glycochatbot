import SendIcon from "@mui/icons-material/Send";
import { useEffect, useRef, useState } from "react";
import { Alert, Spinner } from "react-bootstrap";
import chatbotData from "../../data/json/chatbotData.json";
import "../../css/chatbot.css";
import Message from "./Message";
import Tip from "./Tip";

const { welcome } = chatbotData;

/** The conversation and the question box; used by the full page and by the widget. */
export default function ChatView({ chat, autoFocus = false, compact = false }) {
  const { currentId, newChats, messages, thinking, loading, error, send } = chat;
  const [draft, setDraft] = useState("");
  const scroller = useRef(null);
  const input = useRef(null);
  const empty = !messages.length && !loading && !thinking;

  useEffect(() => {
    if (autoFocus) input.current?.focus({ preventScroll: true });
  }, [autoFocus, currentId, newChats]);

  // While waiting, keep the new question in view. When an answer arrives or a chat opens, show
  // the last question in the flow of the conversation: the end of the previous answer above it,
  // the start of its own answer below.
  useEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const questions = box.querySelectorAll('[data-role="user"]');
    const last = questions[questions.length - 1];
    if (thinking || !last) box.scrollTop = box.scrollHeight;
    else {
      const above = box.clientHeight / 4;
      box.scrollTop += last.getBoundingClientRect().top - box.getBoundingClientRect().top - above;
    }
  }, [messages, thinking]);

  useEffect(() => {
    if (error && scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;
  }, [error]);

  // The box grows with the text, up to the height set in chatbot.css.
  useEffect(() => {
    const box = input.current;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + 2}px`;
  }, [draft]);

  async function submit(event) {
    event?.preventDefault();
    const question = draft.trim();
    if (!question || thinking) return;
    setDraft("");
    // Phones: close the on-screen keyboard so the answer has room.
    if (window.matchMedia("(pointer: coarse)").matches) input.current.blur();
    const answered = await send(question);
    if (!answered) setDraft((text) => text || question); // ready to send again
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  }

  return (
    <section className="gg-chat" aria-label="Chat">
      <div className="gg-messages" ref={scroller}>
        <div className="gg-column" role="log" aria-busy={thinking}>
          {empty && (
            <div className="gg-welcome">
              {!compact && <h2 className="gg-tagline">{chatbotData.tagline}</h2>}
              <p>{welcome.text}</p>
              <p>
                Example(s):{" "}
                {welcome.examples.map((text, i) => (
                  <span key={text}>
                    {i > 0 && ", "}
                    <button
                      type="button"
                      className="gg-link-button"
                      onClick={() => {
                        setDraft(text);
                        input.current.focus();
                      }}
                    >
                      {text}
                    </button>
                  </span>
                ))}
              </p>
            </div>
          )}
          {messages.map((message) => (
            <Message key={message.id} role={message.role} content={message.content} />
          ))}
          {(thinking || (loading && !messages.length)) && (
            <div className="gg-thinking" role="status">
              <Spinner size="sm" /> {thinking ? "Thinking..." : "Loading..."}
            </div>
          )}
          {error && <Alert variant="danger">{error}</Alert>}
        </div>
      </div>
      <form
        className="gg-ask"
        onSubmit={submit}
        onMouseDown={(event) => {
          // A click next to the question box is meant for the box.
          if (event.target.closest("textarea, .gg-tip-anchor")) return;
          event.preventDefault();
          input.current.focus();
        }}
      >
        <div className="gg-column gg-ask-row">
          <textarea
            ref={input}
            rows={1}
            value={draft}
            placeholder="Ask a question..."
            aria-label="Ask a question"
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
          />
          <Tip text="Send" placement="top">
            <span className="gg-tip-anchor">
              <button type="submit" className="gg-send" aria-label="Send" disabled={!draft.trim() || thinking}>
                <SendIcon fontSize="small" />
              </button>
            </span>
          </Tip>
        </div>
      </form>
    </section>
  );
}
