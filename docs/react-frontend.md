# React frontend and chat widget

A GlyGen-themed interface in `apps/frontend_react`, next to the Streamlit one. It uses the same
backend, database, chats and `.env`; nothing in the existing app changes. Built with React,
React-Bootstrap, MUI icons and axios, like [glygen-frontend](https://github.com/glygener/glygen-frontend),
whose colours and folder structure it follows. The pages have a title and GlyGen's logo
and funding information, without GlyGen's header and site map.

## Start it

Needs Docker Compose 2.24 or newer, and the same preparation as the Streamlit app (`.env` and an
ingested book).

```bash
docker compose -f docker-compose.react.app.yml up --build -d react
```

Open http://localhost:9981. Leave out `react` to start Streamlit (http://localhost:9980) as well.
`docker-compose.react.app.yml` includes `docker-compose.app.yml`, so both files manage the same
containers and data, and either can be used at any time.

`scripts/update_server.sh` updates the backend, database and Streamlit only. Run the command above
after it to update the React frontend.

## Modes

The interface asks the backend for its mode (`CHAT_ACCESS_MODE` in `.env`, see
[auth-sessions.md](auth-sessions.md)):

| Mode | What the visitor sees |
|---|---|
| `login` | Sign-in with a username, chat list, Log out. New users are sent to GlyGen's contact page; the administrator creates accounts at `/register`, which no page links to |
| `browser_history` | No sign-in; this browser's chats are listed |
| `single_chat` | One conversation, no list; a refresh starts an empty one |

As in Streamlit, the browser stores only the username and a random browser id. The access token
stays in memory (see [Sign-in token](auth-sessions.md#sign-in-token)).

## Chat widget

A **Chatbot** tab on the right edge of a page, like GlyGen's Feedback tab, that slides out a panel
with the chat. The tab is the panel's top left corner and also closes it (Esc does too). It uses
`single_chat` mode.

```bash
docker compose -f docker-compose.react.app.yml --profile widget up --build -d react-widget
```

This starts a second backend that is always in `single_chat` mode, so the widget works next to a
chatbot in any mode. It shares the database and loads its own models (about 1.3 GB of memory).
http://localhost:9982 shows a sample page with the widget.

If `.env` already has `CHAT_ACCESS_MODE=single_chat`, the second backend is not needed: the widget
also works from the normal frontend (sample page: http://localhost:9981/widget-demo).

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
src/components/alert/AccessNotice.js
src/css/chatbot.css
src/data/chatbotApi.js                (the API calls)
src/data/chatbotStorage.js
src/data/json/chatbotData.json        (texts)
src/utils/useChat.js
src/utils/useSession.js
```

Then add the address of the chatbot server to `src/envVariables.js`, and `REACT_APP_CHATBOT_API` to
its Dockerfile next to the other addresses:

```js
export const CHATBOT_API = process.env.REACT_APP_CHATBOT_API || "http://localhost:9982/api/v1";
```

and install the two packages that glygen-frontend does not have:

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
- The widget needs no sign-in and the backend has no limit per visitor, so anyone who can open it can
  use up LLM credit. Set a spending limit with the LLM provider, or a request limit in the web server
  in front of it.

## Settings

Optional, in `.env` or the shell:

| Variable | Default | |
|---|---|---|
| `REACT_PORT` | `9981` | Port of the React frontend |
| `REACT_WIDGET_PORT` | `9982` | Port of the widget server |
| `WIDGET_ALLOWED_SITES` | `https://glygen.org https://*.glygen.org http://localhost:*` | Sites that may show the widget, separated by spaces |

The web server (nginx) in the container passes `/api/` on to the backend; nothing else of the backend
is reachable through it.

## Develop

Needs Node 22.12 or newer (Docker builds bring their own).

```bash
cd apps/frontend_react
npm install
npm run mock                                 # stand-in backend: no database, no LLM calls
API_URL=http://127.0.0.1:8010 npm start      # in a second terminal: http://localhost:5173
npm test
```

Without `API_URL`, `npm start` uses the real backend on port 8000. `dev/mock-api.mjs` explains how to
switch the mock's mode and make it return errors.

| Path | |
|---|---|
| `src/index.js`, `App.js`, `Routes.js` | Entry point, app and its pages' paths |
| `src/envVariables.js` | API path and outside links |
| `src/data/` | `chatbotApi.js` (API calls, with axios), `chatbotStorage.js` (browser storage), `config.js` |
| `src/data/json/` | `routeConstants.json`, `chatbotData.json` (texts shown to visitors) |
| `src/pages/` | `Home`, `Register`, `Widget` (the chat inside the widget), `WidgetDemo` (sample page) |
| `src/components/` | `ChatbotWidget.js`, `PageLayout.js`, and by area: `chat`, `navigation`, `input`, `alert` |
| `src/utils/` | `useSession.js` (access modes, sign-in), `useChat.js` (chats, questions, answers) |
| `src/index.css`, `App.css`, `css/` | GlyGen colours, page layout, `chat.css` (chat page), `chatbot.css` (conversation and widget) |
| `public/widget.js` | The widget for sites without React |
| `nginx/default.conf.template` | Web server settings |
