# GlyGen Chatbot: features, upgrades and scores

This file covers:
- every major change, the commit it landed in and the files it touched;
- the evaluation runs that measured each change;
- a narrative of how the chatbot improved.

Keep it updated when a change lands or a full evaluation run finishes. Scores come from the files in `evaluation/results/`; method comparisons come from the research paper drafts (`workspace/research-paper/v1/`).

## 1. The story in brief

The chatbot began as a working retrieval-augmented generation (RAG) prototype: a PDF of *Essentials of Glycobiology* split into page chunks, a BGE reranker, gpt-4o, and a Streamlit page. Between August and early December it gained a proper structure: backend, frontend, ingestion and shared packages. It also gained user accounts, saved conversations, and chapter metadata, so every passage knew its chapter and NCBI link.

The main quality work came in a two-day sprint on December 18–19, measured at every step:

1. **Find the right part of the book.** Retrieval was rebuilt to do this:
   - Chunks follow the book's own section headings, not page breaks.
   - A question that names a chapter is routed to that chapter.
   - A small cross-encoder reranks the candidates.
   - No single chapter can crowd out the rest.
2. **Answer like a tutor, from the book only.** The model moved to gpt-6-luna, which judges preferred to gpt-4o at about 1/13 the cost. The prompt was rewritten to state facts directly, cite chapters inline and never use outside knowledge.
3. **Give the model enough evidence.** The context doubled from 6 to 12 passages. A low-effort planner adds sub-question searches for multi-part questions. This was the single largest gain: the book-key grade rose from 5.95 to 7.33.
4. **Polish the answer.** These changes made answers faster and more complete:
   - Quoted excerpts were removed from the model output (2.4 s faster).
   - Citations were fixed.
   - Prompt rules ask for the governing rule before the mechanism, full names with abbreviations, and reader-friendly lists.

Measured by an independent grader, the mean grade on the 15 graded questions rose from **6.9 to 8.2 out of 10** across these steps, and answers graded 7 or higher went from 11 to 14 of 15.

On December 20 the work turned to **running at scale and controlling access**:
- Postgres, OpenAI and frontend connection pools roughly tripled request throughput.
- Refused questions no longer call the LLM.
- Three access modes were added: login, browser history and single chat.
- A mobile scrolling fix was added.

The latest, not yet committed, round targets **completeness**. Its goal is that list questions find every item and the model sees more distinct information in the same space:
- one search per expected list item;
- removal of repeated text between chunks;
- an "include everything the sources support" rule;
- text for figures whose content exists only as an image.

## 2. Features by phase

### Phase 1: Foundation (July – December 10, 2026)

| Commit | Date | Feature | Main files |
|---|---|---|---|
| 61747a7, 4841c69 | Jul 2–10 | First prototype: ingestion, retrieval and Streamlit app with Docker setup | `src/glygen-chatbot/` |
| 0565d58 | Aug 13 | Docker images for ingestion and the app; startup and import fixes | `docker-compose.*.yml`, `docker/` |
| 4fe320a | Sep 23 | Restructured into `apps/backend`, `apps/frontend`, `apps/ingestion` and shared `packages/` | whole repository |
| f4f76f0 | Oct 1 | Robust JSON answer parsing (including Groq gpt-oss output), reranker clean-up, Groq (free) model option | `rag/generator.py`, `rag/reranker.py`, `packages/llm/groq.py`, prompts |
| bee4d97 | Nov 12 | User accounts and saved chat sessions in Postgres | `session/db.py`, `session/users.py`, `session/store.py`, `api/routes/auth.py` |
| 6faa6b6 | Nov 24 | Browser sign-in that survives refresh; registration page; chapter detection and NCBI chapter links | `browser_auth.py`, `pages/register.py`, `ingestion/chapters.py`, `config/chapter_urls.json` |
| 79cdc8d | Dec 4 | Correct chapter and source metadata in answers | `rag/source_meta.py`, `api/formatting.py` |

### Phase 2: Retrieval and grounding (December 18)

| Commit | Feature | Main files | Evidence |
|---|---|---|---|
| 5b9da03 | MiniLM cross-encoder replaces the BGE reranker; chapter routing with a +3.0 boost for named chapters; at most 3 chunks per chapter; refusal gate on reranker score; NCBI links for all 60 chapters | `rag/reranker.py`, `rag/retriever.py`, `ingestion/chapters.py`, `config/llms.json` | Routing plus MiniLM ranked the expected chapter first for 18/19 questions vs 15/19 with vector search alone, at +22 ms; BGE was no better, 5× slower and 1.1 GB |
| f0296fc | Section chunking (each chapter split on its own outline headings, back matter dropped); follow-up questions rewritten using the last 3 turns | `ingestion/sections.py`, `ingestion/chunker.py`, `rag/generator.py`, `session/helpers.py` | Correct chapter ranked first 41 more times vs 19 fewer on 348 questions (p = 0.006); follow-up refusals 5 → 0 of 24 |
| 18f579b | Inline chapter citations converted from source numbers | `rag/source_meta.py`, `rag/pipeline.py`, prompts | — |
| 41e55c0 | Login, logout and refresh behaviour | `browser_auth.py`, `browser_storage/index.html` | interface only |

### Phase 3: Model and voice (December 18)

| Commit | Feature | Main files | Evidence |
|---|---|---|---|
| d5e5e89 | gpt-4o replaced by gpt-6-luna (no temperature, medium reasoning) | `packages/llm/openai.py`, `config/llms.json` | gpt-6-luna preferred in 29 of 36 decisive comparisons (p ≈ 0.0003) at about 1/13 the cost |
| 8861e48 | Tutor voice: state facts directly, never mention "the passages" or what is missing; CPU-only PyTorch images | `prompts/openai/system.txt`, Dockerfiles | Smaller images; no GPU needed |

### Phase 4: More evidence per answer (December 18)

| Commit | Feature | Main files | Evidence |
|---|---|---|---|
| 1a068fc | 12 passages instead of 6 (6 per chapter); planner writes 3 sub-questions, each searched in parallel and reranked in one batch; high reasoning effort; answer outputs source numbers only (no quoted excerpts); completeness-first prompt (answer every part, numbered lists for "N items", mechanisms for "why") | `rag/pipeline.py`, `rag/generator.py`, `rag/reranker.py`, `config/llms.json`, prompt | Book-key grade 5.95 → 7.33; broad "answers the question" 4.11 → 4.55; chapter cited 83.3% → 88.3%; +0.4 s for sub-queries; no excerpts −2.4 s; high vs medium reasoning +0.37 book key |

### Phase 5: Citations and answer rules (December 19)

| Commit | Feature | Main files | Evidence |
|---|---|---|---|
| df51ce2 | Related chapters listed when they score close to the top; citation parser handles "[1, 10]"; one reference per list item; prompt rules: state the governing rule first, give reasons for exclusions, full name + abbreviation + class for named items | `rag/source_meta.py`, `rag/pipeline.py`, prompt, `config/llms.json` | Independent grade C2 → C3: 7.73 → 7.93 |
| b6b04e5 | Lists only for "N items" or ordered steps; each list item written as full name, abbreviation and what the book says about it | prompt | Independent grade C3 → C4: 7.93 → 8.20; automated book key 7.36 (2-run mean) |

### Phase 6: Scale, access and mobile (December 20)

| Commit | Feature | Main files | Evidence |
|---|---|---|---|
| 34cf934 | Connection pools: Postgres (thread-safe pool, 503 when full), shared OpenAI HTTP client with a concurrency limit, shared frontend HTTP session; health checks report pool state; planner now runs after the refusal check; names may contain digits; access modes `login`, `browser_history`, `single_chat` | `session/db.py`, `packages/llm/pool.py`, `api/access.py`, `api/routes/health.py`, `rag/pipeline.py`, `docker-compose.app.yml` | Non-LLM requests: ~107 → ~290 per second, p95 at 160 concurrent 6.5 s → 0.86 s; real questions at 20 concurrent p50 15.8 → 13.7 s; refused questions make 0 LLM calls (`workspace/loadtest/RESULTS.md`) |
| 559dc25 | Pool and session documentation | `docs/pools.md`, `docs/auth-sessions.md` | — |
| 5f240b7 | On phones, the question stays visible and the new answer scrolls into view | `apps/frontend/src/app.py` | interface only |

### Phase 7: Completeness (December 20, not yet committed)

| Change | Main files | Evidence so far |
|---|---|---|
| For "list N items" questions the planner makes one search per expected item (named with full name and abbreviation), keeping the best new chunk for each, up to N | `rag/generator.py` (`requested_count`), `rag/pipeline.py` | "Nine monosaccharides" question: 9 item searches; 5 of 5 answers listed all nine including GalNAc (before: 1 of 7 stored answers listed eight) |
| Reranker skips chunks that are 60% or more contained in a higher-ranked chunk, so the slot goes to new information | `rag/overlap.py`, `rag/reranker.py` | unit tests |
| Text repeated between chunks (the 200-character chunk overlap) is cut before the context is sent; the higher-ranked chunk keeps its full text | `rag/overlap.py`, `rag/pipeline.py` | 2.5–4.5% fewer context characters on the test question (3 runs) |
| Prompt: include every item and detail any source supports, even when brief or in another chapter; still no outside knowledge | `prompts/openai/system.txt`, `prompts/free/system.txt` | — |
| Figure text: `config/figure_text.json` adds the content of image-only figures as a chunk in the caption's chapter (first entry: Figure 2.4, the nine common monosaccharides) | `ingestion/chunker.py`, `config/figure_text.json` | chunk filed under Chapter 2; needs re-ingestion to go live |
| Item searches use 5 candidates each, which keeps the extra time under 1 s | `rag/pipeline.py` | 8.0 s → 0.9 s for nine item searches |
| OpenAI safety-filter refusals (for example `bio_policy`) return a polite answer instead of a 500; the evaluation records a failed question instead of stopping | `rag/generator.py`, `evaluation/regression_check.py` | found when a ricin question was blocked |
| Overlap detection by exact 30-character snippet sets instead of a character diff | `rag/overlap.py` | near-duplicate check 1.1 s → 0.01 s, trimming 0.4 s → 0.002 s per answer, same results |
| `CHROMA_COLLECTION` setting chooses the book collection (for testing a new ingest beside the live one) | `rag/config.py`, `ingestion/config.py` | — |

### React frontend and chat widget (December 23)

| Change | Main files | Evidence |
|---|---|---|
| Second frontend in GlyGen style (React, axios; source folders as in glygen-frontend) with login, browser history and single chat modes; Streamlit and `docker-compose.app.yml` are unchanged | `apps/frontend_react/`, `docker-compose.react.app.yml`, `docs/react-frontend.md` | 17 interface tests; answers are not affected, so no evaluation run |
| Chat widget for other pages, like GlyGen's Feedback tab, with its own `single_chat` backend; also a React component for glygen-frontend. The tab has the size of GlyGen's Feedback and Sites tabs and takes the next free place: below Sites, else below Feedback, else where Feedback would be | `apps/frontend_react/src/components/ChatbotWidget.js`, `apps/frontend_react/public/widget.js`, `docker-compose.react.app.yml` | one question answered through the widget and the real backend; the component built and tried inside a copy of glygen-frontend |
| Copy button on every question and answer, as on GlyGen's detail pages; answers keep their formatting in programs like Word | `apps/frontend_react/src/components/chat/CopyButton.js` | interface test; copied from the chat page and the widget with the mock backend |
| Server update script handles Streamlit, React and the widget: updates those that are running, `--react`, `--widget` and `--streamlit` start one; README covers both interfaces | `scripts/update_server.sh`, `README.md` | eight cases with a stand-in `docker` command, including a failed database update; one real run with React |
| Streamlit gets React's general improvements: copy button; confirmation before deleting; clear error messages; a failed question stays in the box; a refresh opens the same chat; welcome text with examples; how to get an account; clearer chat list; the last question and the start of its answer in view on desktop too | `apps/frontend/src/` (`app.py`, `copy_button.py`, `client.py`, `browser_auth.py`) | 29 Streamlit tests; browser checks with the mock backend, desktop and phone size |
| After a page refresh, an answer that is still being made is shown again until it is done, in `login` and `browser_history`, React and Streamlit, with or without streaming. It used to appear only after another refresh | `apps/backend/src/api/in_progress.py`, `api/orchestrator.py`, `useChat.js`, `client.py`, `pending_answer.py` | `tests/test_in_progress.py`, `test_frontend_auth.py`, interface tests; Chrome with the mock backend |
| `single_chat` and widget: a question that is still waiting is shown again after a refresh, with its answer but without earlier questions; the next refresh starts an empty chat | `useChat.js`, `chatbotStorage.js`, `app.py`, `browser_auth.py`, `browser_storage/index.html` | `tests/test_frontend_auth.py`, interface tests; Chrome with the mock backend |
| Widget: a waiting question is loaded only when the widget is opened; an answer that arrives while it is closed, or after a change of page, is kept until it was seen | `useChat.js`, `ChatbotWidget.js`, `pages/Widget.js`, `public/widget.js` | Interface tests; Chrome with the mock backend, React widget and script on another site |
| Streamlit: a printed answer starts below its question; without the sidebar (closed, or `single_chat`) it was moved to the next page as a whole. The question box is no longer printed | `apps/frontend/src/app.py` | Chrome PDFs of short and long chats, with and without the sidebar |
| Streamlit: a chat can be deleted while its question is still being answered; the Delete button did nothing and the dialog closed when the answer came | `apps/frontend/src/app.py` | `tests/test_frontend_auth.py`; Chrome with the mock backend, React and Streamlit |
| Streamlit: while a question waits, the half-written answer of the chat that was open before is no longer shown below it | `apps/frontend/src/app.py` | Chrome with the mock backend, two chats at once |
| Streamlit: the copy buttons are not printed, in all modes | `apps/frontend/src/copy_button.py` | Printed to PDF in Chrome |
| More complete and more careful answers: a question about how something is made gets a search for where in the cell and in what order; passages that start mid-sentence are shown to the model with the beginning of that sentence; findings the book calls early or uncertain are stated with that caution | `rag/generator.py`, `rag/whole_sentences.py`, `rag/pipeline.py`, `prompts/openai/system.txt`, `rag/prompts.py` | `tests/test_whole_sentences.py`; example questions and 15 study questions, see the end of this file |
| "What is X" for a glycan or epitope searches for and gives its structure; "the most X" says when no single one is named, then gives examples | `rag/generator.py`, `prompts/openai/system.txt`, `rag/prompts.py` | example questions, see the end of this file |
| React on wide screens: the scroll bar of the chat list is at the edge of the sidebar, next to the strip that hides the list, as in the menu on phones; it was 16px away from it. Streamlit's already was at the edge | `src/css/chat.css` | Interface tests; browser with 40 chats, desktop and phone size, React and Streamlit |
| Streamlit on phones: scrolling text stops 20px above the question box (was 8px), and 10px are left below it (was 12px). Wider screens as before | `apps/frontend/src/app.py` | Measured in the browser at phone size and desktop |
| React on phones: 10px instead of 20px above and below the question box, on the chat page and in the widget. Wider screens as before | `src/css/chatbot.css` | Measured in the browser at phone size, upright and sideways, and desktop |
| React on phones: the footer with the funding information no longer takes space below the question box. It is in the menu with the chats; in `single_chat` mode, which has no menu, it goes when the conversation starts. Sign-in page and wider screens as before | `src/pages/Home.js`, `src/css/chat.css` | Interface tests; browser at phone size, upright and sideways, and desktop |
| Chat widget on phones: the close button is in the top right corner, next to Print and Start over, and reaches down to the line below the heading, as GlyGen's side tabs stay on the right. It was at the top left. Wider screens as before | `src/css/chatbot.css`, `public/widget.js` | Interface tests; browser at phone size and desktop, React and script version |
| Shorter wait: planning starts during the first search, as soon as one of its first 4 passages is good enough that the question cannot be refused; the second search for the whole question runs while the planner is still working, and passages it has in common with the first are not scored again. Refused questions still make no LLM call | `rag/pipeline.py`, `rag/reranker.py` | 25 questions with the same saved plans, old and new code: text sent to the answer model identical for all, no planner call for the refused one. 4 cores, planner 3 s: 7.7 s → 5.5 s before the answer call. Rejected: a compressed (int8) reranker, which changed 8% of the passages and was no faster on a server with AVX2 only |
| All times in US Eastern time instead of UTC: log files and the day in their names, container logs, ingestion, and how Postgres shows times. Stored times are unchanged | `TZ` in the compose files, `timezone` of Postgres | Local server with its existing database: stored times identical before and after, new log lines and rows in Eastern time |
| Register page: the labels are "First Name" and "Last Name" | `src/pages/Register.js`, `apps/frontend/src/pages/register.py` | Interface tests; both pages in the browser |
| React: the boxes of the sign-in and register pages get the same highlight as the question box when they are selected. In Streamlit the three already look the same | `src/App.css` | Interface tests; measured in the browser on all three boxes, React and Streamlit |
| React works under a path behind another web server (`/glycochat/`), without a setting; before, the page stayed empty there because it asked for its files and the API at the root of the site. Same for the widget script | `vite.config.js`, `src/envVariables.js`, `src/index.js`, `public/widget.js`, `nginx/default.conf.template` | Interface tests; browser at the root and behind Apache under `/glycochat/` with the mock backend: sign-in, answer, refresh, streaming; the widget opens on another site |
| `no-new-privileges` removed from the compose files: on a server the ingestion did not start with it (`exec /usr/local/bin/python: operation not permitted`). The containers still have no system rights (`cap_drop: ALL`), and the backend and ingestion do not run as root | `docker-compose.*.yml`, `docs/server-access.md` | Ingestion (60/60 chapters) and React start on that server, updated from the run 4 version |
| Security: Postgres, API and ChromaDB ports only from the server itself (pgAdmin through SSH); database login and `AUTH_SECRET` only in `.env`, random, no defaults in the code; backend, ingestion, Streamlit and React do not run as root; run as root, `setup_env.sh` creates a server account without login for the backend and ingestion (random name, only in `.env`) | `docker-compose.*.yml`, Dockerfiles, `scripts/setup_env.sh`, `scripts/set_db_login.sh`, `scripts/update_server.sh`, `docs/server-access.md` | Fresh install and update of an old database in Docker |
| A question that fails keeps its message ("Something went wrong and there is no answer...") in the chat: saved in `messages` with `failed = TRUE` (schema update 6) and the tokens used, so it is still there after a refresh and on paper. Not part of what the model reads as earlier conversation | `api/orchestrator.py`, `session/store.py`; `ChatView.js`, `useChat.js`; `app.py` | All tests; Chrome with the mock backend |
| The server log is also written to text files, one per day, in the folder `LOG_DIR` (default `./log`), kept for `LOG_DAYS` days (default `infinite`; `nolog` writes none) | `apps/backend/src/api/log_file.py`, `docker-compose.base.yml` | `tests/test_log_file.py`; trial containers |
| With streaming, the waiting line says what is being done ("Searching the book...", "Preparing the answer...", "Writing the answer..."); never printed. `messages.step_seconds` (schema update 5) records how long each step of an answer took, with or without streaming; not shown to users. Answers unchanged | `rag/pipeline.py`, `rag/stage_timer.py`, `api/answer_stream.py`; `ChatView.js`, `useChat.js`; `pending_answer.py`, `app.py` | All Python and interface tests; Chrome with the mock backend |
| `CHAT_STREAMING` (default off): answers are shown while they are written, in React and Streamlit and in all modes. New endpoint `/api/v1/chat/stream`; `/chat` is unchanged. Sends the text so far with the same chapter references as the finished answer; falls back to the normal way if streaming fails | `apps/backend/src/api/answer_stream.py`, `rag/partial_answer.py`, `rag/generator.py`; `apps/frontend_react/src/data/chatbotApi.js`, `utils/useChat.js`, `components/chat/ChatView.js`; `apps/frontend/src/client.py`, `pending_answer.py`, `app.py` | 258 Python and 28 interface tests; both settings in Chrome with the mock backend |
| React: one tooltip in GlyGen's style for all buttons and chat names, instead of the browser's own; hover colours as on GlyGen's search page (light blue for links and icons, dark blue for solid buttons, pale blue rows) | `apps/frontend_react/src/components/chat/Tip.js` and the components that use it, `App.css`, `css/` | 25 interface tests; hovering over every control in Chrome in all four React modes, with the mock backend |
| Clicks and mouse pointers. React: the footer logo's link covered the whole width of the page; the Copy tooltip caught clicks and text selection; larger click areas for Copy, Print and Log out; a click next to the question box puts the cursor in it; New chat reuses a chat that is still empty; hand, text and no-drop pointers; GlyGen's arrow on the strip that hides the chat list. React and Streamlit: larger delete icon | `apps/frontend_react/src/App.css`, `css/`, `components/chat/`, `utils/useChat.js`, `pages/Home.js`; `apps/frontend/src/app.py` | 24 interface tests; real mouse events in Chrome in all four React modes and in Streamlit, with the mock backend |
| React: the chat list can be hidden on wide screens (strip with an arrow, as on GlyGen's list pages); PRINT button and print styles for the whole chat, with the chat list only if it is visible; on phones Print and Log out are icons; the widget has a print icon that prints only the conversation | `apps/frontend_react/src/pages/Home.js`, `components/navigation/TitleBar.js`, `css/chat.css`, `App.css`, `components/ChatbotWidget.js`, `utils/printChat.js`, `css/chatbot.css` | 22 interface tests; screenshots and PDFs from Chrome at 1280, 375 and 320 px with the mock backend |
| Unique text of a dropped near-duplicate passage (often a section's last sentence) is added to the passage that stays, within the same chapter | `apps/backend/src/rag/overlap.py`, `pipeline.py` | all 67 affected passages of the index, both steps: nothing of 30+ characters lost, no repeats; 16 questions without LLM calls: same number of passages, no repeats; effect on answers not measured |
| Compose files split: `docker-compose.base.yml` (shared services), `docker-compose.streamlit.app.yml` (was `docker-compose.app.yml`) and `docker-compose.react.app.yml`, so starting one interface never starts the other | `docker-compose.*.yml`, `scripts/update_server.sh` | same settings as before for every service; switches both ways on the test server |
| React uses Streamlit's port (9980), so one interface runs at a time; `scripts/update_server.sh --react` and `--streamlit` switch between them | `docker-compose.react.app.yml`, `scripts/update_server.sh` | cases with a stand-in `docker` command; real switches both ways |
| Streamlit: a question goes on in the background while another chat is open (React already did this); open chat lines up with the others in the list; copy button next to its answer; an unknown username no longer mentions `/register`. React: 2px more room above the copy buttons | `apps/frontend/src/pending_answer.py`, `apps/frontend/src/app.py`, `apps/frontend/src/copy_button.py`, `apps/backend/src/api/access.py`, `apps/frontend_react/src/css/chatbot.css` | 31 Streamlit tests, backend and interface tests; browser check with the mock backend |
| `CHAT_ACCESS_MODE=widget` for React: the home page is a sample page with the chat widget, working as `single_chat`; replaces the separate widget containers, port 9982, `/widget-demo` and the script's `--widget` option | `apps/backend/src/api/access.py`, `apps/frontend_react/src/pages/Home.js`, `docker-compose.react.app.yml` | backend and interface tests; browser check without LLM calls |
| Docker images and containers named `glycochatbot-<service>`; the project and data volumes keep the name `glygen` | `docker-compose.app.yml`, `docker-compose.react.app.yml`, `docker-compose.ingest.yml` | running server switched over with all chats kept |
| React: questions in blue on the sidebar's light grey, in a plain box; line breaks inside pasted sentences are joined | `apps/frontend_react/src/css/chatbot.css`, `apps/frontend_react/src/components/chat/Message.js` | interface test; browser check |
| React: signed-in user at the left edge of the title bar, Log out at the right | `apps/frontend_react/src/components/navigation/TitleBar.js`, `apps/frontend_react/src/App.css` | browser check at three sizes |
| React: a page refresh opens the chat that was open, not the latest one | `apps/frontend_react/src/utils/useChat.js`, `apps/frontend_react/src/data/chatbotStorage.js` | interface test; real refreshes in a browser with the mock backend |
| Welcome text and "Who are you" answer name only *Essentials of Glycobiology*, the one source at present | `apps/frontend_react/src/data/json/chatbotData.json`, `apps/backend/src/session/about.py` | tutor introduction and interface tests |
| Chat list shows the latest 100 chats instead of 30 (backend, so in Streamlit too) | `apps/backend/src/session/store.py` | database test with 105 chats |

### Natural tone in the prompt (December 28, commit 359918d)

The system prompt (`prompts/openai/system.txt`, with the same text in `apps/backend/src/rag/prompts.py`) now asks for the voice of a tutor in every answer:
- plain, connected sentences, without catalogue wording such as "is identified as" or "a named example";
- questions about "the most X" open with "There isn't one ..." when no source names one, and say it only once;
- structures stay in the notation of the sources, and notation is explained only when asked;
- cautions such as "early evidence" and "appears to" stay with their fact.

A version with three sample questions and answers in the prompt (milk oligosaccharides, penicillin and vancomycin, *H. pylori*) was tested as well and not adopted: it gave no measurable gain over the rules alone and made the prompt about 550 words longer.

11 example queries, 3 answers each, judged blind by gpt-6-luna:

| | Old prompt | Rules only (adopted) | Rules and samples |
|---|---|---|---|
| Natural tone (1-5) | 4.06 | 4.27 | 4.21 |
| Useful (1-5) | 4.76 | 4.67 | 4.67 |
| Grounded (1-5) | 4.91 | 4.91 | 4.85 |
| Expected facts stated, of 159 | 129 | 136 | 136 |
| Answers with stiff phrases, of 33 | 3 | 0 | 0 |

The 15 graded questions were run with rules and samples, not with the adopted rules-only version. Two runs: book key 7.99 and 7.94, overall 8.27 and 7.93. The old prompt, one run: 7.78 and 8.13. The differences are within normal variation. An earlier rule asking for short sentences was dropped after a test in which fewer expected facts were stated. The 109 and 384 broad questions have not been run with this prompt.

Results: `evaluation/results/tone_examples.json`, `tone_study_old.json`, `tone_study_1.json`, `tone_study_2.json`.

**Run 10 and the second example set, answered again with the tone rules and graded again (commit 359918d, 2026-12-28).** These grades replace the earlier ones for run 10 (142) and the example questions (101).
- Run 10: 9.66, 145 of 150: easy 9.80, medium 9.60, hard 9.60; 11 answers at 10, none below 8 (run 9: 9.53, 143). Lost: Q6 (2), Q3, Q13 and Q15 (1 each), all missing details. The gap of Q3 (one displacement or two) is chance: stated in 11 of 11 other saved answers.
- Example questions: 9.27, 102 of 110, none below 8. Lowest: both Sda questions (8), which give the longer, related structure as Sda.
- Time on the test server, 15 questions in one chat: 15.3 s mean, first words after 8.0 s.
- The lead over run 9 is within judgement and is not credited to the tone rules.

**Automated check of the committed version (359918d, 2026-12-28), against the version before the tone rules (`check_study_*`, `check_broad`).** gpt-6-luna writes and judges. 15 study questions twice, 109 broad questions once.

| | Before | With tone rules |
|---|---|---|
| Study questions: book key (each run) | 8.05 (8.09, 8.01) | 7.97 (7.93, 8.01) |
| Study questions: overall (each run) | 8.13 (8.20, 8.07) | 7.97 (8.00, 7.93) |
| Errors listed per run | 0 | 2.5 |
| Broad: answers | 4.67 | 4.62 |
| Broad: groundedness | 4.88 | 4.94 |
| Broad: expected chapter cited | 93.6% | 94.5% |
| Broad: median words / seconds | 203 / 16.9 | 207 / 16.2 |

No refusals, no failed questions, no groundedness below 4. The score differences are within normal variation. The errors listed (Q2, Q5, Q8, Q9, Q15) are mostly wording; earlier versions had up to 1.7 per run, so this is worth watching. The follow-up "Which enzyme starts the first step of their synthesis?" fell from 5 to 2: the enzyme (ALG7) was not named. It varies in earlier versions too (1, 5, 5).

The 11 example questions were not run again: the 33 answers with rules only in `tone_examples.json` used this same prompt.

### The planner handles follow-up questions (December 28, not yet committed)

Before, a message was rewritten as a full question only if it had a word such as "it", "that" or "one". Short follow-ups without one were searched without their topic. Now the planner decides, in up to two calls:

- The first call reads the message without the chat, during the search. A question that names its own subject is used as typed; an off-topic question is refused. Neither sends the chat to the planner.
- Only a follow-up gets a second call, with the chat, and is searched and answered as a full question. A short message that plainly points back ("Why not?", "Which enzymes make it?") goes straight to this call.
- The second call gets the last 3 questions with answers and up to 30 older questions, the latest 10 of them with the first 700 characters of the answer. Older messages that name no topic ("Why not?") are left out.
- It names the past answers that are needed. The answering model gets up to 3 of them in full, as conversation, not as a source.

Saved chats are not changed; the database gets one new column (`messages.names_topic`).

| Simulated chats | Right |
|---|---|
| The 10 follow-ups that were used to find the fault, 3 answers each (21 of 30 before) | 30 of 30 |
| 5 more follow-ups, 2 answers each | 10 of 10 |
| A second follow-up, with the topic two messages back, 2 answers each | 16 of 16 |
| Going back to an older question or repeating it, 2 answers each | 12 of 12 |
| Pointing to older questions or answers ("the second point of your first answer"), 8 messages, 3 answers each | 23 of 24 |
| New questions, 6 of them on something an earlier answer mentions: used as typed | 20 of 20 |

Checked by looking for the key fact and reading the openings; answers without it were read in full. In two of the 12, "which enzyme starts the chain" was answered with xylosyltransferase, which starts the linker, without naming EXTL3; this also happens without past answers in part of the answers. The one miss was "Does tunicamycin affect heparan sulfate?": it described heparan sulfate without saying that no effect is described (2 of 6 more answers with past answers, 1 of 6 without). EXTL3 was misspelled in two of 112 answers.

| 12 chats of the broad set, 24 follow-ups, one run each | 359918d | Now |
|---|---|---|
| Answers the question (1–5) | 4.75 | 4.83 |
| Grounded (1–5) | 4.79 | 4.87 |
| Refused | 0 | 0 |

Within normal variation.

These answers were written while one planner call read the chat for every message. With the two calls: 51 of 51 right (each of these messages once), all 14 new questions used as typed without reading the chat.

| 50 new questions, 59 follow-ups and 12 off-topic questions | One call with the chat | Word lists only | Two calls (used) |
|---|---|---|---|
| New questions recognised | 50 of 50 | 25 of 50, the others read with the chat | 50 of 50 |
| Follow-ups taken for new questions | 1 to 3 of 59 | 0 of 59 | 3 of 59 |
| Off-topic questions recognised without the chat | – | Not safe: 5 of 201 follow-ups would have been refused | 12 of 12 |
| Planner input for a new question, chat of 26 questions | 3,898 tokens | 523 or 3,898 | 651 |

The 3 of 59 are "Which enzyme adds fucose?", "What is the sequon?" and "Do lectins bind?", which can be read either way; the answering model still sees the last three turns.

The three versions, measured in the same way:

| | 359918d: rewrite if a reference word occurs | Intermediate: one planner call, always with the chat | Final: two calls, chat only for follow-ups |
|---|---|---|---|
| Planner gets | The message (after the rewrite, if any) | The message and the chat | The message; a follow-up again with the chat |
| Extra call | One short rewrite call for messages with "it", "that", "one" … | None | A second planner call for follow-ups that do not plainly point back |
| Answering model gets | Last 3 questions and answers | The same, plus past answers that the planner names | The same, plus past answers that the planner names |
| New question | 2.9 s; 505 / 152; $0.13 | 3.5 s; 3,682 / 201; $0.47 | 2.8 s; 633 / 157; $0.14 |
| Follow-up that points back | 5.0 s; 904 / 289; $0.23 | 4.6 s; 3,678 / 318; $0.53 | 4.5 s; 3,678 / 286; $0.51 |
| Other follow-up | 3.0 s; 439 / 188; $0.14, but searched without its topic | 4.3 s; 3,679 / 286; $0.51 | 5.6 s; 4,309 / 349; $0.61 |
| Off-topic, refused | 0.3 s; no call | 2.7 s; 3,680 / 188; $0.46 | 1.2 s; 681 / 32; $0.08 (2.2 s and $0.12 before searches were left out; measured later, 8 questions) |

Each cell: median time until writing starts; mean planner and rewrite tokens per message, input / output; cost per 1,000 messages at list prices ($0.10 and $0.50 per million), without the answer itself. 30 messages in one chat of 15 questions (10 new, 8, 8 and 4 off-topic), one run on a laptop. An earlier run of the last two versions gave 3.8, 4.8, 4.1 and 2.2 s, and 2.9, 4.8, 5.6 and 1.5 s.

In all three versions the answering model always gets the last 3 questions and shortened answers, also with a new question: about 2,850 characters, roughly 700 tokens or $0.07 per 1,000 questions. This is kept on purpose: it still gives the context if a follow-up is taken for a new question. Only the planner is spared the chat.

Results of the search as typed are dropped for a follow-up, not added to: they were found without the topic. How the passages and past answers are put together is described in `docs/response-quality.md`.

Compared on the way:

- Planner wording, 14 new questions and 15 follow-ups in one chat, 3 times each. New questions kept as typed: 36 of 42 with the rule "a message that names its own subject is complete", 40 with "what is missing in the message", 42 with "read the message alone first" (used). Follow-ups recognised: 45, 45 and 44 of 45.
- Start of older answers for the planner, 3 questions about older answers, 3 times each: right in 4 of 9 without, 5 with 200 characters, 9 with 700.
- Full past answers for the answering model, "You mentioned two first steps, what is the second?": 6 of 6 with, 3 of 6 without.
- Ranking past answers together with the book passages, not adopted: for "Explain the second point of your first answer" the wrong answer came first; with a full question past answers often ranked above the book.

The 15 graded, 11 example and other 103 broad questions were not run again. The graded and example answers come from long chats, so it was checked that the planner uses these questions as typed there: 98 of 98 (each set in one chat, and both in one chat of 26 questions, twice each).

**Misspelled words and off-topic questions (same version).** The old rewrite call also corrected spelling, as a side effect and only in messages with a word such as "it". Without it, "Where is kitin found and what breaks it down?" was refused. Now words that neither the books nor the embedding model know are corrected by the planner before the search, also in first questions.

| Main passages the same as for the correct spelling (of 12) | 359918d | Two calls, no correction | With correction |
|---|---|---|---|
| "What do selctins bind?" | 0 | 0 | 12 |
| 8 misspelled questions without "it", mean | 6.0 | 6.0 | 11.5 |
| 4 misspelled full questions with "it", mean | 10.75 | 6.0, one refused | 11.75 |
| 4 questions without their hyphens, mean | 10.5 | 10.75 | 11.5 |

- In 582 test messages 5 have such a word: "siayl", which is misspelled, and "summarize" (twice), "curable" and "bake", which are left as they are. None of the 15 graded questions has one; "What is siayl lewis x" is a test question.
- Real names not in the books (quimbolase, olipudase, sotatercept) are left as they are: 4 of 5 tried. "Neoglycolipidoids", an invented word, became "neoglycolipids".
- A misspelled question waits for the planner: 3.0 s until writing starts, 2.6 s for others.
- The question is saved as typed; the searched wording is saved in the new column `messages.searched_question` and used for the planner and the answering model later in the chat.
- Off-topic: the first call plans no searches for them. 84 of 84 (28 questions, 3 times) recognised; 385 of 386 real questions still get their searches (the other one is about "the end of this chapter"); 24 of 25 borderline questions too (not "What is machine learning?", which is still searched as typed). Follow-ups taken for new questions: 14 of 176, 13 without this change; most of them can be read either way.
- Four chats of three messages with real answers: 11 of 12 right; "Why not in humans?" after "Which organisms make chitin?" got facts on chitin without saying that the book gives no reason (the known weakness above). The searched wording was saved for the 10 that needed one.

**Off-topic, unclear and unanswered questions get different replies (same version).** All of them used to read "I could not find sufficient information in my sources". Now the first planner call also runs for first questions and says whether they are complete; the second one can ask the user for what is missing; and the answering model reports if no source answers the question, instead of giving other facts about the topic.

| Check | Before | Now |
|---|---|---|
| 8 questions that the book does not answer, 2 times: told so and asked for more context | 2 of 16 | 14 of 16 |
| "What is the largest glycan known?" and similar, 6 to 10 answers: still answered | all | all (1 of 4 refused without the added exception) |
| Off-topic, 28 questions, 3 times: recognised by the first call | 84 of 84 | 84 of 84 |
| Real questions taken as complete | 385 of 386 | 385 of 386 |
| Follow-ups taken for new questions | 14 of 176 | 18 of 176 (they get the last 3 questions and answers anyway) |

- "Tell me something about what I mentioned in my first chat" was answered about the first question, also after 5 questions on other topics. In an empty chat it is asked for context.
- "Tell me more about my last question" used to show the list of questions. It is answered now.
- Not solved: "How many tonnes of it are sold each year?" gets the tonnes of chitin waste. "Why do plants not make sialic acid?" was answered once and refused once; the book only says that reports of it are doubtful.
- Cost: a refused first question now needs one short planner call ($0.08 per 1,000, about 1 s). Other first questions send about 170 more planner tokens ($0.02 per 1,000).
- Regression against 359918d (gpt-6-luna writes and judges). 109 broad questions, once: none refused (0 before), answers 4.64 (4.62), groundedness 4.88 (4.93), below 4 for groundedness 2 (0), expected chapter cited 92.7% (94.5%). 15 study questions, 2 runs: book key 7.81 (7.96), overall 8.06 (7.96), errors listed 7 (5). All within the usual variation between runs.

**Questions too far back, pictures, and "Understood as" (same version).**

- The planner gets the number of questions in the chat and the numbers it is not shown. 13 cases, 3 times each, real planner: 39 of 39 right. In a chat of 35 questions "my first chat" is asked back ("What was your first question about?"; replies ask only for the context and do not explain what the chatbot cannot see), in one of 33 it is resolved, because question 1 is then still among the 30 older ones.
- "Explain the figure I uploaded" got "Could you upload the figure ...?", although nothing can be uploaded. It asks for a description in words now (9 of 9).
- Both interfaces show how a question was understood, if not as typed, below the question and with a copy button. The stream sends it before the answer (`searched_question`). The reply "I understood your question as ..." is gone, as the line says it.
- Are genuine questions wrongly asked for context or refused? New ones: 44 fresh questions, all taken as complete, 43 answered; the other one ("when was the first glycosyltransferase cloned") is not in the book. Follow-ups: 0 of 86 planner checks asked back, after two fixes ("Can you summarize this chat?" had counted as off-topic, and the planner takes the likelier of two readings now); 12 real chats of 3 questions from the broad set: 36 of 36 answered.
- Can the search alone (score below -5.0) recognise off-topic messages? 671 messages, local search only. Off-topic: 40 of 40 below. New questions: 1 of 430 below (-5.2). Follow-ups without their chat: 44 of 176 below, 23 of them without a word that points back ("Is there a treatment?", "Explain step 2"). So it would be enough for the first question of a chat, but not later in a chat, where the planner call is needed. Decided: first questions are searched first, and the planner is asked only if nothing fits (0.3 s for the search, 1 s for the call, $0.08 per 1,000), because the reply is then the right one also for unclear questions.
- Why no searches are planned for off-topic questions: the call is shorter (32 instead of 123 output tokens, 1.2 instead of 2.2 s, $0.08 instead of $0.12 per 1,000), and "complete, but no searches" is the sign for off-topic that the separate replies rely on.
- Pictures, not built: gpt-6-luna described one figure of the paper correctly in one call (2.4 s, 3,113 / 130 tokens, about $0.38 per 1,000 pictures).

This version counts as run 10 and example queries 2, not as a new run. Run 10 therefore stands for three improvements since run 9: the changes from the example queries, the tone of the prompt, and follow-up questions. The graded answers (145 of 150 and 102 of 110) were written by 359918d, before the follow-up change.

Later the same day: "Understood as" got a box of its own, like the question's but in italics and with its copy button above it, in React (all modes and the widget) and Streamlit. Copying it from Streamlit into Word pasted the typed question; fixed. Streamlit showed it only once the answer was finished; now, like React, as soon as the planner has it (with `CHAT_STREAMING` on), also after a page refresh.

"Understood as" now shows corrections only (spelling and hyphens). It showed completed follow-ups too, but the user knows what they are asking about. The corrected wording has a column of its own, `messages.corrected_question` (schema update 9); `searched_question` stays internal and is still used for the search and for later answers. Questions from before this update show no box. Checked with the real planner: 7 of 7 typos corrected, 5 of them in follow-ups, and a correct follow-up left alone. A typo that is itself a known word ("lesson" for "lectin") is not corrected; see docs/response-quality.md.

The corrected words are bold in "Understood as". In React the box kept the line breaks of text pasted from a PDF, which the question box joins; now both join them. Streamlit joined them on the page and now also when copying.

Scrolling with "Understood as" (React and Streamlit): the box appeared below the visible part while waiting (React), and the answer could start below it, because only the question was placed (a quarter down). The page now scrolls when the box appears, and an answer starts at the middle at the lowest, also after a long question without a correction.

### Free option brought up to date (December 28, not yet committed)

The free option (Groq, gpt-oss-20b) had no planner and an older prompt. It now has:

| Change | Files |
|---|---|
| Planner that only reads the question: spelling, follow-ups, separate replies for off-topic and unclear questions. Its searches are not run (`max_extra_chunks` 0), and it starts together with the search | `config/llms.json`, `rag/pipeline.py`, `rag/config.py` |
| `planner_earlier_answers`: how many older answers the planner sees in part (10 paid, 3 free) | `packages/llm/config.py`, `session/helpers.py` |
| Extra instruction, only without part searches, to write the topic into a follow-up. If any planner still returns a follow-up unchanged, its search terms are added | `rag/generator.py` |
| Short version of the tone and completeness rules; no remarks on what the sources do not cover | `prompts/free/system.txt` |

First questions take 1.6 s, as before (2.7 s with the planned searches, so these were left out). They now take 2 calls instead of 1, and a free Groq key allowed 100 calls a day. Checked with 11 messages per version and 7 more after the last fixes; not graded. The paid option's prompts and settings are unchanged. All differences: `docs/choose-llm.md`.

### Hybrid search and at least two planned searches (December 28, not yet committed)

**Reason: the grades of the version with the follow-up planner (commit 298f741).** Run 10: 9.46, 142 of 150 (359918d: 145). Example questions: 8.72, 96 of 110 (359918d: 102). "are there glycans in pig" got 5: the answer never mentioned pigs. Asked 10 times each, 359918d or older named pigs in 8 answers, 298f741 in 4. Causes:
- The main search found no passage on pigs, in both versions; its best one was about cell lines called "Pig mutant".
- The planner's searches used to make up for it, but the new planner call gave a single search for short questions more often: 53% of 66 tries, against 21% before. The tests of the follow-up change had not looked at this.

**Changes.** (1) Keyword search (BM25) with the words of the corrected question adds 10 candidates to the search by meaning, in both model options; the reranker chooses (`docs/response-quality.md`, "Hybrid search"). (2) The planner is told to give at least two searches: a single one in 0 of 66 tries, off-topic messages (9 of 9) and follow-ups (9 of 9) still recognised. (3) If the planner changes a word besides the misspelled ones, the misspelled ones are still corrected (before, the whole correction was dropped).

**Before and after (`hybrid_old.json`, `hybrid_new.json`; gpt-6-luna writes and judges).**

| | 298f741 | New |
|---|---|---|
| Pig question, 10 answers: name pigs / alpha-Gal / Neu5Gc | 6 / 4 / 0 | 10 / 10 / 10 |
| Pig question: answers the question, 1 to 5 | 4.50 | 5.00 |
| "glycans in horses", 3 answers | 3 refused | 3 answered (answers 2.33, grounded 4.67) |
| 10 example questions, twice: answers / grounded | 4.80 / 4.90 | 4.85 / 4.95 |
| 15 study questions, 2 runs: book key | 8.02 (7.99, 8.05) | 8.15 (7.90, 8.39) |
| Overall | 7.90 (7.80, 8.00) | 8.17 (8.13, 8.20) |
| Errors listed, 30 answers | 4 | 3 |
| Seconds, study questions | 16.5 | 17.0 |

The gain on study questions is within the usual variation. Q15 stays the weakest: the passage on methylation analysis is found, but the answer often leaves it out. On the free option only the search was checked: 0.08 s more, and the passages on pigs, horses and fish are found. The 109 and 384 broad questions have not been run with answers.

Tried, not adopted: looking up only rare words (one right pig passage in the top 12, against three to five).

**Run 10 and the second example set, answered by this version and graded again (commit d960321, 2026-12-28).** These grades replace all earlier ones for run 10 and the example questions.
- Run 10: 9.53, 143 of 150: easy 10.00, medium 9.40, hard 9.20; 11 answers at 10, lowest 7. Level with run 9 (143). Lost: Q15 (3), Q6 (2), Q10 and Q13 (1 each), all missing details.
- Example questions: 9.63, 106 of 110, none below 9. The pig question went from 5 to 10. Lost: siglecs (CD22, masking), glycosphingolipid (polyglycosylceramides) and both Sda questions, 1 each.
- 14.1 s mean per answer in the test app (15 questions in one chat).

Causes of the lost points, from the sources each answer was given:
- Q15, methylation analysis: the passage was not among the sources, because the planner put branching and linkage in one search. Not caused by keyword search (same result without it) or by the rule for two searches (long questions get 2.9 searches, 2.8 before). In 20 new plans the passage was found 17 times.
- Sda: asked alone, the longer, related structure is given as Sda in 0 of 20 answers. In the graded chat, after the answer to "What is the function of Sda", it is in 10 of 10 answers to "What is the Sda epitope": the model repeats the mistake of its earlier answer.

Tried on Q15, no effect: telling the planner to give things named side by side a search each (17 of 20 as well). Tried on Sda, worse: a prompt rule that a "related" structure is a different one (first Sda question in the chat: 9 of 10 wrong, 2 of 10 without the rule; second: 10 of 10 with and without).

### Earlier answers only with a follow-up (December 28, not yet committed)

A question that the planner finds complete is answered without the last 3 questions and answers (`rag/pipeline.py`). Follow-ups still get them, as do all messages if the planner fails. Reason: in the graded example questions the model repeated a mistake of its previous answer.

| Same place in the graded chats, gpt-6-luna | With the last 3 answers | Without them |
|---|---|---|
| "What is the Sda epitope", after an answer with the wrong structure: wrong again | 10 of 10 | 1 of 10 |
| "What is the function of Sda": wrong structure | 2 of 10 | 0 of 10 |
| 15 study questions, book key / original key, mean of 2 runs | 8.01 / 8.23 | 8.12 / 8.23 |
| Earlier messages sent to the model, typical | 2,577 characters | 0 |

In 120 tries with 30 follow-ups the planner took none for a new question, and in 24 tries with 6 new questions none for a follow-up. A follow-up still gets the chat, so it can still repeat a mistake of the answer it refers to.

**Graded again with this version (commit 21174cd, 2026-12-29).** These grades replace all earlier ones for run 10 and the example questions.
- Run 10: 9.73, 146 of 150: easy 10.00, medium 9.60, hard 9.60; 12 answers at 10, lowest 8. Best so far (run 9: 143); no answer lower than in any earlier run. Lost: Q6 (2), Q13 and Q15 (1 each), all missing details.
- Example questions: 9.63, 106 of 110, none below 9. Both Sda answers give the structure of the book now. Lost, 1 each: COSMC (O-GalNAc synthesis), CD22 (siglecs), polyglycosylceramides (glycosphingolipid), the name CT antigen (Sda epitope).
- 16.3 s mean per answer in the test app, first words after 13.1 s (15 questions in one chat). The times to the first words in earlier entries (8.0 s and 9.4 s) are only the last step before writing; from the question they were 12.7 s and 14.6 s.
- From the passages each answer was given: Weibel-Palade bodies, COSMC and polyglycosylceramides were not among them, CD22 only by name; the alpha rule (Q6) and the CT antigen were there and not used.

### Preferences for a chat, and styles for one answer (December 28, not yet committed)

**Preferences for the answers of a chat.** "Keep answers short from now on" or "Always answer in Spanish" is about every later answer, not about one question. Complete questions are answered without the earlier messages, so such a wish is kept separately:

- The planner finds it, in the call it makes anyway, whether it is a message of its own or part of a question. It returns only what is new and which saved ones go, so it cannot lose the others.
- The list is saved with the chat (`chat_sessions.preferences`, at most 10 of 200 characters) and given to the answering model with every question, just before it. It goes before the rules on style and length, but not before those on grounding, citations and output.
- A question with a preference is searched without it, and searches stay in English whatever the language of the answers. This starts the search again, so such a message takes 1 to 3 seconds longer.
- A message with only a preference gets a short reply that lists what is kept, without a search result or a call of the answering model.
- Answers without references cannot be asked for.
- It needs the planner: with `sub_queries` 0 nothing is kept.

**Style for one answer.** It is used once and goes before the preferences of the chat; those that do not conflict still hold.

| The user writes | Used for |
|---|---|
| "Give that in a table", "Shorter please" | The last answer, given again in the new form |
| "Put your first answer in bullet points", "Give the answer about chitin in Spanish" | That earlier answer, which the model then gets in full |
| "Explain chitin in two sentences" | The answer to this message |
| "Answer my next question in a table" | The next answer. Saved with the preferences as "Next answer only: ..." and removed after that answer; a refused question does not use it up |

"Clear my last preference" removes the newest saved one and answers "Cleared: ..." with what is left; "Clear all my
preferences" answers that all are cleared. Questions about styles ("What styles can I use?", "Does my style apply to
all answers?") get the list and a short explanation, not the off-topic reply. Right in 19 of 19 such messages and
look-alikes with gpt-6-luna (one try each). With the free model, both clearing messages and "What styles can I
use?" were right (one try each).

Messages that only set or ask for preferences are not counted as questions: "your first answer" is the first
answer about the subject.

An earlier answer in a new form is written again from the book passages, with new references; the old message stays as it is. A style that does not suit the content, or that text cannot show (a pie chart), is left out without a comment.

**Tests** (gpt-6-luna):

| | Result |
|---|---|
| Ordinary questions and lasting preferences told apart (41 messages, 3 tries each) | 121 of 123 |
| Previous, current, next or an older answer recognised (19 messages, 4 tries each) | 75 of 76 |
| Follow-ups taken for new questions | 0 of 120 |
| "In detail", with "under 40 words" saved (3 tries) | 130 to 138 words |
| "Explain it in detail, at least 200 words", with "under 50 words" saved | 240 words; 58 before styles were read separately (1 try each) |
| Planned searches per study question | 3.31 (3.22 before preferences) |

**Free option.** It has the same preferences and styles. Its small model left out most of them with the paid
option's instructions (7 of 12 messages right), so it gets examples of the reply instead of the rules for
splitting a question. After that, 21 of 22 test messages were right in their last try. This is one try each, not
all with the final wording, because a free key allows few calls a day. In a chat of 8 messages a table of the last
answer, short answers from then on and one answer in Spanish worked. Weaker than the paid option: "Explain it in
detail" gave 88 words after 77 with "Keep answers short." saved, and of two wishes in one message ("in detail, and
the next one as bullet points") only the second was found.
"Always keep answers under 40 words" as a first message got the reply for an unclear question; with changed
instructions it is saved, and so is the wish in "What is chitin? Always answer in German." (one try each). For "Give that in a table" the
small model named the table for the next answer, or for both, and planned no search. It is now used for this answer
only, and the full question ("Give main types of lectins in a table") is searched and answered as usual: right in 2 of
2 new tries, with the whole answer in one of them.

Known limits: "I'm a teacher" next to a question is often not kept (1 of 3); as a message of its own such a role is. "Draw a diagram" can still give a small drawing made of characters.

Needs database update 010 (column `chat_sessions.preferences`).

## 3. Scores against major changes

### Main timeline (15 graded + 384 broad questions, judge gpt-6-luna)

| Version | Run file | Book key (0–10) | Holistic (0–10) | Independent grade (0–10) | Answers question (1–5) | Grounded (1–5) | Chapter cited | Median secs (broad) |
|---|---|---|---|---|---|---|---|---|
| 8861e48 setup: 6 passages, tutor voice, no planner (C1) | before.json | 5.95 | 7.20 | 6.87 | 4.105 | 4.861 | 83.3% | 5.5 |
| 1a068fc in development (setup F) | after.json | 7.33 | 8.00 | — | 4.545 | 4.874 | 88.3% | 9.8 |
| 1a068fc committed (C2) | clean-20261218-232355-beta.json | 6.91 | 7.87 | 7.73 | 4.548 | 4.901 | 89.3% | 9.9 |
| df51ce2 (C3) | run2fixes.json | 7.38 | 7.87 | 7.93 | 4.530 | 4.893 | 89.1% | 8.5 |
| b6b04e5 (C4), graded only | g2_rules_1/2.json | 7.36 (2-run mean) | 7.70 (2-run mean) | 8.20 | — | — | — | — |
| 5f240b7 + Phase 7 changes + figure text | maxinfo_after.json | 7.42 | 7.93 | — | 4.596 | 4.887 | 90.1% | 15.9* |

The independent grades are from the paper's Table 9, where an LLM from a different provider graded the same 15 questions.

\* Latency in `maxinfo_after.json` is pessimistic. The overlap code it ran used a character-by-character comparison costing about 1.5 s of CPU per answer, more under the run's 6 concurrent workers. It was then replaced by an exact snippet match that takes about 0.01 s and gives the same chunks (16 of 16 test questions trimmed alike, 15 of 16 identical near-duplicate decisions).

**Phase 7 run (2026-12-20), against C3 (`run2fixes.json`) and C2 (the 1a068fc clean run); both comparisons pass the regression gate:**

| Metric | C2 | C3 | Phase 7 |
|---|---|---|---|
| Book-key grade | 6.91 | 7.38 | **7.42** |
| Questions at 8+ (book key) | 5 | 6 | **7** |
| Factual errors (15 questions) | 5 | 0 | 1 |
| Broad: answers the question | 4.548 | 4.530 | **4.596** |
| Broad: expected chapter cited | 89.3% | 89.1% | **90.1%** |
| Broad: grounded | 4.901 | 4.893 | 4.887 |
| Broad: grounded below 4 | 4 | 1 | 5 |
| Broad: refusals | 1 | 1 | 3 |
| Median words (graded / broad) | 141 / 112 | 150 / 115 | 186 / 141 |
| Median seconds (graded / broad) | 14.4 / 9.9 | 13.3 / 8.5 | 21.5 / 15.9* |

Reading the Phase 7 run:
- **Quality.** Answers address the question better (4.596, the highest broad score so far) and cite the expected chapter more often (90.1%). Graded scores are at or slightly above C3, within noise.
- **Groundedness.** Overall groundedness is unchanged (4.887 vs 4.893). Four more answers scored 3 instead of 5; the judge's notes show mild over-reach, such as reasoning one step past the sources or naming a database for the wrong purpose. That is the risk of the "include everything" rule and worth watching.
- **Refusals.** The 2 new refusals ("What is PNGase F used for?" and the fucose sulfate polymer question) were caused by the freshly built test index, not the code. Chroma's search is approximate, and the new build happened to miss each question's best chunk. With the same code, the live collection answers both. Overall, both indexes find 99.3% of the true 24 nearest chunks across the 348 broad questions.
- **Length and time.** Answers are about 25–30% longer and slower, partly from the longer answers and partly from the slow overlap code since replaced (see the * note above).

### Other measured comparisons

| Question | Runs | Result |
|---|---|---|
| Reasoning effort, same code | full_medium.json vs full_high_broad.json | Broad scores equal within noise (answers 4.573 vs 4.563); high effort adopted on the graded set (+0.37 book key in 3 of 3 comparisons) |
| Costlier models (graded only) | model_*.json | gpt-6.1-terra and gpt-6.2-sol within 0.25 of gpt-6-luna at 10–20× the cost |
| No quoted excerpts in output | noexcerpt_*.json | Same grades, median 10.1 → 7.7 s |
| Later 12/19 experiments | run3fixes.json, run3fixes_v2.json | Planner topic chapters: book key 7.13 and 6.94 vs 7.38; not adopted |
| Key points answered of 132 | recall_*.json | Adopted configuration 88 and 80 in two runs; about 86% of missed points were in the retrieved passages |

**Phase 7b (2026-12-20): "include everything" replaced by "don't leave out important details, keep the usual length".**
Graded-only, two runs, scored the same way as C4 (`g3_nodrop_1.json`, `g3_nodrop_2.json`):

| | C4 (g2_rules_1/2) | Phase 7, include everything (maxinfo_after) | Phase 7b, don't exclude important details |
|---|---|---|---|
| Book-key grade | 7.37 / 7.35 (mean 7.36) | 7.42 | 7.13 / 7.14 (mean 7.14) |
| Holistic grade | 7.80 / 7.60 (mean 7.70) | 7.93 | 7.40 / 7.73 (mean 7.57) |
| Factual errors | 1 / 1 | 1 | 3 / 3 |
| Median words | 152 / 144 | 186 | 134 / 134 |
| Median seconds (judging run) | 12.8 / 15.7 | 21.5 | 10.2 / 10.5 |

Same-moment timing check, 15 graded questions asked one at a time: pushed 5f240b7 median 10.8 s, mean 11.0 s, 136 words; Phase 7b median 9.7 s, mean 10.2 s, 130 words.
The nine-monosaccharides question took 12.0 s vs 17.3 s.

Reading Phase 7b:
- **Speed:** recovered fully; Phase 7b is slightly faster than the pushed version.
- **Graded score:** about 0.2 below C4, within the 0.3 noise of the 15-question set.
- **What changed per question:** most differences are key points judged "partly" in one run and "covered" in another. Q4, Q10 and Q15 were lower in both runs.

**Phase 7c (2026-12-20): C4 prompt plus one line only.**
The prompt (`evaluation/prompts/system_nodrop_v2.txt`) differs from C4 by just this line:

> "Do not leave out important details the question needs, such as a named item, enzyme, step, or condition, when a source gives them, even if only briefly or in a different source from the main one. Use only what the sources state."

The "keep to the usual length" phrase and the new list wording are removed. The Phase 7 code and the figure collection are unchanged. Graded-only, two runs (`g4_nodrop_v2_1.json`, `g4_nodrop_v2_2.json`):

| | C4 | 7b | 7c |
|---|---|---|---|
| Book-key grade | 7.36 (7.37 / 7.35) | 7.14 (7.13 / 7.14) | 7.10 (6.99 / 7.20) |
| Questions at 8+ (book key) | 7 (6 / 8) | 7 (8 / 6) | 7.5 (7 / 8) |
| Holistic grade | 7.70 (7.80 / 7.60) | 7.57 (7.40 / 7.73) | 7.63 (7.53 / 7.73) |
| Factual errors | 1 / 1 | 3 / 3 | 1 / 1 |
| Median words | 148 (152 / 144) | 134 | 135 (130 / 140) |
| Median seconds | 14.3 (12.8 / 15.7) | 10.4 | 10.6 (11.5 / 9.6) |

**Switch-off tests (2026-12-20).**
All runs use C4's exact prompt (`evaluation/prompts/system_c4.txt`), so only the code differs. Graded-only, two runs each; changes were switched off with `evaluation/ablate.py` (`ABLATE=items|dedupe|trim`).

| Configuration | Book key (run 1 / run 2) | Mean | Holistic | Errors (2 runs) | Words | Secs | Q1 (nine monosaccharides) |
|---|---|---|---|---|---|---|---|
| C4 yesterday, old code (g2_rules) | 7.37 / 7.35 | 7.36 | 7.70 | 2 | 148 | 14.2 | 8.9 / 8.9 |
| **Old code today, control** (g6_control_old) | 6.73 / 7.55 | **7.14** | 7.53 | 1 | 140 | 9.7 | 6.7 / 10.0 |
| **New code** (g5_c4prompt_newcode) | 7.22 / 7.23 | **7.22** | 7.63 | 4 | 142 | 10.4 | 9.4 / 10.0 |
| new code without item searches (g6_no_items) | 7.47 / 6.86 | 7.16 | 7.80 | 4 | 140 | 11.6 | 9.4 / 9.4 |
| new code without near-duplicate removal (g6_no_dedupe) | 7.45 / 7.01 | 7.23 | 7.63 | 3 | 152 | 10.1 | 9.4 / 9.4 |
| new code without overlap trimming (g6_no_trim) | 7.13 / 7.17 | 7.15 | 7.77 | 4 | 150 | 10.4 | 9.4 / 9.4 |
| new code, live collection without figure text (g6_no_figure) | 6.94 / 6.93 | 6.94 | 7.70 | 2 | 140 | 10.3 | 9.4 / 8.9 |
| new code, 7c prompt (g4_nodrop_v2) | 6.99 / 7.20 | 7.10 | 7.63 | 2 | 135 | 10.6 | 9.4 / 10.0 |

Findings:
- **No code change costs score.** The old pushed code run today scores 7.14, against 7.22 for the new code with the same prompt.
- **Where the gap came from.** The gap to C4's 7.36 is day-to-day and run-to-run variation, not the code. Two runs of identical old code today differed by 0.81 (6.73 vs 7.55).
- **Switching changes off.** Removing any single change moves the mean by less than 0.1 (7.15–7.23), within noise. Leaving out the figure collection scored lowest (6.94), consistent with a small benefit from figure text, but also within noise.
- **The list question (Q1).** The old code scored 6.7 and 10.0 on it; every new-code configuration scored 8.9–10.0.
- **Errors** vary from 0 to 3 per run in every configuration; no change stands out.

**Phase 7d (2026-12-20): working prompt finalised.**
Compared with 7c, the list rule keeps the "look through every source" wording without "as a numbered list". The "keep to the usual length" phrase is removed. Graded-only, two runs (`g7_final_prompt_1.json`, `g7_final_prompt_2.json`):

| | Old code today (control) | New code, C4 prompt | **7d** |
|---|---|---|---|
| Book-key grade | 7.14 (6.73 / 7.55) | 7.22 (7.22 / 7.23) | **7.38 (7.18 / 7.59)** |
| Questions at 8+ | 6.5 | 8 | 7 |
| Holistic grade | 7.53 | 7.63 | **7.70** |
| Factual errors (2 runs) | 1 | 4 | **1** |
| Median words | 140 | 142 | 156 |
| Median seconds | 9.7 | 10.4 | **9.9** |

**Phase 7d broad run (2026-12-20, `broad_7d_final.json`, 384 questions)**

| | C1 (before) | C2 (1a068fc) | C3 (df51ce2) | Phase 7, include everything | **Phase 7d (final)** |
|---|---|---|---|---|---|
| Answers the question (1–5) | 4.105 | 4.548 | 4.530 | 4.596 | **4.609** |
| Grounded (1–5) | 4.861 | 4.901 | 4.893 | 4.887 | **4.903** |
| Grounded below 4 | 4 | 4 | 1 | 5 | 4 |
| Expected chapter cited | 83.3% | 89.3% | 89.1% | 90.1% | 89.8% |
| Expected chapter listed | 95.8% | 97.9% | 97.4% | 97.1% | 97.1% |
| Refusals | 2 | 1 | 1 | 3 | 3 |
| Banned voice phrases | 2 | 1 | 1 | 3 | 2 |
| Median words | 101 | 112 | 115 | 141 | **116** |
| Median / p90 seconds | 5.5 / 7.6 | 9.9 / 16.2 | 8.5 / 13.9 | 15.9 / 23.6 | **9.1 / 14.9** |

The three refusals:
- **156 (ricin entering cells):** OpenAI's safety filter rejected the request ("possible biological risk"). Before the fix this crashed the run, and in the app it returned a 500. It now gets the polite safety reply.
- **136 (fucose sulfate polymers):** the freshly built test index misses the matching study-question chunk; the live collection answers it.
- **223 (multivesicular bodies):** also refused in C2.

**Book-based re-grade of all runs (2026-12-22).**
The independent grader re-graded every run against the book only, one grader, same 15 questions. These grades are comparable with each other, not with the earlier independent grades (6.9 to 8.2), which followed the answer key more strictly. Version is inferred from file dates and answer content.

| Run | Version | Easy | Medium | Hard | Overall | 7 or higher |
|---|---|---|---|---|---|---|
| 1 | 8861e48 | 8.4 | 6.4 | 7.0 | 7.3 | 11 |
| 2 | 1a068fc | 9.2 | 7.8 | 8.2 | 8.4 | 13 |
| 3 | df51ce2 | 8.8 | 7.8 | 8.4 | 8.3 | 14 |
| 4 | b6b04e5 | 9.4 | 8.4 | 9.4 | 9.1 | 15 |
| 5 | 6a90116 | 9.2 | 7.8 | 8.2 | 8.4 | 14 |
| 5 on server | 6a90116 | 9.2 | 8.8 | 8.8 | 8.9 | 15 |

- Runs 5 and 5 on server appear to be the same code, yet differ by 0.5 overall and by 3 points on Q6. Their mean (8.7) is below the single run of b6b04e5 (9.1).
- The swings follow the planner's search wording. Over 5 planner samples, the passage with the key fact reached the context 3 times for Q6 (alpha/beta rule), 1 for Q9 (clathrin vesicles) and 0 for Q15 (methylation analysis; 1 of 3 in a separate check). Switching off near-duplicate removal and overlap trimming gave the same counts.
- Q14 is different: the OST preference was in the context 3 of 3 times, but both answers left it out.

**Phase 8: planner searches (2026-12-22, working clone only).**
Changes: (1) the planner is told to write short queries (3 to 8 words) about one thing each, with a separate query for each named method, rule, transport step or structure; (2) searches take turns adding passages, and a passage that is already shown is replaced by that search's next best one (not for "list N items" searches). The prompt for the answer is unchanged from 7d.

Retrieval test: 35 key facts over the 15 questions, 5 planner samples each. Share of facts reaching the context: 78% before, 90% with short queries, 92% with both. Raising the extra-passage cap from 6 to 9, or searching 40 candidates, added little or nothing.

Graded set, old (6a90116) and new code run side by side, two runs each:

| | Old | New |
|---|---|---|
| Book-key grade | 7.07 (6.84 / 7.30) | **7.58 (7.48 / 7.68)** |
| Holistic grade | 7.63 (7.60 / 7.67) | **8.00 (7.93 / 8.07)** |
| Factual errors (2 runs) | 2 | 3 |
| Mean seconds | 11.0 | 11.2 |

Files: `g8_control_old_1/2.json`, `g8_planner_1/2.json`. The wording of change 1 was tuned on these 15 questions, so the broad set is the real check.

Broad set (`broad_8_planner.json`, 384 questions, same settings and judge as `broad_7d_final.json`):

| | 7d | Phase 8 | Paired difference (95% CI) |
|---|---|---|---|
| Answers the question (1-5) | 4.609 | 4.628 | +0.018 (-0.031 to +0.068) |
| Grounded (1-5) | 4.903 | 4.880 | -0.021 (-0.063 to +0.021) |
| Grounded below 4 | 4 | 2 | |
| Expected chapter cited | 89.8% | 90.4% | +0.5 points (-1.6 to +2.6) |
| Expected chapter listed | 97.1% | 97.4% | |
| Refusals | 3 | 2 | |
| Median words | 116 | 119 | |
| Median / p90 seconds | 9.1 / 14.9 | 9.1 / 14.3 | |

No measurable change on the broad set: the gain seen on the 15 detailed study questions does not show here, and nothing got worse beyond noise. Refusals left: 156 (OpenAI safety filter) and 223. Question 136 is answered again, but this run used the live index and 7d a separate test index that missed its passage, so that is not credited to the change.

Prompt variants tried on identical contexts, 2 samples per question, share of key points used out of those in the context: current 82.8%, "state the direct cause" rule 80.3%, "list key facts first" 84.1%, both 88.0%. Listing facts first took about 4 s longer (7.6 to 11.7 s median). None adopted.

**Introduction answer (2026-12-22, working clone).**
"Who are you?", "What can you do?" and similar messages get a fixed introduction from `session/about.py` instead of the "could not find sufficient information" refusal. No search or model call. Only whole-message matches count, and none of the evaluation questions match, so evaluation scores are unaffected.

**Accounts and database (2026-12-22, working clone).**
Chats written without sign-in belong to the browser instead of a stand-in user; new `browser_users` table; `chat_sessions` gains `browser_id` and `access_mode`; `messages` gains `token_count` and loses `question_type`; chats sort by last question; browser details are stored; blocked browsers cannot register. Schema updates are numbered and run by `scripts/update_server.sh`. No effect on answers or evaluation scores.

**Token counts (2026-12-22, working clone).**
`messages.token_count` covers the saved text and citations. New columns hold what the provider reports, for OpenAI and Groq: `input_tokens` on the question, `output_tokens` and `total_tokens` on the answer. No effect on answers or evaluation scores.

**New chat stays current (2026-12-22, working clone).**
After a page load the app opens and marks the top chat in the list, also when it is a new, empty one. Before, empty chats were skipped and the last edited chat opened instead.

## 4. Reading the scores

- **Run-to-run noise.** The same code can differ by up to 0.8 on the 15-question book-key grade (old code on 2026-12-20: 6.73 vs 7.55), and by 0.3–0.4 more typically:
  - 7.33 (after.json) vs 6.91 (clean run) for nearly the same 1a068fc code;
  - 7.35 vs 7.01 for two runs of the df51ce2 prompt.
  Treat smaller differences as inconclusive. The 384 broad questions, the independent grade and repeated runs are steadier.
- **The current run mixes changes.** `maxinfo_after.json` includes b6b04e5, 34cf934 and all Phase 7 changes together, so its difference from earlier runs belongs to the group, not to one change.
- **Rerunning old versions.** To credit one change, score the commits on either side of it with the method below.

## 5. How to score any version later

Every full run uses the same inputs, so scores from different dates are directly comparable:

- 15 graded study questions (`evaluation/study_questions.json`): book-key and holistic grades (0–10)
- 384 broad questions (`eval_questions.csv`): groundedness and answer quality (1–5), expected chapter cited
- judge `gpt-6-luna`; about 20 minutes and roughly $1–2 per full run

```bash
git clone -b beta https://github.com/glygener/glycochatbot.git old-version
cd old-version && git checkout <commit>
# copy .env and the book PDF in unchanged, start the stack, then run the current script and questions:
docker compose -f docker-compose.base.yml run --rm --no-deps \
  -v "/path/to/current/evaluation:/app/evaluation" \
  -v "/path/to/current/eval_questions.csv:/app/eval_questions.csv:ro" \
  backend python /app/evaluation/regression_check.py --out /app/evaluation/results/<name>.json
```

- Use the current `evaluation/` folder and `eval_questions.csv` on the old code, so every version is judged by the same script and questions.
- Compare two runs with `regression_check.py --compare OLD.json NEW.json`.
- Commits that change ingestion (5b9da03, f0296fc, figure text) also need the book re-ingested at that commit.

**Run 6 on the server, book-based grading (2026-12-22, answers file 6_n2).**
Average 8.8 of 10 (easy 9.0, medium 8.6, hard 8.8); 15 of 15 answers at 7 or higher. Run 5: 8.4, run 4: 9.1. Weakest: Q9 and Q14 (7 each).
Q14 lost points for leaving out that OST prefers the full-size glycan. Cause: the question pasted from the PDF says "Nglycan" instead of "N-glycan". Checked with 6 answers per version: with the hyphen the Chapter 45 passage reached the model 6 of 6 times and the answer stated the point 6 of 6 times; without it, 0 of 6 and 0 of 6. Chat history made no difference. Fixed below ("Lost hyphens restored").
Other answers below 9 (Q9 and Q4: see "Follow-up searches widened"), traced by repeating the searches:
- Q9 (7): the Chapter 33 passage on clathrin vesicles, release and receptor recycling (p. 674) did not reach the model in the graded run. In 16 repeats it arrived 12 times, depending on how the planner worded its searches. Chapter routing is not the cause.
- Q4 (8): the site-accessibility passage (Ch. 1, p. 70) reached the model in 0 of 16 repeats, and a passage on donor supply in 6 of 16; neither was in the graded run.
- Q6 (8): the rule and the axial carboxyl were found and used. No passage was found that works the rule through for Neu5Ac.

**Lost hyphens restored (2026-12-22, working clone).**
Questions copied from a PDF can lose hyphens ("Nglycan", "Nglycolylneuraminic"). `rag/hyphens.py` learns the hyphenated terms from the search index (2,004 terms, 0.3 s at startup, no model call) and puts the hyphen back for the search, the planner and the model; the saved question is unchanged. It covers every book in the index and rereads it when the number of passages changes. Only hyphens are added, never letters. A space is closed too ("N glycan", "N- glycan", "P selectin") when the index almost always writes the term with a hyphen; "T cell" and "a series of" are left alone. Q14 as pasted: the point was stated in 10 of 10 answers (0 of 12 before). Of 1,129 evaluation texts, 14 changed, all real gaps such as "N- glycan".

**Follow-up searches widened, for Q4 and Q9 (2026-12-22, working clone).**
Cause: each follow-up search kept only 10 candidates before reranking. For Q4 the right passages were 11th and 21st by vector search but first after reranking. Changes: `sub_query_candidates` 10 to 30, `sub_queries` 3 to 4, `max_extra_chunks` 6 to 8; the planner is asked to cover the last step of a process and each kind of factor behind an outcome.
Points stated in 16 answers per version (server, then new): Q4 donor supply 5, 16; Q4 site access 0, 12; Q9 release 12, 14; Q9 receptor recycling 11, 15.
Q6 may be weaker: the naming rule was stated in 41 of 50 answers on the server version and 33 of 50 on the new one, with the rule passage missing more often. Fixed below ("Rules searched on their own").

**Any number of books and papers (2026-12-22, working clone).**
Every PDF in `corpus/` is ingested (`CORPUS_PATH` names another folder or a single PDF; `CORPUS_FILE` is no longer read). `corpus/books.json` sets names, types and links. Books with bookmarks are cited by their own chapters, papers as a whole. An answer that uses several sources numbers them, "(Book 1, Ch. 9; Paper 1)", with the same numbers under Sources; an answer from one book keeps "(Ch. 9)". Prompts, messages and citations no longer assume one book. The textbook's 3,036 passages are identical to the live index. Tested with the textbook, a made-up 70-page book, a made-up paper, a scanned PDF and a broken file; not yet with real papers.

**Rare names looked up exactly (2026-12-22, working clone).**
The embedding model does not know new names, so "What is quimbolase?" (made-up paper) was refused. A word that is in the index but unknown to the embedding model, and in none of the passages found, is now looked up exactly (`rag/words.py`). It changed the passages of 2 of 75 textbook questions.

**Keyword links: tried, not adopted (2026-12-22).**
Share of 112 key facts reaching the model: old search 0.704; with two linked passages 0.730; with two more ordinary passages 0.704. On the widened search: 0.714 with links, 0.727 with two more ordinary passages. Links learned from words used together were sensible for Q9 (lysosomal, endosomes) and noise for Q4 (proteome, transcription). Exact-word search (BM25) mixed into every search lowered the share to 0.673.

**Check of all four changes together (`library_final.json`, gpt-6-luna judge).**

| | Server version | New |
|---|---|---|
| 15 study questions, book key | 7.51, 7.43 | 7.29, 7.41 (before the rare-name lookup), 7.56 (final) |
| 15 study questions, overall | 7.87, 7.93 | 7.80, 7.80, 7.80 |
| 109 broad questions, groundedness | 4.89 | 4.92 |
| 109 broad questions, answer quality | 4.41 | 4.60 |
| Expected chapter cited | 88% | 90% |
| Mean seconds | 10.1 | 11.2 |

The 15-question grades are unchanged within noise. The broad column "server version" is `broad_8_planner.json` on the same questions, run earlier the same day.

**Rules searched on their own, for Q6 (2026-12-22, working clone).**
Cause: the answer states the naming rule almost every time its passage (Ch. 2) reaches the model, and never otherwise. A search for the rule alone finds it at rank 1 or 2; a search mixed with the question's sugars ("Neu5Ac alpha-glycoside...") does not find it in the top 60. The planner now makes one query for a formal rule, definition or naming convention without the question's examples.
Passage reached / rule stated, 24 answers each: server version 22 / 21; before this fix 19 / 19; with it 24 / 23. Q4 and Q9 passages still reach the model in 24 of 24; the other 12 questions are unchanged. A broader wording ("in general terms") was rejected: Q9's release passage fell from 8 to 5 of 8.
15 study questions (`q6_fix.json`): book key 7.53, overall 7.80, the same as before within noise.

**Why eight run 6 answers scored 9, not 10 (2026-12-22).**
Each lacked one or more minor details. Checked with 6 new answers per question; "reached" means the passage was given to the model.

| Q | Detail missing in run 6 | Reached | Stated |
|---|---|---|---|
| 2 | O-GalNAc has no specific sequence; rich regions | 6 | 6 |
| 2 | Tyr / hydroxylysine | 6 | 3 |
| 2 | Asn-X-Cys | 6 | 0 |
| 3 | Displacement mechanisms | 6 | 5 |
| 5 | Carbohydrate-recognition domain | 6 | 6 |
| 7 | GDP-mannose as cytoplasmic donor | 6 | 2 |
| 10 | O-GlcNAc cycles rapidly | 6 | 1 |
| 12 | Charged side chains in GT-B enzymes | 6 | 4 |
| 13 | Named integrins; glycan on threonine | 6 | 5 |
| 13 | Weibel-Palade bodies | 0 | 0 |
| 15 | Easier purification | 6 | 6 |

Except for Weibel-Palade bodies, search is not the cause: the model has the passage and leaves the detail out, differently from run to run.
Q15 varies most: methylation analysis is stated in 9 of 24 answers on both the server and the new version, though its passage nearly always arrives.

**Longer answers and one more passage for the question itself (2026-12-22, working clone).**
Run 6 grading "updated_1" averages 9.13. Its two answers below 9: Q6 (7, the rule for α is not completed) and Q10 (8, no cycling speed). Q3, Q5 and Q12 lost a point they had in an earlier run.
Causes: for Q10 the passage saying O-GlcNAc cycles rapidly never reached the model (0 of 4 searches). For the others it did, but answers were about 145 words although the prompt asks for 220 to 350, so details drop out at random.
Changes: (1) the length line now sets 220 words as the minimum for multi-part questions, and the final check goes through the sources one by one; (2) `question_chunks` 1: the question itself is searched again among 30 candidates and its best new passage is added after the others.

Answers stating the detail, 12 each, on the same saved passages (new adds the one passage):

| Q | Detail | Before | New |
|---|---|---|---|
| 3 | Displacement mechanisms | 2 | 5 |
| 5 | Carbohydrate-recognition domain | 8 | 10 |
| 6 | Complete rule for α | 11 | 12 |
| 10 | Cycles rapidly | 0 | 12 |
| 12 | Charged side chains in GT-B enzymes | 8 | 10 |
| all 15 | Share of 28 checked details | 0.72 | 0.79 |

Graded with gpt-6-luna (`length_1`, `length_2`, `length_broad`); before = `g9_library_1`, `g9_library_2`, `library_final`, `q6_fix`:

| | Before | New |
|---|---|---|
| 15 study questions, book key | 7.29 to 7.56 | 7.83, 7.92 |
| 15 study questions, overall | 7.80 (all four) | 8.07, 8.20 |
| 109 broad questions, groundedness | 4.92 | 4.89 |
| 109 broad questions, answer quality | 4.60 | 4.61 |
| Broad questions, median words | 131 | 154 |

Time per answer, old and new side by side on 8 study questions: median 11.5 s before, 13.4 s new.

Still missing: Asn-X-Cys (Q2), the link to phosphorylation (Q10), sialic acid stability (Q15).
Tried, not adopted: 40 candidates in the main search (Q10 fixed, but quotes reaching the model fell from 0.73 to 0.68); planner told to keep the question's own words (Q10 fixed, but Q9 lost release and recycling, 12 to 5 and 12 to 4 of 12); three extra passages (Q3 fell to 2 of 8); "keep each fact whole" wording, high verbosity, and leaving out the chat history (no clear gain).

**One ranking for all passages: tried, not adopted (2026-12-22).**
Follow-up passages are reranked against their own sub-question and placed after the 12 main ones. Raw scores of different queries are not on one scale: on Q3 the mechanism passages score 8.8 to 10.6 for their sub-question and -0.3 to -3.0 for the whole question. Same passages in different orders, 15 questions, 12 answers each per run, share of 28 checked details stated:

| Order | Share, each run | Q3 mechanisms stated |
|---|---|---|
| Current | 0.774, 0.777, 0.765 | 16 of 36 |
| Raw scores | 0.714 | 5 of 12 |
| All scored against the question | 0.783, 0.747 | 16 of 24 |
| Two main, then one follow-up | 0.780, 0.774 | 17 of 24 |
| Ranks for the question and each part, added | 0.744 | 8 of 12 |
| Each query's scores put on 0 to 1, best one kept | 0.774 | 9 of 12 |

The 0 to 1 scale moves the right passages up (Q3 6th to 2nd, Q6 rule 13th to 2nd, Q15 methylation analysis 15th to 4th), but the answers do not improve overall. "Two main, then one" gains on Q3 and Q5 (24 of 24, from 26 of 36) and loses on Q7 GDP-mannose (10 of 24, from 24 of 36) and Q13 integrins (18 of 24, from 33 of 36).

**Follow-up passages marked for the model (2026-12-23, working clone).**
The order and scoring stay as they are. The passages found by the follow-up searches now stand under a heading, "FOLLOW-UP SOURCES (found by searching for each part of the question: ...)", and the prompt says they are not less important. The length for multi-part questions is now 260 to 420 words (was 220 to 350).
Same passages, 12 answers per question and run:

| Version | Share of 28 details, each run | Q3 mechanisms | Q2 Tyr/Hyl |
|---|---|---|---|
| Before | 0.774, 0.777, 0.765, 0.786 | 22 of 48 | 42 of 48 |
| More words only | 0.756 | 6 of 12 | 12 of 12 |
| Marker and rule only | 0.789 | 12 of 12 | 9 of 12 |
| A mark on each passage, rule, more words | 0.777 | 9 of 12 | 5 of 12 |
| Heading, rule, more words | 0.810, 0.798 | 24 of 24 | 14 of 24 |
| The same, with the definition rule | 0.812 | 10 of 12 | 12 of 12 |

Two side effects, both fixed in the prompt:
- Q2: tyrosine and hydroxylysine stand in one glossary definition among the main passages, and answers used examples from the follow-up ones instead. New rule: give the whole definition, every item it lists.
- Q1: fewer answers named iduronic acid after the list (33 of 48 before, about half after). The line asking for related forms after a list is now firmer: 48 of 48.

| gpt-6-luna grades | Before (`length_1`, `length_2`) | Final (`final_1`, `final_2`) |
|---|---|---|
| 15 study questions, book key | 7.83, 7.92 | 8.18, 8.22 |
| 15 study questions, overall | 8.07, 8.20 | 8.27, 8.33 |
| Median words | 180, 187 | 244, 249 |

109 broad questions with the marker, before the two side-effect fixes (`follow_broad`): groundedness 4.91 (4.89 before), answer quality 4.64 (4.61), mean words 193 (164). First 43 broad questions with the definition rule (`defn_broad`): 4.86 and 4.65. The line about related forms was not run on the broad set.
The final runs list 3 errors; all repeat the book's own wording (early endosome, "weak immune response (termed xenosialitis)", mobile protons on hydroxyls, carboxyls and amides), where the grading key is shorter.
Time per answer next to the server version, 8 study questions: median 14.1 s, server 11.2 s.

**Fewer main passages and medium reasoning: tested (2026-12-23). Neither adopted so far.**
"8 main" drops main passages 9 to 12 before the follow-up searches (20 to 16 passages, 18% less text). Same questions for all four versions; details are 12 answers per question, grades are two runs of the 15 study questions (`t_*`); high with 12 also has `final_1` and `final_2`.

| Version | Share of 29 details | Book key | Overall | Answer step, median |
|---|---|---|---|---|
| High, 12 main (current) | 0.816 | 8.18, 8.22, 8.17, 8.22 | 8.27, 8.33, 8.33, 8.20 | 11.3 s |
| Medium, 12 main | 0.799 | 8.23, 7.87 | 7.93, 8.07 | 7.2 s |
| High, 8 main | 0.810 | 7.91, 7.89 | 7.93, 7.93 | 11.2 s |
| Medium, 8 main | 0.733 | 7.86, 7.97 | 7.87, 7.87 | 7.2 s |

Whole answer, high and medium in turn on the 15 questions: mean 18.0 s and 12.6 s; medium was faster on 15 of 15. Medium loses mostly on Q6 (overall 6, 7) and Q12 (7, 7).
Fewer main passages save no time (they are already reranked, and the model does not think less) and cost points, mostly on Q9.

**Run 8 (commit 0e10ae3): 9.46, best of eight runs (2026-12-23).** Run 7: 9.13, run 4: 9.06. Eight answers at 10, none below 8.

Q2, Q5 and Q11 checked on the server version with run 8's chat history, 24 answers each:

| Q | Detail | In the passages | Stated |
|---|---|---|---|
| 2 | Chapter 10 cited | 4 of 19 passages | 7 of 24 |
| 5 | CRD named | 8 to 9 of 21 | 18 of 24 |
| 11 | Reduced fertility | first passage | 19 of 24 |
| 11 | Selection by a pathogen | first passage | 15 of 24 |

Q5 and Q11 lost their point by chance: the detail is given to the model each time and left out in about a quarter of answers. Q2: runs 4 and 7 did not cite Chapter 10 either. Its passages say GalNAc is on Ser/Thr, which Chapter 1 and the Glossary also say, but not that there is no specific sequence, which Chapter 6 does.

**Fixed: related chapters.** A chapter was "related" when it scored within 4 points of the best passage, but the best score came from the follow-up searches, whose short queries score about 10 against 4 for the question. Q2 therefore hid Chapter 10, its best match (4.0), and Q5 listed Chapter 18. Follow-up scores are no longer used for this. On run 8's answers Q2 now gives Chapters 10 and 3, and the unrelated ones for Q4, Q5, Q11 and Q13 are gone. Answers do not change.

Tried, not adopted: a firmer rule to cite the subject's own chapter (Chapter 10 in 9 of 24), a rule to use the first sources first, a rule to name the defining part, and continuing the top 3 passages into the next one (with the citation rule on all 15 questions: share of 30 details 0.792 to 0.817, Q8 hydrophobic patches 6 to 12 of 12, but Q5 7 to 8, Q11 unchanged and Chapter 10 cited in 3 of 24).

Tried, not adopted (2026-12-23): a rule not to miss keyword details (domains, motifs, genes, enzymes, residues, terms) and functional details (what something does, causes, effects). Run 8 had cited the right chapters (Chapter 28 for Q5, Chapter 15 for Q11), so the details were left out, not the sources. As a check on every cited source, over 48 answers against 72 with the current prompt: CRD 81% against 68%, selection by a pathogen 85% against 75%, fertility 85% against 82%. On all 15 questions: 289 of 360 details against 285. Two graded runs (`key_1`, `key_2`): book key 7.95 and 8.12, overall 8.07 and 8.13, against 8.17 to 8.22 and 8.20 to 8.33 for the current prompt.

**Run 8_1 (commit 0e10ae3 again): 9.46, 142 of 150, level with run 8 (2026-12-23).** Q5 and Q10 gained a point, Q3 and Q9 lost one, with no change to the app.

| Q | Missing | Cause |
|---|---|---|
| 2 | Asn-X-Cys | In the passages, stated in 5 of 36 answers |
| 3 | Transferases also invert or retain | Chance: normally stated |
| 6 | Rule not worked through for each sugar | No passage found says which carbon the rule compares for glucose or Neu5Ac |
| 9 | How hydrolases are recognized for tagging | Search varies: the Chapter 33 passages were in neither repeat, but run 8 had the detail |
| 11 | Date of the loss | Chance: stated in 66 of 72 |
| 13 | Weibel-Palade bodies | Never retrieved: 42nd and 62nd of 78 passages in Chapter 34 for this question |
| 15 | Easier purification | Chance: stated in 12 of 12 |

Tested on fixed passages: a rule to apply a rule step by step to each example (no change on Q6), and a rule to also state the exceptions and rarer forms a source gives for a rule, sequence or pattern. The second took Asn-X-Cys from 1 to 13 of 16 answers, and from 2 to 8 of 12 on the 15-question set (all details 285 to 298 of 360). Graded runs (`exc_1` to `exc_4` against `exc_base`, `exc_base2`, `exc_base3`): book key 8.01 against 8.16, overall 8.22 against 8.04, both within run-to-run variation. One of the four runs was marked down for calling the sequon necessary while also giving Asn-X-Cys. Not added yet.

**Two prompt rules added (2026-12-23):** state the exceptions and rarer forms the sources give for a rule, sequence or pattern; include keyword details (domains, motifs, genes, enzymes, residues, terms) and functional details (what something does, causes, effects) when the sources give them for what the question asks.

| Measure | Before | Both rules |
|---|---|---|
| Key details, 15 questions x 12 (fixed passages) | 285 of 360 | 306 of 360 |
| Q2 Asn-X-Cys | 2 of 12 | 10 of 12 |
| Q5 CRD | 7 of 12 | 11 of 12 |
| Q10 competition with phosphorylation | 1 of 12 | 7 of 12 |
| Graded, 5 runs each: book key | 8.17 (7.86 to 8.33) | 7.91 (7.65 to 8.27) |
| Graded, 5 runs each: overall | 8.15 | 8.08 |
| 109 questions (`rules_broad`, against `follow_broad`): answers / groundedness / words | 4.64 / 4.91 / 186 | 4.66 / 4.90 / 202 |

Q5 is less certain: a second check with the same rules gave 9 of 16. The book key drop is mostly Q4 and Q6 and may be partly real. Three of the five graded runs (`rules_3` to `rules_5`) also had "do not call it required or absolute"; it did not stop that wording and was not kept. Tried instead: both ideas folded into the "Do not leave out" rule (`merged_1` to `merged_4`): 297 of 360, book key 8.12, overall 8.07, but Q2 stayed at 2 of 12.

**Run 9 (commit 71564a9): 9.53, 143 of 150, best of nine runs (2026-12-23).** First run with 10 on all five easy questions. The two new rules: Q2 gives Asn-X-Cys (first run to do so) and Q5 names the CRD, both now 10. Q4 stayed at 10 and Q6 at 8. Against run 8: Q2 +1, Q5 +1, Q7 -1.

The seven points lost, checked with run 9's chat history:

| Q | Missing | Reaches the model | Stated |
|---|---|---|---|
| 6 (2 points) | Rule worked through for each sugar | Partly: not the passage naming C-5 for hexoses (Chapter 2) | 2 of 16 say the carboxyl and aglycone share C-2 |
| 7 | GDP-Man | Yes | 54 of 64 |
| 10 | Competition with phosphorylation | Yes | 1 of 16 |
| 11 | Date of the loss | Yes | 56 of 64 |
| 13 | Weibel-Palade bodies | No | not tested |
| 15 | Sialic acid stability | Yes | 0 of 16 |

Tried, not adopted: "give the exact names of substrates and donors, and dates, not only a general term" (GDP-Man 52 of 64, date 60 of 64, selection by a pathogen 51 of 64 against 61), and "show how it follows from the facts, one step at a time" for why questions (no change on Q6). No change to the app.

**Run 9_1 (commit d80dcbd, streaming on): 9.46, 142 of 150 (2026-12-24).** Level with run 8 and one point below run 9, within judgement. Prompts and settings are unchanged since run 9. Q11 +1 (date), Q5 -1 (CRD), Q9 -1 (how the tagging enzyme recognizes hydrolases). The gaps in Q6, Q7, Q10, Q13 and Q15 are the same as in run 9. Average 17.6 s per answer, first words after 9.4 s.

**Planner asks how a process begins, for Q13 and Q6: tried, not adopted (2026-12-24).**
Cause of the gaps: no follow-up search asks what starts the cascade (Q13, Weibel-Palade bodies) or for the D/L definition the alpha/beta rule builds on (Q6, C-5). Tried in the planner prompt: "For a process, cascade, or response, one query is for its beginning: what triggers it, and where the molecule that acts first is stored or made before that."

8 answers per question and version, gpt-6-luna writes and grades (book key grade / factual errors):

| Q | Current | New sentence | Only for a cascade or a response to a signal |
|---|---|---|---|
| 8 | 8.94 / 1 | 8.81 / 2 | 9.25 / 1 |
| 9 | 9.11 / 1 | 8.28 / 4 | 8.59 / 4 |
| 13 | 7.88 / 0 | 8.25 / 1 | 7.88 / 1 |
| 13, Weibel-Palade bodies stated | 0 of 8 | 8 of 8 | 3 of 8 |

- Key facts reaching the model, 15 questions x 4: 0.751 to 0.768. More facts found did not mean better answers.
- 15 study questions (`start_1`, `start_2`): book key 7.89 and 8.02, overall 8.07 and 7.87 (five earlier runs: 7.91 and 8.08 on average).
- 109 broad questions (`start_broad`, against `rules_broad`): answers 4.64 (4.66), groundedness 4.84 (4.90), below 4 for groundedness 2 (0), words 227 (202).
- Q6: with the C-5 passage always given, 3 of 8 answers name C-5 for glucose and none works the rule through for Neu5Ac. Search is not the main limit. A line asking for the definition a rule relies on found the passage in 3 of 8.

No change to the app.

**Shorter answers to save time: tried, not adopted (2026-12-24).**
The seven study questions that gained most when answers got longer (1, 6, 8, 10, 12, 14, 15), same passages for every version, current code with the kept sentences of dropped passages (not triggered by these seven). gpt-6-luna writes and grades. About 70% of the output is hidden reasoning, so fewer words save little.

| Version | Answers | Key points covered | Overall | Errors listed | Words | Output tokens (reasoning) |
|---|---|---|---|---|---|---|
| Current, 260 to 420 words | 56 | 0.849 | 8.04 | 8 | 237 | 1,697 (1,200) |
| 200 to 320 words | 56 | 0.849 | 7.80 | 13 | 206 | 1,606 (1,161) |
| Current length, no source-by-source check | 28 | 0.863 | 8.00 | 4 | 231 | 1,679 (1,193) |
| 200 to 320, dense wording, no check | 28 | 0.845 | 7.93 | 8 | 205 | 1,474 (1,036) |
| 180 to 300, dense wording | 28 | 0.819 | 7.96 | 4 | 169 | 1,344 (964) |

100 output tokens take about 0.7 s. Measured times are not a fair comparison: the version without the check wrote as many tokens as the current one but was 2.4 s faster, so the service's speed varied more than the versions did.

**Example questions graded, three gaps closed (2026-12-25).**
The three example questions of the start page were graded against the book: 9.00 (N-glycan 10, O-GalNAc 8, siglecs 9). Suggested: Golgi location and order, B3GNT6 and GCNT3 (O-GalNAc); CD22, masking by ligands on the same cell, and more caution about cardiolipin and hyaluronan (siglecs). All are in the book.

Causes found:
- Golgi: the passage often did not reach the model (3 of 8 answers).
- Cardiolipin: a passage starts in the middle of the sentence, after "Early evidence indicates that". 1,655 of the 3,036 passages start in lowercase. The prompt also banned any mention of evidence.

8 answers per question and version, gpt-6-luna writes and checks (`example_queries.json`, `example_queries_2.json`):

| Fact stated | Before | Wording rules only | Adopted |
|---|---|---|---|
| O-GalNAc: made in the Golgi | 4 of 8 | 2 of 8 | 8 of 8 |
| O-GalNAc: early steps cis, late steps trans | 2 of 8 | 1 of 8 | 8 of 8 |
| O-GalNAc: B3GNT6 makes core 3 / GCNT3 makes core 4 | 8 / 8 | 7 / 7 | 8 / 8 |
| O-GalNAc: C1GALT1 needs COSMC | 8 of 8 | 8 of 8 | 5 of 8 |
| Siglecs: cardiolipin and hyaluronan with caution | 0 of 8 | 1 of 8 | 7 of 8 |
| Siglecs: masking by ligands on the same cell | 5 of 8 | 7 of 8 | 5 of 8 |
| Siglecs: CD22 prefers alpha2-6 | 1 of 8 | 1 of 8 | 0 of 8 |

Two questions the changes were not written for (galectins, glycosphingolipids): no clear change.

15 study questions, 3 runs each (`example_study.json`), old against adopted: book key 8.04 to 8.16, overall 8.07 to 8.07, errors listed 5 to 2, words 226 in both. The differences are within normal variation. The 109 broad questions were not run.

Whole sentences: 1,628 of the 1,655 passages repaired, about 100 characters added to each; 6 ms per question. Done when the question is asked, so no new ingestion is needed.

Not adopted: a writing rule for questions on how something is made (no gain), and a search for the best-known members of a family (two wordings, CD22 found in 0 of 8 with both; the planner named Siglec-1 instead).

**Example questions, second grading: 11 questions (2026-12-25).**
Average 8.54, 94 of 110 points; weakest Q5, "most complex glycosphingolipid" (5.00). Causes of the new gaps:
- Q5: the prompt told the model not to say that no single one is named, with this question as its example.
- Q10, structure of sialyl Lewis x: only in a table of Chapter 10, found in 0 of 8 searches.
- Q8, Q9, Q11, the same question in three wordings: the passages on rolling and integrins are found in some searches and not in others.
- Q6, people without Sda have no disease: the passage is always found, and the version in beta stated it in 5 of 5 new answers, so the lost point was run-to-run variation.

Answers stating the fact (`example_queries_3_part0.json`, `_part1.json`; the tested version also had the function rules below):

| Fact stated | Beta | With the new rules |
|---|---|---|
| Q5: no single most complex one is named | 0 of 5 | 5 of 5 |
| Q10: structure of sialyl Lewis x | 0 of 4 | 4 of 4 |
| Lewis y structure (not in the grading) | 0 of 4 | 4 of 4 |
| Most abundant glycan is still cellulose | 3 of 4 | 4 of 4 |
| Sda: CT antigen in mice | 2 of 4 | 0 of 4 |

15 study questions, 3 runs (`example_study_v3.json`): book key 8.04 (beta) to 8.18, overall 8.07 to 8.11, errors 5 to 5, words 226 to 235. Within normal variation. The adopted searches were checked for the passages they find; full answers of the exact adopted set and the 109 broad questions were not run.

Not adopted, for questions about a function:
- Three searches (mechanism, disease, what happens when missing): the integrin step was stated in 2 of 8 sialyl Lewis x answers, against 6 of 9 before.
- One extra search for cancer: finds the loss of Sda in colon cancer (8 of 8, before 1 of 8), but the integrin passage in 3 of 24 searches, against 9 of 24.

Still open: CD22 (Q3), polyglycosylceramides (Q5, found in 0 of 8), Sda in colon cancer (Q6).

**Final check of the five changes together (2026-12-25).**
Exact code and prompts of this version, gpt-6-luna writes and grades.

| | Before | This version |
|---|---|---|
| 109 broad questions (`start_broad`, 2026-12-24, against `check_broad`): answers | 4.64 | 4.67 |
| groundedness | 4.84 | 4.88 |
| groundedness below 4 | 2 | 0 |
| expected chapter listed | 0.991 | 1.0 |
| median words / seconds | 227 / 18.0 | 203 / 16.9 |
| 15 study questions (beta 3 runs, this version 2 runs): book key | 8.04 | 8.05 |
| overall | 8.07 | 8.13 |
| errors listed per run | 1.7 | 0 |

Correction (2026-12-26): `start_broad` also had the trial planner sentence on how a process begins, so it is not the version before. Against the version before (`rules_broad`): answers 4.66 to 4.67, groundedness 4.90 to 4.88, below 4 for groundedness 0 to 0, words 202 to 203, 16.7 to 16.9 s.

All limits of `regression_check.py` passed; the differences are within normal variation. Broad answers: 12 better, 10 worse, the rest equal; Q82 and Q95 fell from 5 to 3.

11 example questions, 5 answers each (`check_examples_0.json`): Golgi and order 5 of 5, structure of sialyl Lewis x 5 of 5, no single most complex one named 5 of 5, cardiolipin and hyaluronan with caution 5 of 5, CT antigen for the Sda epitope 3 of 5. Rolling was stated in 10 and integrins in 10 of the 15 answers on the function of sialyl Lewis x. GCNT3 for core 4 in 3 of 5, masking for siglecs in 1 of 5. Never: CD22, polyglycosylceramides, Sda in colon cancer.

**Run 10 and the second example set (commit b35a747, 2026-12-25).**
Run 10: 9.26, 139 of 150 (run 9: 143). Example questions: 9.18, 101 of 110 (first set: 94).

- Q6 (5, run 9: 8) was asked without its last sentence, "Explain this structural discrepancy using the formal rules of anomeric stereochemistry." Same version, 8 answers each (`q6_short_0.json`): the rule is stated in 2 of 8 with the shortened question and 8 of 8 with the full one. Without Q6, runs 9 and 10 have 135 and 134 points.
- The other lost points vary from run to run. Study answers before (5) and after (8) the changes of this day: Asn-X-Cys 1 of 5 and 3 of 8, inversion and retention for both classes 5 of 5 and 8 of 8, GDP-Man 5 of 5 and 8 of 8, phosphorylation 2 of 5 and 4 of 8, Weibel-Palade 2 of 5 and 0 of 8, sialic acid stability 0 and 0.

Tried, not adopted: reading on, the first two follow-up passages continue into the next passage of their section (`readon_*.json`; 5 answers per example question, 3 study runs against 2):

| | Current | Reading on |
|---|---|---|
| Pigs: Neu5Gc stated | 1 of 5 | 4 of 5 |
| Q13: Weibel-Palade stated | 0 of 2 | 2 of 3 |
| O-GalNAc: GCNT3 makes core 4 | 3 of 5 | 5 of 5 |
| Siglecs: cardiolipin with caution | 5 of 5 | 2 of 5 |
| Sialyl Lewis x: integrin step (3 wordings) | 10 of 15 | 9 of 15 |
| Study questions: book key / overall | 8.05 / 8.13 | 8.10 / 8.02 |
| Errors listed per run | 0 | 1.3 |

Gains on some facts, losses on others, no change in the grades. No change to the app.

**Run 10 and the second example set, asked and graded again with the full Q6 (2026-12-26).**
Run 10: 9.46, 142 of 150, level with run 8 (142) and run 9 (143); no answer below 8. Example questions: 9.18, 101 of 110.

- Sda epitope: one graded set gave the longer, related structure as Sda (Q6, Q7). In 22 saved answers to Q7 one does so ("fuller structure can be"), in 25 to Q6 none, with no difference between versions.
- Q8, glucosidase II: the answer joined two correct statements of the book (GII removes both alpha1-3 glucoses; GI and GII together remove two to give the monoglucosylated glycan). Not linked to a version.
- Details lost in run 10, study answers before (5) and after (11) the changes of 2026-12-25: exon deletion 4 of 5 and 9 of 11, GT-B side chains 3 of 5 and 7 of 11, phosphorylation 1 of 5 and 5 of 11. Run-to-run variation.
- Function of sialyl Lewis x in three wordings (7, 9, 10): the main search finds the passage on rolling with none of 6 wordings, only a follow-up search can.

Tried, not adopted: a search that lists the steps of the process a molecule takes part in. Integrin passage 14 of 24 searches, against 17 of 24 now.

**A second call that checks the draft against its sources: tried, not adopted (2026-12-26).**
gpt-6-luna gets the question, the sources and the draft, and returns corrections and missing facts, which are put into the draft. The same drafts are graded before and after (`check_step.json`): 15 study questions twice, 11 example questions twice.

| | Draft | Check, low effort | Check, medium effort | Thorough check, medium effort |
|---|---|---|---|---|
| Study questions: book key | 7.90 | 7.86 | 7.97 | 7.94 |
| Overall | 8.07 | 8.07 | 8.07 | 8.07 |
| Errors listed (30 answers) | 3 | 4 | 4 | 9 |
| Words | 199 | 203 | 205 | 234 |
| Example questions: facts stated, of 106 | 77 | 78 | 81 | not run |
| Extra seconds (median) | - | 3.9 | 5.1 | 19.9 |

The first two were told to change little and left 32 of 52 answers as they were. The thorough one goes through the sources one by one: 64 additions, mostly correct but beside the point; book key 9 better, 10 worse. It did not add the known gaps (alpha/beta rule worked through for each sugar, sialic acid stability), although the sources had them. Of the known gaps only Asn-X-Cys was added, in 1 of 2 drafts without it. Weibel-Palade bodies were not in the sources.

**Full chat names in the tooltips (2026-12-26).** The list of chats has the whole first question (up to 1,000 characters, before 60). In React the tooltip is to the right of the list, so it does not cover other chats or the delete buttons; without room there it is below. Streamlit shows the whole question above the chat; the place of its tooltips cannot be set. No effect on answers.

**Page token (2026-12-26).** One random value for the server, made by `scripts/setup_env.sh`: the chatbot's pages send it with the requests before sign-in, in all modes, and the API refuses these requests without it (403). Keeps out programs that call the API directly; anyone can still read it in the page (`docs/auth-sessions.md`). Checked in Docker in all four modes with React and in two with Streamlit. No effect on answers.

**Request limit (2026-12-26).** 10 questions a minute per username or browser (`RATE_LIMIT_VISITOR`) and 60 per network address (`RATE_LIMIT_ADDRESS`; as many sign-ins), in all modes. Over it the API answers 429 before anything is searched or asked, and both interfaces say how long to wait; the question and this message stay in the chat like a failed answer. No effect on answers.

**Limit per address for visitors on private networks (2026-12-26).** The first version took every private address for a proxy, so visitors on a campus network had no limit per address. Now only Docker's gateway and `TRUSTED_PROXIES` count as proxies. A proxy on another computer has to be in `TRUSTED_PROXIES`, also when its address is private. No effect on answers.

**Questions in other languages (2026-12-29).** A question in another language found nothing, because the book and the search models are in English. Now it is recognised without a model call (`rag/language.py`), the planner gives it in English in the call it makes anyway, the search uses that, and the answer, refusals and confirmations are in the language of the question. "What languages do you support?" is answered with a list, in the language it is asked in. Checked with 30 languages: 30 of 30 questions on the book and 30 of 30 on the languages. English questions: prompts identical for 379 questions, none of 746 taken for another language, so time, cost and grades stay (`docs/response-quality.md`).

**Search models loaded at the start, one planner call for follow-ups in other languages (2026-12-29).** The search models, the word lists and the index are loaded in the background when the backend starts, not with the first question, which had to wait about 10 s on the server. A question that comes while they load waits for them; if loading fails, the first question tries again. A message in another language later in a chat is read together with the chat at once: one planner call instead of up to two, about 2 s less. 22 of 22 such messages were answered as intended. Prompts for English questions are identical for both options, so the grades stay.

**Other languages with the free option (2026-12-29).** Of 12 messages the small model handled 7 as intended. The other 5 got an English refusal or confirmation, lost a preference or the topic of a follow-up, and one got an answer that the model wrote without the book. Now its instructions are in the system message, refusals and confirmations are fixed texts in 30 languages (`rag/replies.py`), and a missing topic is taken from the planned queries. The 5 messages are now planned as intended (one try each), and the two that need the book are answered from it. Only for the free option: the prompts of the OpenAI option are identical in all languages, and those of the free option for English questions, so the grades stay.

**OpenAI's fast mode: tried, not adopted (2026-12-29).** `service_tier: "priority"` for the planner and the answer, 5 questions twice each way: 9.1 s against 10.5 s on average (median 8.6 against 9.1 s), first words after 7.3 against 8.3 s, at twice the price per token. No change to the app.

**Input errors name the field (2026-12-30).** A username of two characters was answered with "String should have at least 3 characters"; now "Username needs to have at least 3 characters." The same holds for every field that is too short, too long, missing or not text. Changed in the backend, whose message React and Streamlit both show.

**Language in doubt, and languages that are not listed (2026-12-30).** A message counted as English unless it was plainly not, so "N-glicanos?" was treated as a misspelled English question. Now the planner decides in doubt; if the main question is in English, the message stays English. 509 of 511 English questions go on exactly as before. Without an answer to a question in a language that is not listed, the reply says that the language may not be supported and lists the 31 that are. Both options.

**Streaming with the free option: checked (2026-12-31).** Groq sends a reply in JSON mode in one piece (3,000 characters after 1.2 s); without JSON mode in 673 pieces, from 0.3 to 0.9 s. So the text of a free answer appears at once. Left as it is: little time to gain, and JSON mode makes the reply safer to read. Docs: how streaming works, step by step.

**API under `/chatbot_api/`, one purpose per address (2026-12-31).** The endpoints began with `/api/v1/`, and `/sessions` listed the chats with GET and made one with POST. Now `/chatbot_api/sessions/list`, `/sessions/create` and `/sessions/{id}/delete`; endpoints that only read take GET and POST with the same reply. `/status` can only be reached on the server itself, like `/health`: neither interface uses it, and it shows internal details. The old addresses are gone; a page that was open during the update has to be refreshed once. With more users, the backend could answer the old addresses for one more version. No effect on answers.

**Own names for the settings and in Docker (2026-12-31).** React reads the backend's address from the same setting as Streamlit, `GLYGEN_CHATBOT_API_URL` (were `API_URL` and `GLYGEN_API_URL`); `GLYGEN_API_POOL_SIZE` is now `GLYGEN_CHATBOT_API_POOL_SIZE`. The Docker project is called `glygen-chatbot` and its volumes `glygen_chatbot_...` instead of `glygen`, so that they cannot clash with other GlyGen software. `update_server.sh` copies the data to the new volumes once and then deletes the old ones. No effect on answers.

**Base version for later updates (2026-12-31).** The server has the new Docker names, so the code that copied the data to them is gone, and so is the handling of the database user name of earlier versions. The ten schema updates are one, which keeps number 10: existing databases skip it, new ones get the same tables from it, the next update is 11. Entries 1 to 9 of `schema_migrations` are deleted. The Docker network has a fixed name, `glygen_chatbot_default`, like the volumes. No effect on answers.

**The id is the last part of an address (2026-12-31).** `/chatbot_api/sessions/messages/{id}` and `/chatbot_api/sessions/delete/{id}` (were `/sessions/{id}/messages` and `/sessions/{id}/delete`). The old addresses are gone; a page that was open during the update has to be refreshed once. No effect on answers.

**"Sign out" instead of "Log out" (2027-01-01).** The button in both interfaces, its tooltip and the register page now match "Sign in", which all other texts use. No effect on answers.
