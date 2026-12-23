// Settings that can change without rebuilding: the web server answers /config.json from
// its environment (CHAT_UI_MODE).
export const UI_PAGE = "page"; // the home page is the chatbot
export const UI_WIDGET = "widget"; // the home page is a sample page with the chat widget

export async function loadConfig() {
  try {
    const response = await fetch("/config.json", { cache: "no-store" });
    const { uiMode } = await response.json();
    return { uiMode: uiMode === UI_WIDGET ? UI_WIDGET : UI_PAGE };
  } catch {
    return { uiMode: UI_PAGE };
  }
}
