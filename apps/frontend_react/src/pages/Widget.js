import { useEffect } from "react";
import { ChatbotPanel } from "../components/ChatbotWidget";

const framed = window.parent !== window;

/** The widget's chat on a page of its own, for the frame that public/widget.js opens on other sites. */
export default function Widget() {
  useEffect(() => {
    const onKey = (event) => {
      // Handled by widget.js on the page that shows the widget; carries no data.
      if (event.key === "Escape" && framed) window.parent.postMessage({ type: "glygen-chatbot:close" }, "*");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="gg-widget">
      <ChatbotPanel />
    </div>
  );
}
