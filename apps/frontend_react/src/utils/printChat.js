import chatbotData from "../data/json/chatbotData.json";

const PRINTING = "gg-print-chat"; // class of <html>; see "Print" in css/chatbot.css

/**
 * Prints only the conversation inside `container`, for the widget: it is part of another page,
 * which should not be printed with it. The page prints a copy that is removed afterwards.
 */
export function printChat(container) {
  document.querySelector(".gg-print-copy")?.remove();
  const copy = document.createElement("div");
  copy.className = "gg-print-copy";
  const title = document.createElement("h1");
  title.className = "gg-title";
  title.textContent = chatbotData.title;
  const chat = document.createElement("div");
  chat.className = "gg-chat";
  chat.append(container.querySelector(".gg-messages").cloneNode(true));
  copy.append(title, chat);
  document.body.append(copy);
  document.documentElement.classList.add(PRINTING);
  window.addEventListener(
    "afterprint",
    () => {
      document.documentElement.classList.remove(PRINTING);
      copy.remove();
    },
    { once: true }
  );
  window.print();
}
