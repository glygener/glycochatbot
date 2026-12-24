import CloseIcon from "@mui/icons-material/Close";
import PrintIcon from "@mui/icons-material/Print";
import RestartAltIcon from "@mui/icons-material/RestartAlt";
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Alert } from "react-bootstrap";
import "../css/chatbot.css";
import chatbotData from "../data/json/chatbotData.json";
import { printChat } from "../utils/printChat";
import { useChat } from "../utils/useChat";
import { useSession } from "../utils/useSession";
import AccessNotice from "./alert/AccessNotice";
import ChatView from "./chat/ChatView";
import Tip from "./chat/Tip";

const { widget } = chatbotData;
const touchScreen = () => window.matchMedia("(pointer: coarse)").matches;

// The other tabs on the right edge of the page now: "feedback" and "sites".
let sideTabs = [];
const listeners = new Set();
const setSideTabs = (next) => {
  sideTabs = next;
  listeners.forEach((listener) => listener());
};
const subscribe = (listener) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

/**
 * Called by GlyGen's FeedbackWidget ("feedback") and SequenceDashboard ("sites"), so that the
 * chatbot tab makes room for them while they are on the page.
 */
export function useSideTab(name) {
  useLayoutEffect(() => {
    const tab = { name };
    setSideTabs([...sideTabs, tab]);
    return () => setSideTabs(sideTabs.filter((other) => other !== tab));
  }, [name]);
}

/** Class for the next free place on the edge: below Sites, else below Feedback, else the first. */
function usePlace() {
  const names = useSyncExternalStore(subscribe, () => sideTabs).map((tab) => tab.name);
  if (names.includes("sites")) return " below-sites";
  return names.includes("feedback") ? " below-feedback" : "";
}

function Heading({ children }) {
  return (
    <header className="gg-chatbot-heading">
      <div>
        <h5 className="gg-title">{chatbotData.title}</h5>
        <p className="gg-tagline">{chatbotData.tagline}</p>
      </div>
      {children}
    </header>
  );
}

function Conversation({ session, isOpen }) {
  const chat = useChat(session.api, session.mode, { history: false, isOpen });
  return (
    <>
      <Heading>
        <div className="gg-chatbot-buttons">
          <Tip text="Print this chat or save it as a PDF">
            <span className="gg-tip-anchor">
              <button
                type="button"
                aria-label="Print chat"
                disabled={!chat.messages.length}
                onClick={(event) => printChat(event.currentTarget.closest(".gg-chatbot-heading").parentElement)}
              >
                <PrintIcon />
              </button>
            </span>
          </Tip>
          <Tip text="Start over">
            <button type="button" aria-label="Start over" onClick={chat.newChat}>
              <RestartAltIcon />
            </button>
          </Tip>
        </div>
      </Heading>
      <ChatView chat={chat} compact autoFocus={!touchScreen()} />
    </>
  );
}

/**
 * What the widget shows: one conversation, without sign-in or history, so the chatbot server
 * behind it runs in widget mode (or single_chat, which works the same for the widget).
 * isOpen: whether the visitor sees it now; a closed widget keeps its conversation.
 */
export function ChatbotPanel({ isOpen = true }) {
  const session = useSession({ inWidget: true });
  if (session.status === "ready") return <Conversation session={session} isOpen={isOpen} />;
  return (
    <>
      <Heading />
      <div className="gg-chatbot-notice">
        {session.status === "login" ? (
          <Alert variant="warning">{widget.needsSingleChat}</Alert>
        ) : (
          <AccessNotice session={session} />
        )}
      </div>
    </>
  );
}

/**
 * Chatbot tab on the right edge of the page that slides out a chat, in the style of GlyGen's
 * FeedbackWidget and used the same way: <ChatbotWidget />.
 *
 * The tab takes the next free place on the edge: below the Sites tab if the page has one, else
 * below the Feedback tab, else where the Feedback tab would be. It works this out itself; pages pass nothing.
 *
 * top: a fixed height for the closed tab instead, for example "38%".
 */
const ChatbotWidget = ({ label = "Chatbot", top }) => {
  const place = usePlace();
  const [isOpen, setIsOpen] = useState(false);
  // The chat is loaded when first opened and then kept, so closing does not lose it.
  const [wasOpened, setWasOpened] = useState(false);
  const tab = useRef(null);
  const panel = useRef(null);

  useEffect(() => {
    if (isOpen && !touchScreen()) panel.current.querySelector("textarea")?.focus({ preventScroll: true });
  }, [isOpen]);

  const toggle = () => {
    setWasOpened(true);
    setIsOpen(!isOpen);
  };

  const onKeyDown = (event) => {
    if (event.key !== "Escape" || !isOpen) return;
    setIsOpen(false);
    tab.current.focus({ preventScroll: true });
  };

  return (
    <div
      className={"gg-chatbot" + place + (isOpen ? " active" : "")}
      style={top ? { "--gg-chatbot-top": top } : undefined}
      onKeyDown={onKeyDown}
    >
      <button
        type="button"
        ref={tab}
        className="gg-chatbot-tab"
        aria-expanded={isOpen}
        aria-label={isOpen ? "Close chatbot" : label}
        onClick={toggle}
      >
        {isOpen ? <CloseIcon /> : <span>{label}</span>}
      </button>
      <div className="gg-chatbot-panel" ref={panel} role="dialog" aria-label={chatbotData.title}>
        {wasOpened && <ChatbotPanel isOpen={isOpen} />}
      </div>
    </div>
  );
};

export default ChatbotWidget;
