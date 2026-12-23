import chatbotData from "../data/json/chatbotData.json";
import Footer from "./navigation/Footer";

/** A page with centred content: sign in, register, messages, the widget's sample page. */
export default function PageLayout({ subtitle, children }) {
  return (
    <div className="gg-page">
      <main className="gg-main">
        <h1 className="gg-title">{chatbotData.title}</h1>
        {subtitle && <h2 className="gg-subtitle gg-tagline">{subtitle}</h2>}
        {children}
      </main>
      <Footer />
    </div>
  );
}
