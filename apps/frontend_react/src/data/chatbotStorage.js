// The browser keeps only two values, the same ones as the Streamlit app: the signed-in
// username (login mode, until Sign out) and a random id for this browser. Each tab also remembers
// the id of its open chat, for a page refresh; it is gone when the tab closes. Single chat and the
// widget remember a chat only while its question is waiting for an answer.
const USERNAME = "glyco_username";
const BROWSER_ID = "glyco_browser_id";
const OPEN_CHAT = "glyco_open_chat";
const WAITING = "glyco_waiting_chat";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let temporaryId = null; // used for this page when the browser blocks storage

function newId() {
  // crypto.randomUUID only exists on https and localhost pages.
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40; // version 4
  b[8] = (b[8] & 0x3f) | 0x80; // RFC 4122 variant
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return [h.slice(0, 8), h.slice(8, 12), h.slice(12, 16), h.slice(16, 20), h.slice(20)].join("-");
}

export function browserId() {
  try {
    let id = localStorage.getItem(BROWSER_ID);
    if (!UUID.test(id ?? "")) {
      id = newId();
      localStorage.setItem(BROWSER_ID, id);
    }
    return id;
  } catch {
    temporaryId ??= newId();
    return temporaryId;
  }
}

export function storedUsername() {
  try {
    return localStorage.getItem(USERNAME);
  } catch {
    return null;
  }
}

export function openChatId() {
  try {
    return sessionStorage.getItem(OPEN_CHAT);
  } catch {
    return null;
  }
}

export function storeOpenChatId(id) {
  try {
    if (id) sessionStorage.setItem(OPEN_CHAT, id);
    else sessionStorage.removeItem(OPEN_CHAT);
  } catch {
    // Storage blocked: a refresh opens the latest chat.
  }
}

/** { id, from }: the chat with a question that is waiting, and how many messages were before it. */
export function waitingChat() {
  try {
    const { id, from } = JSON.parse(sessionStorage.getItem(WAITING)) ?? {};
    return typeof id === "string" && /^[\w-]+$/.test(id) ? { id, from: Number(from) || 0 } : null;
  } catch {
    return null;
  }
}

export function storeWaitingChat(chat) {
  try {
    if (chat) sessionStorage.setItem(WAITING, JSON.stringify(chat));
    else sessionStorage.removeItem(WAITING);
  } catch {
    // Storage blocked: a refresh starts an empty chat.
  }
}

export function storeUsername(username) {
  if (!username) storeOpenChatId(null);
  try {
    if (username) localStorage.setItem(USERNAME, username);
    else localStorage.removeItem(USERNAME);
  } catch {
    // Storage blocked: the user stays signed in for this page only.
  }
}
