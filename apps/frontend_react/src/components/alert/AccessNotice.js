import { Alert, Button, Spinner } from "react-bootstrap";
import { LOGIN } from "../../data/chatbotApi";
import chatbotData from "../../data/json/chatbotData.json";

const { blocked, errors } = chatbotData;

export function noticeSubtitle({ status, error }) {
  if (status !== "blocked") return null;
  return error.code === "browser_blocked" ? blocked.browser : blocked.username;
}

/** What to show while the chat cannot be used: loading, blocked or not available. */
export default function AccessNotice({ session }) {
  const { status, mode, error, retry, signOut } = session;
  if (status === "loading") {
    return (
      <div className="gg-thinking justify-content-center" role="status">
        <Spinner size="sm" /> Loading...
      </div>
    );
  }
  if (status === "blocked") {
    return (
      <>
        <Alert variant="warning">{error.message || blocked.default}</Alert>
        {error.code === "user_disabled" && mode === LOGIN && (
          <Button className="gg-btn-outline" onClick={signOut}>
            Sign in with a different username
          </Button>
        )}
      </>
    );
  }
  if (error.code === "page_outdated") {
    return (
      <>
        <Alert variant="warning">{error.message}</Alert>
        <Button className="gg-btn-outline" onClick={() => window.location.reload()}>
          Refresh
        </Button>
      </>
    );
  }
  return (
    <>
      <Alert variant="danger">{error.code === "too_many_requests" ? error.message : errors.unavailable}</Alert>
      <Button className="gg-btn-outline" onClick={retry}>
        Try again
      </Button>
    </>
  );
}
