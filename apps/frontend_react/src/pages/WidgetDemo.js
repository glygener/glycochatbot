import ChatbotWidget from "../components/ChatbotWidget";
import PageLayout from "../components/PageLayout";

/** A sample page with the chat widget: the home page when CHAT_ACCESS_MODE is "widget". */
export default function WidgetDemo() {
  return (
    <PageLayout>
      <div className="gg-panel gg-panel-wide">
        <p className="mb-0">
          Open the <strong>Chatbot</strong> tab on the right edge of this page to ask a question about
          glycobiology. The conversation stays open while you use the page and starts fresh after a refresh.
        </p>
      </div>
      <ChatbotWidget />
    </PageLayout>
  );
}
