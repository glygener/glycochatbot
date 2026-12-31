// A stand-in for the backend, to work on the interface without a database or LLM calls.
//   npm run mock                          (port 8010, login mode, user "demo")
//   MOCK_MODE=single_chat npm run mock
//   MOCK_STREAMING=true npm run mock       (answers are shown while they are written)
//   GLYGEN_CHATBOT_API_URL=http://127.0.0.1:8010 npm start
//   INTERFACE_TOKEN=abc npm run mock       (the requests before sign-in need this token; npm start too)
// PUT /mock/mode/browser_history (or login, single_chat, widget) switches the mode while it runs. Usernames: "demo" works,
// "off" is disabled. "Understood as" is shown for typos in common words (orgnisms, kitin)
// and lost hyphens (Nglycan). Questions with "busy" or "fail" return those errors. Kept in memory only.
import { randomUUID } from "node:crypto";
import { createServer } from "node:http";

let mode, widget;
function setMode(name) {
  widget = name === "widget"; // like the backend: single_chat with another home page
  mode = widget ? "single_chat" : name;
}
setMode(process.env.MOCK_MODE || "login");
const STREAMING = process.env.MOCK_STREAMING === "true";
const DELAY = Number(process.env.MOCK_DELAY || 1500);
const users = { demo: { first_name: "Demo", last_name: "User" }, off: { first_name: "Off", last_name: "User" } };
const tokens = new Map(); // token -> { mode, owner }
const chats = []; // newest first

const ANSWER = `**N-glycans** are attached to **asparagine** in the sequence *Asn-X-Ser/Thr* **[Book 1, Ch. 9]**.

1. **Precursor:** Glc₃Man₉GlcNAc₂ is built on dolichol phosphate.
2. **Transfer:** oligosaccharyltransferase moves it to the protein.
3. **Processing:** about ~70 to ~90% is trimmed and extended in the Golgi.

| Type | Core | Antennae |
|---|---|---|
| Oligomannose | Man₃GlcNAc₂ | Only mannose |
| Complex | Man₃GlcNAc₂ | GlcNAc, Gal, Neu5Ac |
| Hybrid | Man₃GlcNAc₂ | Both kinds |

- Common core shared by all three types.
- Found on most secreted and membrane proteins.

---
**Sources:**
- **Book 1:** *Essentials of Glycobiology, Fourth Edition*, Chapter 9: N-Glycans
  https://www.ncbi.nlm.nih.gov/books/NBK579964/

**Related chapters:**
- *Essentials of Glycobiology, Fourth Edition*, Chapter 39: Bacterial and Viral Infections
  https://www.ncbi.nlm.nih.gov/books/NBK579978/`;

// Words that a typo is compared with; the backend uses the words of the books and asks a language model.
const WORDS = `about added antigen antigens attached between binding biosynthesis blood cancer cells chitin
chitosan comparison complex describe difference different disease diseases dolichol enzyme enzymes example
explain fucose function functions galactose galectin galectins glucose glycan glycans glycoprotein
glycoproteins glycosylation heparan heparin human humans hyaluronan important infection lectin lectins
linkage mammals mannose mucin mucins organism organisms pathway plants protein proteins receptor receptors
selectin selectins sialic sialidase siglec siglecs structure structures sugar sugars sulfate symptoms
synthesis synthesized treatment types virus viruses where which`.split(/\s+/);

/** One letter added, missing or wrong, or two swapped. */
function oneTypo(word, right) {
  if (Math.abs(word.length - right.length) > 1 || [`${right}s`, `${right}d`].includes(word) || [`${word}s`, `${word}d`].includes(right)) return false;
  let n = 0;
  while (n < word.length && word[n] === right[n]) n++;
  const [a, b] = [word.slice(n), right.slice(n)];
  return a.slice(1) === b || a === b.slice(1) || a.slice(1) === b.slice(1) || (a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2));
}

/** Spelling and hyphens corrected as by the backend, roughly; follow-ups are not completed on the page. */
const corrected = (question) =>
  question
    .replace(/\b([NO])(?=(glyc|linked|acetyl|GlcNAc|GalNAc)\w*)/g, "$1-")
    .replace(/[a-z]{5,}/gi, (word) => {
      const small = word.toLowerCase();
      const right = small === "kitin" ? "chitin" : !WORDS.includes(small) && WORDS.find((known) => oneTypo(small, known));
      return right ? (/^[A-Z]/.test(word) ? right[0].toUpperCase() + right.slice(1) : right) : word;
    });

class Refused extends Error {
  constructor(status, detail) {
    super();
    Object.assign(this, { status, detail });
  }
}
const user = (name) => ({ user_id: name, username: name, ...users[name], is_enabled: true });
function signIn(owner, details) {
  const access_token = randomUUID();
  tokens.set(access_token, { mode, owner });
  return { access_token, token_type: "bearer", user: details };
}
const nobody = { user_id: null, username: null, first_name: null, last_name: null, is_enabled: true };

function login({ username = "" }) {
  username = username.trim().toLowerCase(); // as the backend does
  if (mode !== "login") throw new Refused(403, { code: "login_off", message: "This chatbot does not use usernames." });
  if (username === "off") {
    throw new Refused(403, { code: "user_disabled", message: "The username @off is not enabled for the GlyGen Chatbot yet." });
  }
  if (!users[username]) throw new Refused(401, { code: "user_not_found", message: "We could not find that username." });
  return signIn(username, user(username));
}

async function handle(method, path, body, token, onProgress) {
  let m;
  if (method === "PUT" && (m = path.match(/^\/mock\/mode\/(\w+)$/))) {
    setMode(m[1]);
    return { mode, widget };
  }
  const beforeSignIn = /^\/chatbot_api\/auth\/(mode|login|register|browser)$/.test(path);
  if (beforeSignIn && process.env.INTERFACE_TOKEN && token !== process.env.INTERFACE_TOKEN) {
    throw new Refused(403, { code: "page_outdated", message: "This page is out of date. Please refresh it." });
  }
  if (path === "/chatbot_api/auth/mode") return { mode, show_history: mode !== "single_chat", widget, streaming: STREAMING };
  if (path === "/chatbot_api/auth/login") return login(body);
  if (path === "/chatbot_api/auth/register") {
    if (!/^\w{3,32}$/.test(body.username)) throw new Refused(400, "Username must be 3–32 characters and use only letters, numbers, or underscore.");
    body.username = body.username.toLowerCase();
    if (users[body.username]) throw new Refused(400, "Username is already taken.");
    users[body.username] = { first_name: body.first_name, last_name: body.last_name };
    return login(body);
  }
  if (path === "/chatbot_api/auth/browser") {
    if (mode === "login") throw new Refused(403, { code: "browser_access_off", message: "This chatbot requires signing in with a username." });
    return signIn(body.browser_id, nobody);
  }

  const who = tokens.get(token);
  if (!who || who.mode !== mode) throw new Refused(401, "Please reload the page.");
  if (path === "/chatbot_api/auth/me") return who.mode === "login" ? user(who.owner) : nobody; // Streamlit
  const mine = (id) => {
    const chat = chats.find((c) => c.id === id && c.owner === who.owner && c.mode === mode);
    if (!chat) throw new Refused(404, "Session not found.");
    return chat;
  };
  if (path === "/chatbot_api/sessions/create") {
    const chat = { id: randomUUID(), owner: who.owner, mode, messages: [], created_at: new Date().toISOString() };
    chats.unshift(chat);
    return { session_id: chat.id, created_at: chat.created_at };
  }
  if (path === "/chatbot_api/sessions/list") {
    if (mode === "single_chat") return [];
    return chats
      .filter((c) => c.owner === who.owner && c.mode === mode)
      .map((c) => ({ session_id: c.id, created_at: c.created_at, preview: c.messages[0]?.content ?? "New chat" }));
  }
  if ((m = path.match(/^\/chatbot_api\/sessions\/([\w-]+)\/messages$/))) {
    const { messages, pending = null } = mine(m[1]);
    return { session_id: m[1], messages, pending };
  }
  if ((m = path.match(/^\/chatbot_api\/sessions\/([\w-]+)\/delete$/))) {
    chats.splice(chats.indexOf(mine(m[1])), 1);
    return { deleted: true };
  }
  if (path === "/chatbot_api/chat" || path === "/chatbot_api/chat/stream") {
    const chat = mine(body.session_id);
    const add = (role, content, failed = false) =>
      chat.messages.push({ id: randomUUID(), role, content, sources: [], created_at: new Date().toISOString(), failed });
    const report = onProgress;
    chat.pending = { question: body.question, stage: null, text: "" };
    if (report) onProgress = (type, value) => {
      chat.pending[type] = value;
      report(type, value);
    };
    const refuse = (status, detail, text = detail) => {
      chat.pending = null;
      add("assistant", text, true); // saved like an answer, as by the backend
      throw new Refused(status, detail);
    };
    const noAnswer = "Something went wrong and there is no answer. Please try again in a few minutes.";
    add("user", body.question);
    const right = corrected(body.question);
    if (right !== body.question) {
      chat.messages.at(-1).corrected_question = right;
      onProgress?.("corrected_question", right);
    }
    for (const stage of ["searching", "preparing"]) {
      onProgress?.("stage", stage);
      await new Promise((resolve) => setTimeout(resolve, DELAY / 2));
    }
    if (/busy/i.test(body.question)) refuse(503, "The chatbot is very busy right now. Please try again in a moment.");
    if (/fail/i.test(body.question)) refuse(500, "Internal server error.", noAnswer);
    if (path.endsWith("/stream")) {
      const text = ANSWER.split("\n\n---")[0]; // the sources come at the end, as from the backend
      for (let n = 25; n < text.length; n += 25) {
        onProgress("text", text.slice(0, n));
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      if (/break/i.test(body.question)) refuse(500, "Internal server error.", noAnswer);
    }
    chat.pending = null;
    add("assistant", ANSWER);
    const place = chats.indexOf(chat);
    if (place > 0) chats.unshift(...chats.splice(place, 1)); // -1: deleted meanwhile
    return { session_id: chat.id, question: body.question, answer: ANSWER, confidence: "high", in_scope: true, sources: [] };
  }
  throw new Refused(404, "Not Found");
}

createServer(async (req, res) => {
  let text = "";
  for await (const part of req) text += part;
  const reply = (status, data) => {
    // Like the backend, answers pages of other sites too (the widget inside glygen-frontend).
    res.writeHead(status, {
      "Content-Type": "application/json",
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "authorization, content-type",
      "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE",
    });
    res.end(JSON.stringify(data));
  };
  if (req.method === "OPTIONS") return reply(200, {});
  if (req.url === "/chatbot_api/chat/stream") {
    const send = (event) => {
      if (!res.headersSent) {
        res.writeHead(200, { "Content-Type": "application/x-ndjson", "Access-Control-Allow-Origin": "*", "X-Accel-Buffering": "no" });
      }
      res.write(JSON.stringify(event) + "\n");
    };
    try {
      const token = (req.headers.authorization ?? "").replace("Bearer ", "");
      const onProgress = (type, value) => send({ type, [type]: value });
      send({ type: "done", ...(await handle(req.method, req.url, JSON.parse(text), token, onProgress)) });
    } catch (error) {
      const { status = 500, detail = "Internal server error." } = error;
      if (!res.headersSent && status < 500) return reply(status, { detail });
      send({ type: "error", status, detail });
    }
    return res.end();
  }
  try {
    const token = (req.headers.authorization ?? "").replace("Bearer ", "");
    reply(200, await handle(req.method, req.url, text ? JSON.parse(text) : {}, token));
  } catch (error) {
    reply(error.status ?? 500, { detail: error.detail ?? "Internal server error." });
  }
}).listen(Number(process.env.PORT || 8010), "127.0.0.1", function () {
  console.log(`Mock API on http://127.0.0.1:${this.address().port} (${widget ? "widget" : mode} mode)`);
});
