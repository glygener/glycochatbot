import { useState } from "react";
import { Offcanvas } from "react-bootstrap";
import AccessNotice, { noticeSubtitle } from "../components/alert/AccessNotice";
import ChatList from "../components/chat/ChatList";
import ChatView from "../components/chat/ChatView";
import LoginForm from "../components/input/LoginForm";
import Footer from "../components/navigation/Footer";
import TitleBar from "../components/navigation/TitleBar";
import PageLayout from "../components/PageLayout";
import { LOGIN, SINGLE_CHAT } from "../data/chatbotApi";
import { useChat } from "../utils/useChat";
import { useSession } from "../utils/useSession";
import WidgetDemo from "./WidgetDemo";

function Chat({ session }) {
  const { api, mode, user, signOut } = session;
  const chat = useChat(api, mode);
  const [listOpen, setListOpen] = useState(false);
  const withList = mode !== SINGLE_CHAT;

  return (
    <div className="gg-app">
      <TitleBar
        user={user}
        onSignOut={mode === LOGIN ? signOut : undefined}
        onMenu={withList ? () => setListOpen(true) : undefined}
      />
      <div className="gg-workspace">
        {withList && (
          <Offcanvas
            show={listOpen}
            onHide={() => setListOpen(false)}
            responsive="lg"
            enforceFocus={false} // or it takes the focus back from the delete dialog
            className="gg-sidebar"
            aria-label="Your chats"
          >
            <Offcanvas.Header closeButton closeVariant="white">
              <Offcanvas.Title as="h5">Chats</Offcanvas.Title>
            </Offcanvas.Header>
            <Offcanvas.Body>
              <ChatList chat={chat} onPick={() => setListOpen(false)} />
            </Offcanvas.Body>
          </Offcanvas>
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
