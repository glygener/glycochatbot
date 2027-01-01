import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axios from "axios";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "./App";
import ChatbotWidget, { useSideTab } from "./components/ChatbotWidget";
import { markCorrections } from "./utils/corrections";

// The token that the web server puts in the page; read when the app is loaded.
vi.hoisted(() => {
  document.head.innerHTML = '<meta name="chatbot-token" content="page-token" />';
});

// A small in-memory server; each test sets the mode and can replace any answer.
let server;

function newServer(mode) {
  return {
    mode,
    calls: [],
    validToken: "t1",
    tokens: 1,
    chats: {},
    override: {},
    answer(config) {
      const { method = "get", url, data, headers } = config;
      const key = `${method} ${url}`;
      this.calls.push({ key, data, token: headers?.Authorization });
      if (this.override[key]) return this.override[key](config);
      if (key.includes(" /auth/") && headers?.Authorization !== "Bearer page-token") {
        fail(403, { code: "page_outdated", message: "This page is out of date. Please refresh it." });
      }
      const signedIn = (user) => ({ access_token: this.validToken, user });
      if (key === "get /auth/mode") return { mode: this.mode, widget: this.widget };
      if (key === "post /auth/login" || key === "post /auth/register") {
        return signedIn({ username: data.username, first_name: "Ada", last_name: "Lee" });
      }
      if (key === "post /auth/browser") return signedIn({ username: null });
      if (headers?.Authorization !== `Bearer ${this.validToken}`) fail(401, "Please reload the page.");
      if (key === "post /sessions/create") {
        const id = `s${Object.keys(this.chats).length + 1}`;
        this.chats[id] = [];
        return { session_id: id };
      }
      if (key === "get /sessions/list") {
        return Object.entries(this.chats)
          .reverse()
          .map(([id, items]) => ({ session_id: id, preview: items[0]?.content ?? "New chat" }));
      }
      if (key === "post /chat") {
        const items = this.chats[data.session_id];
        items.push({ id: `${items.length}`, role: "user", content: data.question });
        items.push({ id: `${items.length}`, role: "assistant", content: `**Answer** to ${data.question}` });
        return { answer: `**Answer** to ${data.question}` };
      }
      const id = url.split("/")[3];
      if (!this.chats[id]) fail(404, "Session not found.");
      if (method === "delete") {
        delete this.chats[id];
        return { deleted: true };
      }
      return { messages: [...this.chats[id]] };
    },
    count(key) {
      return this.calls.filter((call) => call.key === key).length;
    },
  };
}

function fail(status, detail) {
  throw { response: { status, data: { detail } } };
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  // jsdom has no matchMedia; answer as a desktop browser.
  window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {} });
  vi.spyOn(axios, "create").mockReturnValue({
    request: async (config) => ({ data: await server.answer(config) }),
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function openApp(path = "/") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>
  );
  return userEvent.setup();
}

const box = () => screen.findByLabelText("Ask a question");

test("login: sign in, ask, and stay signed in after a refresh; only the username is stored", async () => {
  server = newServer("login");
  const user = openApp();
  await user.type(await screen.findByLabelText("Username"), "ada_l{Enter}");
  await screen.findByText("Hello, Ada!");
  screen.getByRole("heading", { name: "GlyGen Chatbot" });
  expect(screen.getAllByText(/GlyGen is supported and funded by/)).not.toHaveLength(0);
  await user.type(await box(), "What is mucin?{Enter}");
  await screen.findByText("Answer"); // rendered as Markdown, not as **Answer**
  expect(Object.keys(localStorage).sort()).toEqual(["glyco_browser_id", "glyco_username"]);
  expect(JSON.stringify(localStorage)).not.toContain("t1");

  cleanup();
  openApp();
  await screen.findByText("Hello, Ada!");
  await screen.findByText("Answer"); // the last chat is open again
  expect(server.count("post /sessions/create")).toBe(1); // opening the page never creates a chat
});

test.each(["login", "browser_history", "single_chat"])("%s: the page's token before sign-in, the visitor's after", async (mode) => {
  server = newServer(mode);
  localStorage.setItem("glyco_username", "ada_l");
  const user = openApp();
  await user.type(await box(), "What is mucin?{Enter}");
  await screen.findByText("Answer");
  for (const { key, token } of server.calls) {
    expect(token, key).toBe(key.includes(" /auth/") ? "Bearer page-token" : "Bearer t1");
  }
});

test.each([
  ["login", "get /auth/mode"],
  ["single_chat", "post /auth/browser"],
])("%s: too many requests says how long to wait", async (mode, call) => {
  server = newServer(mode);
  const text = "Too many sign-ins from your network in a short time. Please try again in 9 seconds.";
  server.override[call] = () => fail(429, { code: "too_many_requests", message: text });
  openApp();
  await screen.findByText(text);
  screen.getByRole("button", { name: "Try again" });
});

test("a question over the limit is not lost", async () => {
  server = newServer("single_chat");
  const text = "You have asked many questions in a short time. Please try again in 9 seconds.";
  server.override["post /chat"] = () => fail(429, { code: "too_many_requests", message: text });
  const user = openApp();
  await user.type(await box(), "What is mucin?{Enter}");
  await screen.findByText(text);
  expect((await box()).value).toBe("What is mucin?");
});

test.each(["login", "browser_history", "single_chat"])("%s: questions over the limit stay when others follow", async (mode) => {
  server = newServer(mode);
  localStorage.setItem("glyco_username", "ada_l");
  server.override["post /chat"] = ({ data }) => {
    const items = server.chats[data.session_id];
    const message = `Please try again after ${data.question}`;
    items.push({ id: `${items.length}`, role: "user", content: data.question });
    items.push({ id: `${items.length}`, role: "assistant", content: message, failed: true });
    fail(429, { code: "too_many_requests", message });
  };
  const user = openApp();
  const input = await box();
  for (const question of ["First", "Second"]) {
    await user.clear(input);
    await user.type(input, `${question}{Enter}`);
    await screen.findByText(`Please try again after ${question}`);
  }
  delete server.override["post /chat"];
  await user.clear(input);
  await user.type(input, "Third{Enter}");
  await screen.findByText("to Third", { exact: false });
  screen.getByText("Please try again after First");
  screen.getByText("Please try again after Second");
  expect(document.querySelectorAll('[data-role="user"]')).toHaveLength(3);
});

test("a page with an old token asks for a refresh and keeps the username", async () => {
  server = newServer("login");
  localStorage.setItem("glyco_username", "ada_l");
  server.override["get /auth/mode"] = () => fail(403, { code: "page_outdated", message: "This page is out of date." });
  openApp();
  await screen.findByText("This page is out of date.");
  screen.getByRole("button", { name: "Refresh" });
  expect(localStorage.getItem("glyco_username")).toBe("ada_l");
});

test("a refresh opens the chat that was open; a new tab or a new sign-in the latest one", async () => {
  server = newServer("login");
  localStorage.setItem("glyco_username", "ada_l");
  const question = (content) => [{ id: "0", role: "user", content }];
  server.chats = { s1: question("Older"), s2: question("Newer") };
  const shown = () => document.querySelector('.gg-messages [data-role="user"]')?.textContent;
  let user = openApp();
  await waitFor(() => expect(shown()).toContain("Newer"));
  await user.click(screen.getByRole("button", { name: "Older" }));
  await waitFor(() => expect(shown()).toContain("Older"));

  cleanup(); // refresh
  user = openApp();
  await waitFor(() => expect(shown()).toContain("Older"));

  delete server.chats.s1; // deleted in another tab
  cleanup();
  user = openApp();
  await waitFor(() => expect(shown()).toContain("Newer"));

  await user.click(screen.getByText("SIGN OUT"));
  await screen.findByLabelText("Username");
  expect(sessionStorage).toHaveLength(0);
});

test("a pasted question is shown without line breaks inside its sentences", async () => {
  server = newServer("login");
  localStorage.setItem("glyco_username", "ada_l");
  const content = "How does it differ from classical \r\nglycosylation in\nyeast?\n\nCompare:\n- site\n- (ER)\nmembrane";
  server.chats = { s1: [{ id: "0", role: "user", content }] };
  openApp();
  await waitFor(() => expect(document.querySelector(".gg-question")).not.toBeNull());
  expect(document.querySelector(".gg-question").lastChild.textContent).toBe(
    "How does it differ from classical glycosylation in yeast?\n\nCompare:\n- site\n- (ER) membrane"
  );
});

test("login: sign out forgets the user", async () => {
  server = newServer("login");
  localStorage.setItem("glyco_username", "ada_l");
  const user = openApp();
  await user.click(await screen.findByText("SIGN OUT"));
  await screen.findByLabelText("Username");
  expect(localStorage.getItem("glyco_username")).toBeNull();
});

test("login: new accounts go through the administrator; an unknown username is explained; a disabled one is explained and stays stored", async () => {
  server = newServer("login");
  server.override["post /auth/login"] = () => fail(401, { code: "user_not_found", message: "x" });
  const user = openApp();
  await user.type(await screen.findByLabelText("Username"), "nobody{Enter}");
  await screen.findByText(/could not find that username/);
  expect(screen.getByText("GlyGen contact page").getAttribute("href")).toBe("https://www.glygen.org/contact-us/");
  expect(document.querySelector('a[href*="register"]')).toBeNull();

  cleanup();
  localStorage.setItem("glyco_username", "off");
  server.override["post /auth/login"] = () => fail(403, { code: "user_disabled", message: "Not enabled yet." });
  openApp();
  await screen.findByText("Not enabled yet.");
  expect(localStorage.getItem("glyco_username")).toBe("off");
});

test("register creates the account and signs in", async () => {
  server = newServer("login");
  const user = openApp("/register");
  await user.type(await screen.findByLabelText("First Name"), "Ada");
  await user.type(screen.getByLabelText("Last Name"), "Lee");
  await user.type(screen.getByLabelText("Username"), "ada_l");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  await screen.findByText("Signed in as @ada_l.");
  const sent = server.calls.find((call) => call.key === "post /auth/register").data;
  expect(sent).toMatchObject({ first_name: "Ada", username: "ada_l" });
  expect(sent).not.toHaveProperty("email");
});

test("browser_history: no sign-in; chats are listed, and can be started and deleted", async () => {
  server = newServer("browser_history");
  server.chats = { s1: [{ id: "a", role: "user", content: "Old question" }] };
  const user = openApp();
  const list = await screen.findByRole("navigation", { name: "Your chats" });
  screen.getByRole("heading", { name: "GlyGen Chatbot" });
  await within(list).findByText("Old question");
  expect(screen.queryByText("SIGN OUT")).toBeNull();
  await user.click(within(list).getByText("New chat"));
  await waitFor(() => expect(Object.keys(server.chats)).toEqual(["s1", "s2"]));
  await user.click(await within(list).findByLabelText("Delete chat: Old question"));
  await user.click(await screen.findByRole("button", { name: "Delete" }));
  await waitFor(() => expect(Object.keys(server.chats)).toEqual(["s2"]));
});

test("single_chat: no list; one conversation that starts with the first question", async () => {
  server = newServer("single_chat");
  const user = openApp();
  const input = await box();
  screen.getByRole("heading", { name: "GlyGen Chatbot" });
  expect(screen.queryByRole("navigation", { name: "Your chats" })).toBeNull();
  expect(server.count("post /sessions/create")).toBe(0);
  await user.type(input, "One{Enter}");
  await screen.findByText("to One", { exact: false });
  await user.type(input, "Two{Enter}");
  await screen.findByText("to Two", { exact: false });
  expect(server.count("post /sessions/create")).toBe(1);
  expect(server.count("get /sessions/list")).toBe(0);
});

test("the chat list can be hidden; Print includes it only while it is visible", async () => {
  server = newServer("browser_history");
  const user = openApp();
  await box();
  const print = screen.getByRole("button", { name: "Print chat" });
  expect(print.disabled).toBe(true); // nothing to print yet
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });

  let wide = true;
  window.matchMedia = () => ({ matches: wide, addListener() {}, removeListener() {} });
  let withList;
  window.print = () => {
    window.dispatchEvent(new Event("beforeprint"));
    withList = document.body.classList.contains("gg-print-list");
  };
  const toggle = screen.getByRole("button", { name: "Chat list" });
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  await user.click(print);
  expect(withList).toBe(true);
  await user.click(toggle);
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(document.querySelector(".gg-sidebar.closed")).not.toBeNull();
  await user.click(print);
  expect(withList).toBe(false);
  await user.click(toggle);
  wide = false; // a phone: the list is not on the page
  await user.click(print);
  expect(withList).toBe(false);
});

test("a refused token is renewed once and the question is sent again", async () => {
  server = newServer("single_chat");
  const user = openApp();
  const input = await box();
  server.validToken = "t2"; // the old token stops working
  await user.type(input, "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  expect(server.count("post /auth/browser")).toBe(2);
  expect(server.count("post /chat")).toBe(1);
});

test("when the server changes mode, the page starts over in the new mode", async () => {
  server = newServer("single_chat");
  const user = openApp();
  const input = await box();
  server.mode = "login";
  server.validToken = "t2";
  await user.type(input, "Hi{Enter}");
  await screen.findByLabelText("Username");
});

test("a failed question shows the reason and can be sent again", async () => {
  server = newServer("single_chat");
  server.override["post /chat"] = () => fail(503, "Very busy.");
  const user = openApp();
  const input = await box();
  await user.type(input, "Hi{Enter}");
  await screen.findByText("Very busy.");
  expect(input.value).toBe("Hi");
});

test("an answer that arrives after switching chats does not appear in the other chat", async () => {
  server = newServer("browser_history");
  server.chats = { s1: [{ id: "a", role: "user", content: "First chat" }], s2: [] };
  let finish;
  server.override["post /chat"] = () => new Promise((resolve) => (finish = () => resolve({ answer: "LATE" })));
  server.override["get /sessions/messages/s2"] = () => ({ messages: finish ? [{ id: "l", role: "assistant", content: "LATE" }] : [] });
  const user = openApp();
  await user.type(await box(), "Slow{Enter}");
  await screen.findByText("Thinking...");
  await user.click(screen.getByText("First chat"));
  await waitFor(() => expect(screen.getAllByText("First chat")).toHaveLength(2)); // list and message
  expect(screen.queryByText("Thinking...")).toBeNull();
  finish();
  await waitFor(() => expect(server.count("get /sessions/messages/s2")).toBe(2));
  expect(screen.queryByText("LATE")).toBeNull();
});

test("server down: a message and a way to try again", async () => {
  server = newServer("login");
  server.override["get /auth/mode"] = () => {
    throw { code: "ERR_NETWORK" };
  };
  const user = openApp();
  await screen.findByText(/not available right now/);
  delete server.override["get /auth/mode"];
  await user.click(screen.getByText("Try again"));
  await screen.findByLabelText("Username");
});

test("widget: single chat with Start over; explains itself on a server that needs sign-in", async () => {
  server = newServer("single_chat");
  const user = openApp("/widget");
  await screen.findByLabelText("Start over"); // always there
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  await user.click(screen.getByLabelText("Start over"));
  await waitFor(() => expect(screen.queryByText("Hi")).toBeNull());

  cleanup();
  server = newServer("login");
  localStorage.setItem("glyco_username", "ada_l");
  openApp("/widget");
  await screen.findByText(/needs a server that runs in widget mode/);
  expect(server.count("post /auth/login")).toBe(0);
});

test.each(["/", "/register", "/no-such-page"])("widget mode: %s shows the sample page with the widget", async (path) => {
  server = { ...newServer("single_chat"), widget: true }; // what the backend answers in widget mode
  const user = openApp(path);
  const tab = await screen.findByRole("button", { name: "Chatbot" });
  screen.getByRole("heading", { name: "GlyGen Chatbot", level: 1 });
  expect(screen.queryByLabelText("Ask a question")).toBeNull();
  expect(server.count("post /auth/browser")).toBe(0); // nothing is started before the tab is used
  await user.click(tab);
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
});

test("questions and answers can be copied, the answer with its formatting", async () => {
  server = newServer("single_chat");
  render(<ChatbotWidget />);
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Chatbot" }));
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  let copied;
  document.execCommand = () => {
    copied = {};
    const event = new Event("copy", { cancelable: true });
    event.clipboardData = { setData: (type, value) => (copied[type] = value) };
    document.dispatchEvent(event);
    return true;
  };
  await user.click(screen.getByRole("button", { name: "Copy question" }));
  expect(copied).toEqual({ "text/plain": "Hi" });
  await screen.findByRole("button", { name: "Copied to clipboard" });
  await user.click(screen.getByRole("button", { name: "Copy answer" }));
  expect(copied["text/plain"]).toContain("**Answer**");
  expect(copied["text/html"]).toContain("<strong>Answer</strong>");
  expect(copied["text/html"]).not.toContain("button");
  delete document.execCommand;
});

test("ChatbotWidget: takes the next free place below GlyGen's side tabs", () => {
  const Tab = ({ name }) => {
    useSideTab(name);
    return null;
  };
  const page = (...names) => (
    <>
      <ChatbotWidget />
      {names.map((name) => <Tab key={name} name={name} />)}
    </>
  );
  const { container, rerender } = render(page());
  const place = () => container.querySelector(".gg-chatbot").className;
  expect(place()).toBe("gg-chatbot");
  rerender(page("feedback"));
  expect(place()).toBe("gg-chatbot below-feedback");
  rerender(page("feedback", "sites"));
  expect(place()).toBe("gg-chatbot below-sites");
  rerender(page("sites"));
  expect(place()).toBe("gg-chatbot below-sites");
  rerender(page());
  expect(place()).toBe("gg-chatbot");
});

test("ChatbotWidget: loads on first open, and closing keeps the conversation", async () => {
  server = newServer("single_chat");
  render(<ChatbotWidget top="38%" />); // as on a GlyGen page: no router, no settings
  const user = userEvent.setup();
  const tab = screen.getByRole("button", { name: "Chatbot" });
  expect(server.calls).toEqual([]);
  await user.click(tab);
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  await user.keyboard("{Escape}");
  expect(tab.getAttribute("aria-expanded")).toBe("false");
  await user.click(tab);
  screen.getByText("to Hi", { exact: false });
  expect(server.count("post /auth/browser")).toBe(1);
});

test("ChatbotWidget: Print prints a copy of the chat, not the page around it", async () => {
  server = newServer("single_chat");
  render(<ChatbotWidget />);
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Chatbot" }));
  await box();
  const print = screen.getByRole("button", { name: "Print chat" });
  expect(print.disabled).toBe(true);
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  let printed;
  window.print = () => {
    printed = document.querySelector("html.gg-print-chat body > .gg-print-copy").textContent;
  };
  await user.click(print);
  expect(printed).toContain("GlyGen Chatbot");
  expect(printed).toContain("Answer to Hi");
  window.dispatchEvent(new Event("afterprint"));
  expect(document.querySelector(".gg-print-copy, .gg-print-chat")).toBeNull();
});

test("a double click on New chat starts one chat", async () => {
  server = newServer("browser_history");
  const user = openApp();
  await box();
  await user.dblClick(await screen.findByRole("button", { name: "New chat" }));
  await waitFor(() => expect(server.count("post /sessions/create")).toBe(1));
  await user.click(screen.getAllByRole("button", { name: "New chat" })[0]);
  expect(server.count("post /sessions/create")).toBe(1); // the open chat is still empty
  expect(document.activeElement).toBe(await box());
});

test("a click next to the question box puts the cursor in it", async () => {
  server = newServer("single_chat");
  const user = openApp();
  const input = await box();
  input.blur();
  await user.click(document.querySelector(".gg-ask-row"));
  expect(document.activeElement).toBe(input);
});

test("buttons and chat names have the same tooltip, also a disabled Print", async () => {
  server = newServer("browser_history");
  server.chats = { s1: [], s2: [{ id: "a", role: "user", content: "A long chat name" }] };
  const user = openApp();
  const tip = async (element, text) => {
    await user.hover(element);
    const shown = await screen.findByRole("tooltip");
    expect(shown.textContent).toBe(text);
    expect(shown.querySelector(".gg-tip")).toBeTruthy();
    await user.unhover(element);
    await waitFor(() => expect(screen.queryByRole("tooltip")).toBeNull());
  };
  await tip(await screen.findByRole("button", { name: "A long chat name" }), "A long chat name");
  await tip(screen.getByRole("button", { name: "Delete chat: A long chat name" }), "Delete chat");
  await tip(screen.getByRole("button", { name: "Print chat" }).parentElement, "Print this chat or save it as a PDF");
  expect(document.querySelector("#root [title], .gg-app [title]")).toBeNull(); // no second tooltip from the browser
});

/** The server's streaming setting is on; returns functions that send parts of the answer. */
function streamAnswers() {
  server.override["get /auth/mode"] = () => ({ mode: server.mode, streaming: true });
  let sender;
  vi.stubGlobal("fetch", async (url, { headers, body }) => {
    const data = JSON.parse(body);
    server.calls.push({ key: `post ${url.replace(/.*\/chatbot_api/, "")}`, data, token: headers.Authorization });
    if (headers.Authorization !== `Bearer ${server.validToken}`) {
      return new Response(JSON.stringify({ detail: "Please reload the page." }), { status: 401 });
    }
    server.chats[data.session_id].push({ id: "q", role: "user", content: data.question });
    return new Response(new ReadableStream({ start: (controller) => (sender = controller) }));
  });
  const write = (text) => sender.enqueue(new TextEncoder().encode(text));
  return {
    write,
    ready: () => waitFor(() => expect(sender).toBeTruthy()),
    stage: (stage) => write(JSON.stringify({ type: "stage", stage }) + "\n"),
    text: (text) => write(JSON.stringify({ type: "text", text }) + "\n"),
    done(answer, chat = "s1") {
      server.chats[chat].push({ id: "a", role: "assistant", content: answer });
      write(JSON.stringify({ type: "done", answer }) + "\n");
    },
    error: (status, detail) => write(JSON.stringify({ type: "error", status, detail }) + "\n"),
    cut: () => sender.close(),
  };
}

test("streaming: the text is shown while it is written, then the finished answer", async () => {
  server = newServer("browser_history");
  const answer = streamAnswers();
  const user = openApp();
  await user.type(await box(), "Slow{Enter}");
  await screen.findByText("Thinking...");
  await answer.ready();
  answer.stage("searching");
  await screen.findByText("Searching the book...");
  answer.stage("preparing");
  await screen.findByText("Preparing the answer...");
  answer.stage("something new");
  await screen.findByText("Thinking...");
  expect(document.querySelector(".gg-writing")).toBeNull();
  answer.text("Sugar **chains**");
  await screen.findByText("chains");
  screen.getByText("Writing the answer...");
  expect(document.querySelectorAll(".gg-writing")).toHaveLength(1); // hidden in print
  // A line can arrive in two parts, and several lines at once.
  answer.write('{"type": "text", "te');
  answer.write('xt": "one"}\n{"type": "text", "text": "Sugar chains on"}\n');
  await screen.findByText("Sugar chains on");

  // Another chat meanwhile, and back.
  server.chats.s2 = [];
  await user.click(screen.getAllByRole("button", { name: "New chat" })[0]);
  await waitFor(() => expect(screen.queryByText("Sugar chains on")).toBeNull());
  await user.click(await screen.findByRole("button", { name: "Slow" }));
  await screen.findByText("Sugar chains on");

  answer.done("Sugar chains on proteins.");
  await screen.findByText("Sugar chains on proteins.");
  expect(document.querySelector(".gg-writing, .gg-thinking")).toBeNull();
  expect(screen.getAllByText(/Sugar chains/)).toHaveLength(1);
  expect(server.count("post /chat")).toBe(0);
});

test("a corrected question is shown below the typed one, also while it is answered", async () => {
  server = newServer("browser_history");
  const answer = streamAnswers();
  const user = openApp();
  await user.type(await box(), "What is kitin?{Enter}");
  await answer.ready();
  expect(screen.queryByText(/Understood as/)).toBeNull();
  answer.write(JSON.stringify({ type: "corrected_question", corrected_question: "What is chitin?" }) + "\n");
  await screen.findByText("Understood as:");
  expect(document.querySelector(".gg-understood").textContent).toBe("Understood as: What is chitin?");
  screen.getByText("What is kitin?", { selector: ".gg-question" }); // as typed
  server.chats.s1[0].corrected_question = "What is chitin?"; // saved with the question
  answer.done("A lost gene.");
  await screen.findByText("A lost gene.");
  expect(screen.getAllByText(/Understood as/)).toHaveLength(1);
  screen.getByRole("button", { name: "Copy understood question" });
});

test("corrected words are bold, and lines broken in a PDF are joined as in the question", async () => {
  server = newServer("browser_history");
  const answer = streamAnswers();
  const user = openApp();
  await user.type(await box(), "Is kitin an Nglycan?{Enter}");
  await answer.ready();
  const corrected = "Is chitin\nan N-glycan?";
  answer.write(JSON.stringify({ type: "corrected_question", corrected_question: corrected }) + "\n");
  await screen.findByText("Understood as:");
  const shown = document.querySelector(".gg-understood");
  expect(shown.textContent).toBe("Understood as: Is chitin an N-glycan?");
  expect([...shown.querySelectorAll("b")].map((b) => b.textContent)).toEqual(["Understood as:", "chitin", "N-glycan"]);
  answer.done("No.");
  await screen.findByText("No.");
});

test.each([
  ["What is chitin?", null, 400], // the question a quarter down
  ["What is kitin?", "What is chitin?", 550], // further up, so that the answer starts at the middle
])("scrolls to the start of the answer: %s", async (question, corrected, position) => {
  // Places in the conversation; the page is 400 high.
  const places = { user: 500, understood: 600, assistant: corrected ? 750 : 580 };
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(400);
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(1000);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function () {
    const place = places[this.dataset?.role];
    return { top: place ? place - document.querySelector(".gg-messages").scrollTop : 0 };
  });
  try {
    server = newServer("browser_history");
    const answer = streamAnswers();
    const user = openApp();
    await user.type(await box(), `${question}{Enter}`);
    await answer.ready();
    const page = document.querySelector(".gg-messages");
    if (corrected) {
      page.scrollTop = 0;
      answer.write(JSON.stringify({ type: "corrected_question", corrected_question: corrected }) + "\n");
      await screen.findByText("Understood as:");
      expect(page.scrollTop).toBe(1000); // in view while waiting
    }
    answer.text("A sugar");
    await screen.findByText("A sugar");
    expect(page.scrollTop).toBe(position);
    answer.done("A sugar chain.");
    await screen.findByText("A sugar chain.");
  } finally {
    vi.restoreAllMocks();
  }
});

test("only the words that were corrected are marked", () => {
  const marked = (typed, corrected) =>
    markCorrections(typed, corrected).filter(([, changed]) => changed).map(([text]) => text);
  expect(marked("Where is it, and in (kitin)?", "Where is it, and in (chitin)?")).toEqual(["chitin"]);
  expect(marked("Is kitin like chitin?", "Is chitin like chitin?")).toEqual(["chitin"]);
  expect(marked("What are N glycans in blood", "What are N-glycans in blood?")).toEqual(["N-glycans"]);
  expect(marked("which\norgnism", "Which organism")).toEqual(["organism"]);
  const text = "Is  chitin\n\n(an N-glycan)?";
  expect(markCorrections("Is kitin (an Nglycan)?", text).map(([piece]) => piece).join("")).toBe(text);
});

test("streaming: errors and a lost connection bring the question back; an expired token is renewed", async () => {
  server = newServer("single_chat");
  const answer = streamAnswers();
  const user = openApp();
  const input = await box();
  server.validToken = "t2"; // the page still has t1
  await user.type(input, "Why?{Enter}");
  await answer.ready();
  expect(server.count("post /chat/stream")).toBeLessThanOrEqual(2);
  answer.text("Half an ans");
  await screen.findByText("Half an ans");
  answer.error(503, "The chatbot is very busy right now.");
  await screen.findByText("The chatbot is very busy right now.");
  expect(screen.queryByText("Half an ans")).toBeNull();
  expect(input.value).toBe("Why?");

  await user.type(input, "{Enter}");
  await waitFor(() => expect(screen.queryByText(/very busy/)).toBeNull());
  await waitFor(() => expect(server.chats.s1).toHaveLength(2));
  answer.text("Again");
  await screen.findByText("Again");
  answer.cut();
  await screen.findByText(/could not be reached/);
  expect(input.value).toBe("Why?");
});

test("without the streaming setting, answers come from /chat as before", async () => {
  server = newServer("single_chat");
  vi.stubGlobal("fetch", () => {
    throw new Error("not to be used");
  });
  const user = openApp();
  await user.type(await box(), "Hi{Enter}");
  await screen.findByText("to Hi", { exact: false });
  expect(server.count("post /chat")).toBe(1);
});

test("a failed question keeps its message in the chat, also after a refresh", async () => {
  server = newServer("browser_history");
  server.override["post /chat"] = ({ data }) => {
    const items = server.chats[data.session_id];
    items.push({ id: `${items.length}`, role: "user", content: data.question });
    items.push({ id: `${items.length}`, role: "assistant", content: "There is no answer.", failed: true });
    fail(500, "Internal server error.");
  };
  const user = openApp();
  const input = await box();
  await user.type(input, "Why?{Enter}");
  await screen.findByText("There is no answer.");
  expect(document.querySelectorAll(".gg-messages .alert")).toHaveLength(1); // not shown twice
  expect(document.querySelectorAll('[data-role="user"]')).toHaveLength(1);
  expect(input.value).toBe("Why?"); // ready to send again

  // Not saved this time: the message of the last failure is not taken for the new one.
  server.override["post /chat"] = () => fail(503, "The chatbot is very busy right now.");
  await user.type(input, "{Enter}");
  await screen.findByText("The chatbot is very busy right now.");
  expect(document.querySelectorAll('[data-role="user"]')).toHaveLength(2);

  // Answered: the earlier failure stays where it was.
  delete server.override["post /chat"];
  await user.type(input, "{Enter}");
  await screen.findByText("to Why?", { exact: false });
  screen.getByText("There is no answer.");
  expect(screen.queryByText(/very busy/)).toBeNull();

  cleanup();
  openApp();
  await screen.findByText("There is no answer.");
});

test.each(["login", "browser_history"])("%s: a refresh shows an answer that is still being made", async (mode) => {
  server = newServer(mode);
  if (mode === "login") localStorage.setItem("glyco_username", "ada");
  const question = { id: "q", role: "user", content: "Slow one" };
  server.chats = { s1: [question], s2: [{ id: "o", role: "user", content: "Other chat" }] };
  sessionStorage.setItem("glyco_open_chat", "s1");
  let pending = { question: "Slow one", stage: "searching", text: "" };
  server.override["get /sessions/messages/s1"] = () => ({ messages: [...server.chats.s1], pending });
  const user = openApp();
  await screen.findByText("Searching the book...");
  pending = { ...pending, stage: "preparing", text: "Half of it" };
  await screen.findByText("Half of it", {}, { timeout: 3000 });
  await user.click(screen.getByText("Other chat")); // another chat meanwhile, and back
  await waitFor(() => expect(screen.queryByText("Half of it")).toBeNull());
  await user.click(screen.getByText("Slow one"));
  await screen.findByText("Half of it");
  server.chats.s1.push({ id: "a", role: "assistant", content: "The whole answer" });
  pending = null;
  await screen.findByText("The whole answer", {}, { timeout: 3000 });
  expect(screen.queryByText("Half of it")).toBeNull();
  const looks = server.count("get /sessions/messages/s1");
  await new Promise((resolve) => setTimeout(resolve, 1200));
  expect(server.count("get /sessions/messages/s1")).toBe(looks); // no more looking
});

test("a refresh explains when the answer was lost", async () => {
  server = newServer("browser_history");
  server.chats = { s1: [{ id: "q", role: "user", content: "Slow one" }] };
  let pending = { question: "Slow one", stage: null, text: "" };
  server.override["get /sessions/messages/s1"] = () => ({ messages: [...server.chats.s1], pending });
  openApp();
  await screen.findByText("Thinking...");
  pending = null; // the server was restarted
  await screen.findByText(/there is no answer/, {}, { timeout: 3000 });
  expect(screen.queryByText("Thinking...")).toBeNull();
});

/** A single chat with an old question, a second one still being answered, and the page refreshed. */
async function refreshSingleChat(path) {
  const user = openApp(path);
  await user.type(await box(), "Old one{Enter}");
  await screen.findByText("to Old one", { exact: false });
  expect(sessionStorage.getItem("glyco_waiting_chat")).toBeNull();
  const chat = server.chats.s1;
  let pending = { question: "New one", stage: "searching", text: "" };
  server.override["post /chat"] = () => {
    chat.push({ id: "n", role: "user", content: "New one" });
    return new Promise(() => {});
  };
  server.override["get /sessions/messages/s1"] = () => ({ messages: [...chat], pending });
  await user.type(await box(), "New one{Enter}");
  await screen.findByText("Thinking...");
  cleanup();
  return { chat, setPending: (value) => (pending = value) };
}

test.each(["/", "/widget"])("single chat at %s: a refresh shows only a question that is waiting", async (path) => {
  server = newServer("single_chat");
  const { chat, setPending } = await refreshSingleChat(path);
  const user = openApp(path);
  await screen.findByText("Searching the book...");
  screen.getByText("New one");
  expect(screen.queryByText(/Old one/)).toBeNull();
  chat.push({ id: "m", role: "assistant", content: "The new answer" });
  setPending(null);
  await screen.findByText("The new answer", {}, { timeout: 3000 });
  expect(screen.queryByText(/Old one/)).toBeNull();

  // The next question goes on in the same chat and does not bring the old one back either.
  delete server.override["post /chat"];
  await user.type(await box(), "Third one{Enter}");
  await screen.findByText("to Third one", { exact: false });
  screen.getByText("The new answer");
  expect(screen.queryByText(/Old one/)).toBeNull();
  expect(server.count("post /sessions/create")).toBe(1);

  cleanup(); // answered: another refresh starts an empty chat
  openApp(path);
  await box();
  await new Promise((resolve) => setTimeout(resolve, 100));
  expect(screen.queryByText(/one/)).toBeNull();
});

test("single chat: refreshed with the answer ready, never asked, or after Start over", async () => {
  server = newServer("single_chat");
  const { chat, setPending } = await refreshSingleChat("/widget");
  setPending(null);
  const waiting = sessionStorage.getItem("glyco_waiting_chat");
  chat.push({ id: "m", role: "assistant", content: "Ready meanwhile" });
  openApp("/widget");
  await screen.findByText("Ready meanwhile");
  expect(screen.queryByText(/Old one/)).toBeNull();
  expect(sessionStorage.getItem("glyco_waiting_chat")).toBeNull();

  cleanup();
  chat.length = 2; // the question did not reach the server
  sessionStorage.setItem("glyco_waiting_chat", waiting);
  openApp("/widget");
  await waitFor(() => expect(sessionStorage.getItem("glyco_waiting_chat")).toBeNull());
  expect(screen.queryByText(/Old one/)).toBeNull();

  cleanup();
  sessionStorage.setItem("glyco_waiting_chat", waiting);
  setPending({ question: "New one", stage: null, text: "" });
  const user = openApp("/widget");
  await screen.findByText("Thinking...");
  await user.click(screen.getByLabelText("Start over"));
  expect(sessionStorage.getItem("glyco_waiting_chat")).toBeNull();
  expect(screen.queryByText("New one")).toBeNull();
});

test("widget: a waiting question is loaded when it is opened, and kept until its answer was seen", async () => {
  server = newServer("single_chat");
  const openTab = async (user) => user.click(await screen.findByRole("button", { name: "Chatbot" }));
  const waiting = () => sessionStorage.getItem("glyco_waiting_chat");
  let finish;
  const ask = async (user, question) => {
    server.override["post /chat"] = () =>
      new Promise((resolve) => {
        const chat = server.chats[Object.keys(server.chats).at(-1)];
        chat.push({ id: `${chat.length}`, role: "user", content: question });
        finish = () => {
          chat.push({ id: `${chat.length}`, role: "assistant", content: `Answer: ${question}` });
          resolve({ answer: `Answer: ${question}` });
        };
      });
    await user.type(await box(), `${question}{Enter}`);
    await screen.findByText("Thinking...");
  };

  // Closed before the answer arrives, then the page is refreshed.
  render(<ChatbotWidget />);
  let user = userEvent.setup();
  await openTab(user);
  await ask(user, "First");
  await user.click(screen.getByRole("button", { name: "Close chatbot" }));
  finish();
  await screen.findByText("Answer: First");
  expect(waiting()).not.toBeNull();
  cleanup();
  let calls = server.calls.length;
  render(<ChatbotWidget />);
  user = userEvent.setup();
  await new Promise((resolve) => setTimeout(resolve, 100));
  expect(server.calls.length).toBe(calls); // closed: nothing is loaded
  await openTab(user);
  await screen.findByText("Answer: First");
  await waitFor(() => expect(waiting()).toBeNull());

  // The visitor goes to another page of the same app; the answer arrives there.
  await ask(user, "Second");
  cleanup();
  finish();
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(waiting()).not.toBeNull();
  render(<ChatbotWidget />);
  user = userEvent.setup();
  await openTab(user);
  await screen.findByText("Answer: Second");
  expect(screen.queryByText("Answer: First")).toBeNull();
  await waitFor(() => expect(waiting()).toBeNull());

  // Closed when it arrives and opened again on the same page: seen.
  await ask(user, "Third");
  await user.click(screen.getByRole("button", { name: "Close chatbot" }));
  finish();
  await screen.findByText("Answer: Third");
  expect(waiting()).not.toBeNull();
  await openTab(user);
  expect(waiting()).toBeNull();
});
