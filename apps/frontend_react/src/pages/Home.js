import { useEffect, useState } from "react";
import { Offcanvas } from "react-bootstrap";
import AccessNotice, { noticeSubtitle } from "../components/alert/AccessNotice";
import ChatList from "../components/chat/ChatList";
import ChatView from "../components/chat/ChatView";
import Tip from "../components/chat/Tip";
import LoginForm from "../components/input/LoginForm";
import Footer from "../components/navigation/Footer";
import TitleBar from "../components/navigation/TitleBar";
import PageLayout from "../components/PageLayout";
import { LOGIN, SINGLE_CHAT } from "../data/chatbotApi";
import { useChat } from "../utils/useChat";
import { useSession } from "../utils/useSession";
import WidgetDemo from "./WidgetDemo";

/** GlyGen's arrow next to the filters of its list pages (images/icons/arrowLeftIcon.svg). */
const Arrow = ({ right }) => (
  <svg width="20" height="30" viewBox="0 0 20 30" fill="currentColor" aria-hidden="true">
    <path d={right ? "M5 6v18l11-9z" : "M15 6v18L4 15z"} />
  </svg>
);

function Chat({ session }) {
  const { api, mode, user, signOut } = session;
  const chat = useChat(api, mode);
  const [listOpen, setListOpen] = useState(false); // small screens: over the page
  const [sidebar, setSidebar] = useState(true); // wide screens: next to the conversation
  const withList = mode !== SINGLE_CHAT;

  // The chat list is printed only when it is on the screen. Paper is narrower than most
  // windows, so the print styles cannot tell by the width; also covers the browser's own Print.
  useEffect(() => {
    const beforePrint = () => {
      const visible = withList && sidebar && window.matchMedia("(min-width: 992px)").matches;
      document.body.classList.toggle("gg-print-list", visible);
    };
    window.addEventListener("beforeprint", beforePrint);
    return () => window.removeEventListener("beforeprint", beforePrint);
  }, [withList, sidebar]);

  // Phones have no room for the footer below the question box: it is in the menu with the chats or,
  // without one, goes when the conversation starts (css/chat.css).
  const footerAway = withList || chat.messages.length > 0;

  return (
    <div className={footerAway ? "gg-app gg-footer-away" : "gg-app"}>
      <TitleBar
        user={user}
        onSignOut={mode === LOGIN ? signOut : undefined}
        onMenu={withList ? () => setListOpen(true) : undefined}
        onPrint={() => window.print()}
        canPrint={chat.messages.length > 0}
      />
      <div className="gg-workspace">
        {withList && (
          <Offcanvas
            id="gg-sidebar"
            show={listOpen}
            onHide={() => setListOpen(false)}
            responsive="lg"
            enforceFocus={false} // or it takes the focus back from the delete dialog
            className={sidebar ? "gg-sidebar" : "gg-sidebar closed"}
            aria-label="Your chats"
          >
            <Offcanvas.Header closeButton closeVariant="white">
              <Offcanvas.Title as="h5">Chats</Offcanvas.Title>
            </Offcanvas.Header>
            <Offcanvas.Body>
              <ChatList chat={chat} onPick={() => setListOpen(false)} />
            </Offcanvas.Body>
            <Footer />
          </Offcanvas>
        )}
        {withList && (
          <Tip text={sidebar ? "Hide chats" : "Show chats"} placement="right">
            <button
              type="button"
              className="gg-sidebar-opener"
              aria-controls="gg-sidebar"
              aria-expanded={sidebar}
              aria-label="Chat list"
              onClick={() => setSidebar(!sidebar)}
            >
              <Arrow right={!sidebar} />
            </button>
          </Tip>
        )}
        <main className="gg-chat-main">
          {mode === LOGIN && (
            <div className="gg-greeting">
              <h2 className="gg-title">Hello, {user.first_name}!</h2>
            </div>
          )}
          <ChatView chat={chat} autoFocus={!window.matchMedia("(pointer: coarse)").matches} />
        </main>
      </div>
      <Footer />
    </div>
  );
}

export default function Home() {
  const session = useSession();
  if (session.status === "widget") return <WidgetDemo />;
  if (session.status === "ready") {
    // Another user or mode starts from a clean page.
    return <Chat key={`${session.mode}:${session.user?.username ?? ""}`} session={session} />;
  }
  return (
    <PageLayout subtitle={noticeSubtitle(session)}>
      {session.status === "login" ? <LoginForm onSignIn={session.signIn} /> : <AccessNotice session={session} />}
    </PageLayout>
  );
}
