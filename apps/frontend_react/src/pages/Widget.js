import { useEffect, useState } from "react";
import { ChatbotPanel } from "../components/ChatbotWidget";

const framed = window.parent !== window;

/** The widget's chat on a page of its own, for the frame that public/widget.js opens on other sites. */
export default function Widget() {
  const [isOpen, setIsOpen] = useState(true);

  useEffect(() => {
    const onKey = (event) => {
      // Handled by widget.js on the page that shows the widget; carries no data.
      if (event.key === "Escape" && framed) window.parent.postMessage({ type: "glygen-chatbot:close" }, "*");
    };
    const onMessage = ({ source, data }) => {
      // widget.js says when the visitor closes and opens the widget.
      if (source === window.parent && data?.type === "glygen-chatbot:shown") setIsOpen(Boolean(data.open));
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("message", onMessage);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("message", onMessage);
    };
  }, []);

  return (
    <div className="gg-widget">
      <ChatbotPanel isOpen={isOpen} />
    </div>
  );
}
