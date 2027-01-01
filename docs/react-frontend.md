# React frontend and chat widget

A GlyGen-themed interface in `apps/frontend_react`, to use instead of the Streamlit one. It uses the same
backend, database, chats and `.env`; both interfaces have the same chat functions. Built with React,
React-Bootstrap, MUI icons and axios, like [glygen-frontend](https://github.com/glygener/glygen-frontend),
whose colours and folder structure it follows. The pages have a title and GlyGen's logo
and funding information, without GlyGen's header and site map.

## Start it

Needs Docker Compose 2.24 or newer, and the same preparation as the Streamlit app (`.env` and an
ingested book).

```bash
docker compose -f docker-compose.react.app.yml up --build -d
```

Open http://localhost:9980. Streamlit uses the same port, so only one of them runs at a time; if it is
running, add `--remove-orphans` ([README](../README.md#switch-between-streamlit-and-react)).
`docker-compose.react.app.yml` and `docker-compose.streamlit.app.yml` both include
`docker-compose.base.yml`, so they share the backend, the database and all data.

To update a server, or to start it the first time with a database backup before any schema update:

```bash
scripts/update_server.sh --react
```

Later, `scripts/update_server.sh` alone is enough: it updates the interface that is running.
`--react` and `--streamlit` switch between the two.

To stop: `docker compose -f docker-compose.react.app.yml down`. This keeps users and
chats; never add `-v` on a server with real users.

## Modes

The interface asks the backend for its mode (`CHAT_ACCESS_MODE` in `.env`, see
[auth-sessions.md](auth-sessions.md)):

| Mode | What the visitor sees |
|---|---|
| `login` | Sign-in with a username, chat list, Sign out. New users are sent to GlyGen's contact page; the administrator creates accounts at `/register`, which no page links to |
| `browser_history` | No sign-in; this browser's chats are listed |
| `single_chat` | One conversation, no list; a refresh starts an empty one, but shows a question that is still waiting, with its answer |
| `widget` | A sample page with the [chat widget](#chat-widget), which works as in `single_chat`. For React only: Streamlit shows its normal `single_chat` page |

As in Streamlit, the browser stores only the username and a random browser id, and each tab
remembers the id of its open chat, so a refresh opens the same chat; a new tab opens the latest one,
and Sign out forgets it. An open chat shows its last question and the start of the answer. The access token
stays in memory (see [Sign-in token](auth-sessions.md#sign-in-token)).

## Chat list and printing

- **Hide the chat list:** on wide screens, the grey strip with an arrow next to the list hides and shows it,
  as on GlyGen's list pages. On phones and tablets the menu button opens the list over the page.
  On phones the footer with the funding information is in this menu too, to leave the room to the
  conversation; without a list (`single_chat`) it is on the page until the first question.
- **Print:** the PRINT button (or the browser's own Print) prints the whole open chat or saves it as one PDF,
  with sources and links but without buttons and the question box. The chat list is included only if it is
  visible next to the chat. The widget has a print icon next to Start over; it prints only the conversation,
  not the page the widget is on.
- **Small screens:** up to 640 px wide, PRINT and SIGN OUT in the title bar are icons without text.

## Answers while they are written

With `CHAT_STREAMING=true` in `.env` the text of an answer appears while the model writes it, in React
and Streamlit and in all modes; without the setting, or with `false`, when it is complete. Restart the
backend after a change:

```bash
docker compose -f docker-compose.react.app.yml up -d backend
```

| | Without streaming | With streaming |
|---|---|---|
| Endpoint | `POST /chatbot_api/chat` | `POST /chatbot_api/chat/stream` |
| Reply | One JSON object at the end | One JSON object per line, over one open connection |
| Call to the answer model | `invoke()` | `stream()`; tokens are counted too (`stream_usage`) |
| First words | With the whole answer | After 13.1 s of 16.3 s (mean of 15 answers) |

```text
{"type": "stage", "stage": "searching"}
{"type": "stage", "stage": "preparing"}
{"type": "text", "text": "An N-glycan is"}
{"type": "text", "text": "An N-glycan is a sugar chain linked to"}
{"type": "done", "answer": "...", "sources": [...]}
```

How it goes through the app:

1. The model writes JSON. The backend reads the answer from the part that has arrived (`rag/partial_answer.py`), hides a
   half-finished source marker, and sends an update at most every 0.1 s. The planner's call is not streamed.
2. Each `text` line has the whole answer so far, not only the new words, because earlier text can still change:
   "(Ch. 9)" becomes "(Book 1, Ch. 9)" when a second book is cited. An `error` line takes the place of `done` if there
   is no answer (`api/answer_stream.py`).
3. The page learns from `/auth/mode` whether to stream. React reads the lines as they arrive and replaces the text;
   Streamlit does the same on its server.

It is one request and one response either way, over ordinary HTTP. Without streaming the connection stays silent until
the answer is complete (the page and nginx wait up to 5 minutes). With streaming the status "200" is sent at once and
the response goes on until `done`, which is why a later error comes as a line and not as a status. Nobody asks for the
next piece; three loops wait for it:

| Loop | Reads from | Passes on to | Ends with |
|---|---|---|---|
| Request thread of the backend | The model's connection | A queue | The model's last piece |
| Sender of the backend | The queue | The page's connection | `done` or `error` |
| Page | Its connection; keeps a half line until the rest is there | The chat on the screen | `done` or `error` |

The queue lets the backend receive and send at the same time. If the page is closed, only the sender stops; the thread
goes on and saves the answer.

With the free option the messages before the answer appear as well, but the text comes in one piece: Groq sends a
reply in JSON mode only when it is complete. The model needs about 1 s for it (3,000 characters: one piece after 1.2 s;
without JSON mode 673 pieces, from 0.3 to 0.9 s; one try each), so JSON mode stays, which makes the reply safer to read.

- Search, prompt and the finished answer are the same either way. The first words come earlier; the
  whole answer takes about as long as before. The sources are added when the answer is complete.
- Until the first words, the page says what is being done: "Searching the book...", then "Preparing
  the answer...". Without streaming it says "Thinking..." until the answer is there.
- The model's reasoning is never shown. An unfinished answer has no copy button. It is not
  printed, and neither are these messages.
- If streaming fails at the model provider, the backend asks once more without it.
- The answer is saved when it is complete, also if the page was closed meanwhile.
- After a page refresh the chat shows the answer that is still being made, with or without streaming.
  `single_chat` and the widget then show only that question and its answer, nothing from before it, and
  the next refresh starts an empty chat; until then the tab remembers the chat's id. The widget loads the
  question when it is opened, not before, on any page of the site; an answer that arrives while it is
  closed, or after the visitor went to another page, is kept until it was seen. `GET /sessions/messages/{id}` has
  it in `pending`, and the page asks every second until it is done. Several chats can be answered at once.
- With or without streaming, how long each step took is saved with the answer, in
  `messages.step_seconds` ([auth-sessions.md](auth-sessions.md)). Users do not see it.
- A proxy in front of the server must not collect the answer before passing it on. nginx follows the
  `X-Accel-Buffering: no` header that the backend sends; other proxies may need a setting.

## Behind another web server

The app works at the root of a site and under a path, for example `https://SERVER/glycochat/`, without a
setting: the page finds its files, the API and the widget relative to its own address. The web server
in front has to

- take the path off before it passes a request on (the `/` at the end of both addresses does that), and
- send `/glycochat` on to `/glycochat/`.

Apache:

```apache
RedirectMatch 302 ^/glycochat$ /glycochat/
ProxyPass /glycochat/ http://127.0.0.1:9980/ timeout=300
ProxyPassReverse /glycochat/ http://127.0.0.1:9980/
```

If the web server runs on another computer than the chatbot, also set
[`TRUSTED_PROXIES`](auth-sessions.md#web-server-in-front-of-the-chatbot).

The widget's script is then at `https://SERVER/glycochat/widget.js`.

## Chat widget

A **Chatbot** tab on the right edge of a page, like GlyGen's Feedback tab, that slides out a panel
with the chat. The tab is the panel's top left corner, on phones its top right corner, and also closes
it (Esc does too). It has no sign-in and no history.

To turn it on, set the mode in `.env`:

```env
CHAT_ACCESS_MODE=widget
```

and start React as usual:

```bash
docker compose -f docker-compose.react.app.yml up --build -d
```

http://localhost:9980 is then a sample page with the widget. It uses the same containers as the other
modes. Internally the backend works in `single_chat` mode, and chats are stored as such.

The mode is for the whole server: while it is on, nobody can sign in there, and the sample page takes
the place of the chatbot's own page. Users' earlier chats are kept and appear again when the mode is
set back to `login`. To offer both a chatbot with sign-in and the widget, run them on two servers.
(The widget itself also works from a server in `single_chat` mode; only the home page differs.)

### In glygen-frontend (React)

`src/components/ChatbotWidget.js` is used like GlyGen's `FeedbackWidget`:

```jsx
import ChatbotWidget from "../components/ChatbotWidget";

<FeedbackWidget />
<ChatbotWidget />
```

The tab has the size of GlyGen's side tabs and takes the next free place on the page's right edge:

| Tabs on the page | Place of the chatbot tab |
|---|---|
| none | where Feedback would be |
| Feedback | below Feedback, where Sites would be |
| Sites, with or without Feedback | below Sites |

The chatbot component works this out itself, so pages pass nothing and the order of the components
does not matter. GlyGen's two components only tell it that they are on the page, with one line each
(and its import):

```jsx
// src/components/FeedbackWidget.js, first line of the component
useSideTab("feedback"); // import { useSideTab } from "./ChatbotWidget";

// src/components/sequence/SequenceDashboard.js, first line of the component
useSideTab("sites"); // import { useSideTab } from "../ChatbotWidget";
```

`top`, for example `top="38%"`, sets a fixed height instead. `label` is the text on the tab. Placed
on each page, the conversation ends when the visitor goes to another page; placed once in
`GlyGenApp.js`, it stays.

To add it, copy these files to the same places in glygen-frontend (none of them exists there):

```
src/components/ChatbotWidget.js
src/components/chat/ChatView.js
src/components/chat/CopyButton.js
src/components/chat/Message.js
src/components/chat/Tip.js            (tooltip)
src/components/alert/AccessNotice.js
src/css/chatbot.css
src/data/chatbotApi.js                (the API calls)
src/data/chatbotStorage.js
src/data/json/chatbotData.json        (texts)
src/utils/printChat.js
src/utils/useChat.js
src/utils/useSession.js
```

Then add the address of the chatbot server to `src/envVariables.js`, and `REACT_APP_CHATBOT_API` to
its Dockerfile next to the other addresses:

```js
export const CHATBOT_API = process.env.REACT_APP_CHATBOT_API || "http://localhost:9980/chatbot_api";
```

Next to it goes the chatbot server's [page token](auth-sessions.md#page-token), through
`REACT_APP_CHATBOT_TOKEN`:

```js
export const CHATBOT_TOKEN = process.env.REACT_APP_CHATBOT_TOKEN || "";
```

When the token of the server changes, glygen-frontend has to be built again with the new one. The script
version below needs nothing: its page comes from the chatbot server.

Then install the two packages that glygen-frontend does not have:

```bash
npm install react-markdown remark-gfm
```

Tried with glygen-frontend 6441db5 (December 18, 2026): it builds and the chat works on its Glycan
Search page.

### On other pages (script)

```html
<script src="https://CHATBOT-SERVER/widget.js" defer></script>
```

| Attribute | Default | |
|---|---|---|
| `data-label` | `Chatbot` | Text on the tab |
| `data-top` | Where GlyGen's Feedback tab is | Height of the closed tab (`%`, `px` or `vh`) |

It looks the same, but the chat runs in a frame, so its styles and the page's do not affect each
other. `GlyGenChatbot.open()`, `.close()` and `.remove()` control it from the page's own scripts.

Before using it on a public site:

- An https page can only show a chatbot that is served over https too.
- Only sites in `WIDGET_ALLOWED_SITES` may show the script version. The React version calls the API
  directly, which the backend allows from any site.
- The widget needs no sign-in, so anyone who can open it can use LLM credit. The
  [request limit](auth-sessions.md#request-limit) keeps one visitor from using much of it; the
  [page token](auth-sessions.md#page-token) stops only simple bots. Set a spending limit with the LLM provider, or a request limit in the web server
  in front of it.

## Settings

Optional, in `.env` or the shell:

| Variable | Default | |
|---|---|---|
| `REACT_PORT` | `9980` | Port of the React frontend; the default is also Streamlit's port |
| `WIDGET_ALLOWED_SITES` | `https://glygen.org https://*.glygen.org http://localhost:*` | Sites that may show the widget, separated by spaces |

The web server (nginx) in the container passes `/chatbot_api/` on to the backend; nothing else of the backend
is reachable through it.

## Develop

Needs Node 22.12 or newer (Docker builds bring their own).

```bash
cd apps/frontend_react
npm install
npm run mock                                 # stand-in backend: no database, no LLM calls
GLYGEN_CHATBOT_API_URL=http://127.0.0.1:8010 npm start   # in a second terminal: http://localhost:5173
npm test
```

Without `GLYGEN_CHATBOT_API_URL`, `npm start` uses the real backend on port 8000; start it with the
backend's [page token](auth-sessions.md#page-token) in the environment. `dev/mock-api.mjs` explains how to
switch the mock's mode and make it return errors.

| Path | |
|---|---|
| `src/index.js`, `App.js`, `Routes.js` | Entry point, app and its pages' paths |
| `src/envVariables.js` | API path and outside links |
| `src/data/` | `chatbotApi.js` (API calls, with axios), `chatbotStorage.js` (browser storage) |
| `src/data/json/` | `routeConstants.json`, `chatbotData.json` (texts shown to visitors) |
| `src/pages/` | `Home`, `Register`, `Widget` (the chat inside the widget), `WidgetDemo` (home page in `widget` mode) |
| `src/components/` | `ChatbotWidget.js`, `PageLayout.js`, and by area: `chat`, `navigation`, `input`, `alert` |
| `src/utils/` | `useSession.js` (access modes, sign-in), `useChat.js` (chats, questions, answers) |
| `src/index.css`, `App.css`, `css/` | GlyGen colours, page layout, `chat.css` (chat page), `chatbot.css` (conversation and widget) |
| `public/widget.js` | The widget for sites without React |
| `nginx/default.conf.template` | Web server settings |
