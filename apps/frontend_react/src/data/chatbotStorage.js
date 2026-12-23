// The browser keeps only two values, the same ones as the Streamlit app: the signed-in
// username (login mode, until Log out) and a random id for this browser.
const USERNAME = "glyco_username";
const BROWSER_ID = "glyco_browser_id";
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

export function storeUsername(username) {
  try {
    if (username) localStorage.setItem(USERNAME, username);
    else localStorage.removeItem(USERNAME);
  } catch {
    // Storage blocked: the user stays signed in for this page only.
  }
}
