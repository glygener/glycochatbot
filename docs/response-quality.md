# Response quality, citations and backend health

This note explains the fixes for issues #38, #40, #43, #45 and #46, how they were measured, and what to do after upgrading.

## Root causes

### Wrong or missing chapter citations (#40, #45, #46)

| Symptom | Root cause |
|---------|-----------|
| "What are N-glycans?" cited Chapters 1, 3 and 6, never Chapter 9 | **The index only contained chapters 1–6.** `docker-compose.ingest.yml` set `PDF_PATH=/app/data/converted/glycobiology.txt`, and that extract (299 KB) ends at Chapter 6. The 41 MB PDF was never ingested (`.dockerignore` also kept it out of the image). |
| "What are O-glycans?" missed Chapter 10 | Same: Chapter 10 was not in the index. |
| "What are fungi?" linked the book's home page with no chapter name | Chapter 23 was not in the index, so the best match was a table-of-contents chunk with no chapter metadata. Those chunks fall back to the book URL. |
| Chapters 2–60 linked to `https://www.ncbi.nlm.nih.gov/books/n/glyco4/` | `config/chapter_urls.json` had a real link only for Chapter 1. |
| Ranking ignored relevance | `BGEReranker` was a stub that kept vector-search order (the model had been disabled after memory problems on Windows). |
| Follow-up detection polluted normal questions | `enrich_query_with_history` checked `"it" in question`, which matches "with", "site", "units"… The previous question was appended to most new questions, pulling retrieval toward the old topic. |

Even with the full PDF, the existing chapter splitter would have found **0 of 60 chapters**: it only recognised the converted-text layout (`Essentials of Glycobiology, Fourth Edition` / `9` / `N-Glycans`). PDF chapter openers look like `9` / `N` (drop cap) / `N-Glycans`.

### Backend container becomes unhealthy (#38)

The Docker health check called `GET /health` every 10 s. That handler:

- re-read `.env` and `config/llms.json`,
- ran `init_db()` (schema DDL),
- opened a new Postgres connection **with no timeout**,
- built a new Chroma HTTP client,

and any exception on that path returned **HTTP 500**, which is exactly what the issue's `docker inspect` output shows. Separately, LLM calls had no timeout. A stalled Groq/OpenAI request could hold a worker thread indefinitely; enough of them exhaust the thread pool that the synchronous `/health` handler also runs on.

The exact exception was not logged anywhere: the app had no logging configuration or exception handler. After this change, unhandled errors are logged with a traceback (`docker logs glycochatbot-backend`).

## What changed

**Ingestion**

- `chapters.py` detects chapters on PDF pages in order (1 → 60), drops TOC and index pages, and labels glossary and study-guide pages. On the real PDF it finds **60/60** chapters (the `.txt` extract: 6/60, now with a loud warning).
- Each chunk starts with `[Chapter N: Title]`, so the chapter is part of its embedding. The repeated running header line is stripped.
- `docker-compose.ingest.yml` mounts and ingests the PDFs in `corpus/` (`CORPUS_PATH` overrides the folder). The ingestion Dockerfile no longer `COPY`s `data/converted` (#29: the build failed when that folder was missing).

**Retrieval and ranking**

- `config/chapter_urls.json`: real NCBI links for all 60 chapters plus the glossary, and `aliases` for query routing.
- Chapter routing: when a question names a chapter topic, the top chunks from that chapter are fetched with a metadata filter and boosted in ranking.
- Real reranking with `cross-encoder/ms-marco-MiniLM-L-6-v2` (~90 MB, lazy-loaded; falls back to vector order if it cannot load).
- At most 3 chunks per chapter in the final context, so one long chapter cannot hide others.
- Retrieval gate threshold calibrated on cross-encoder scores (`min_rerank_score: -5.0`). Below it no answer is written. Since December 28, 2026, the planner is asked why, so that the reply fits (see "Questions without an answer").

**Generation and citations**

- The model cites by `source_id` only. Chapter names and links are attached by the backend from the catalog, so the model cannot invent or garble a URL, and old indexes get correct links without re-ingesting.
- Cited chapters are shown under **Sources**, other retrieved chapters under **Related chapters**. Refusals and session replies show no footer.
- New prompt: direct answer first, then 1–3 supporting paragraphs, 120–250 words, textbook terminology, partial answers allowed with a note about what the passages do not cover.
- JSON mode is requested from the provider. Malformed output is retried once, then shown as prose or a polite message instead of an HTTP 500.
- 60 s timeout and 2 retries on LLM calls.

**Health**

- `/health` is `async`, does no I/O itself, and cannot raise. It reports the most recent dependency check, which runs in the background at most every 30 s with 3 s timeouts.
- `/health/ready` runs the checks immediately and returns 503 if Postgres or Chroma is down.
- Postgres connections have a timeout (`DATABASE_CONNECT_TIMEOUT`, default 10 s).
- `restart: unless-stopped` on all app services; health-check probe has its own timeout.
- Global exception handler logs tracebacks.

**UI**: the backend URL is no longer shown under the chat title (#43).

## Measured effect (offline retrieval evaluation)

19 textbook questions, each with an expected chapter (including the three from the issues). Same MiniLM embeddings as production, real repo code, numpy vector search in place of Chroma.

| Setup | Expected chapter in top 5 | Expected chapter ranked #1 |
|-------|:---:|:---:|
| Before: `.txt` corpus (ch. 1–6), no reranking | 1/19 | – |
| Full PDF only | 19/19 | 15/19 |
| **After: PDF + chunk headings + routing + cross-encoder** | **19/19** | **18/19** |

Cross-encoder top scores: in-scope questions ≥ +2.4 (median +6.7); off-topic questions ≤ −9.2.

This measures retrieval, not the generated text. Answer wording still depends on the LLM and should be spot-checked in the running app.

## After upgrading

1. Put the PDF in the `corpus` folder (or set `CORPUS_PATH`).
2. Re-ingest: `docker compose -f docker-compose.ingest.yml up --build`. Check the log says `chapter coverage: 60/60`.
3. Rebuild the app: `docker compose -f docker-compose.streamlit.app.yml up --build`. The first start downloads the reranker (~90 MB) into the `hf_cache` volume.
4. Ask "what are n-glycans", "what are o-glycans" and "what are fungi"; they should cite Chapters 9, 10 and 23 with `NBK579964`, `NBK579921` and `NBK579942`.

## Further recommendations (not implemented)

- **Better embeddings**: `BAAI/bge-small-en-v1.5` or a biomedical model (e.g. `pritamdeka/S-PubMedBert-MS-MARCO`) instead of MiniLM; requires re-ingestion.
- **Stronger reranker** where memory allows: `BAAI/bge-reranker-base` (set `reranker.model`; re-check `min_rerank_score`).
- **Section-aware chunking**: split on the textbook's ALL-CAPS section headings and keep figure captions with their figure references.
- **Conversation memory for the LLM**: pass the last 2–3 turns to generation (today only retrieval sees the previous question).
- **Regression set**: turn the 19-question evaluation into a CI check against a small fixture index, so ingestion or prompt changes can't silently break citations again.
- **Streaming responses** in Streamlit to cut perceived latency.

## Section-aware chunking (evaluated)

`config/llms.json` → `ingest.chunking = "section"` (default now) splits each chapter on the
headings printed in its own opening outline, instead of chunking page by page
(`apps/ingestion/src/ingestion/sections.py`). It also:

- joins a chapter's pages, so sentences and paragraphs that cross a page break stay whole;
- restores the drop-cap letter of the first paragraph ("-Glycans are..." → "N-Glycans are...");
- drops ACKNOWLEDGMENTS and FURTHER READING reference lists (`drop_back_matter`), which removed
  all 977 DOI lines from the index;
- prefixes every chunk with its section: `[Chapter 9: N-Glycans > SYNTHESIS OF N-GLYCANS IN EUKARYOTES > Synthesis of the Dolichol-Linked Precursor]`.

Outline parsing works for all 60 chapters (817 sections). `ingest.chunking = "page"` restores the old behaviour.

**Benchmark** (same embeddings, reranker and routing; study-guide pages left out of the index so
their questions cannot match themselves). Right chapter ranked first / in the top 6 / MRR:

| Variant | Study guide (305) | Hard exact-term (24) | Easy (19) |
|---|---|---|---|
| Page chunks (old) | 179 / 267 / 0.692 | 17 / 24 / 0.817 | 18 / 19 / 0.958 |
| **Sections, captions inline, refs dropped (default)** | **199 / 271 / 0.732** | **19 / 23 / 0.865** | **18 / 19 / 0.965** |
| Sections, references kept | 199 / 266 / 0.729 | 18 / 23 / 0.833 | 18 / 19 / 0.965 |
| Sections, caption moved after the citing sentence | 192 / 270 / 0.720 | 20 / 24 / 0.899 | 18 / 19 / 0.974 |
| Sections, caption as its own chunk | 193 / 268 / 0.721 | 20 / 24 / 0.906 | 18 / 19 / 0.965 |

Over all 348 questions, the default is right first on 41 questions the old chunking missed, and
wrong on 19 it got right (McNemar exact p = 0.006; MRR +0.04, 95% bootstrap CI +0.011 to +0.068).

Moving figure captions next to the sentence that cites them (`captions = "with_reference"` or
`"separate"`) did not help overall: 6 wins / 12 losses against inline captions (p = 0.24). It
slightly helped exact-term questions, too few to tell. Inline stays the default.

Changing `ingest.chunking` requires re-running ingestion.

## Hybrid search (evaluated)

Since December 28, 2026, the user's question is searched in two ways: by meaning (vectors) and by its
words (BM25, `apps/backend/src/rag/keywords.py`). Keyword search weighs a word by how rare it is: "pig" is in
27 passages and "glycan" in about 2,000, so for "are there glycans in pig" it finds the passages on pigs, while the
search by meaning returned general ones and cell lines called "Pig mutant".

- It uses only the words of the question, after lost hyphens and misspelled words have been
  corrected ("porcin" is searched as "porcine"). A follow-up is searched with its full wording. The planner's own searches go by meaning only.
- It adds up to 10 candidates (`keyword_candidates` in `config/llms.json`; 0 turns it off). The reranker chooses among
  all candidates, so the number of passages for the model stays the same. Study questions are left out of the keyword index.
- The index is built in memory at the start of the backend (about 0.2 s), and again when a book is added. No model call and no new ingestion.
- Limit: a typo that is itself a word of the book is not corrected. "pigg" (the gene PIGG) stays "pigg".

348 single questions with a known chapter, search only (right chapter first / in the top 6 / in the top 12):

| Keyword candidates | Result | MRR | Mean reranker score of the 12 | Seconds |
|---|---|---|---|---|
| 0 (before) | 306 / 335 / 342 | 0.912 | 0.89 | 0.59 |
| **10 (default)** | 302 / 337 / 342 | 0.907 | 1.43 | 0.69 |
| 20 | 301 / 339 / 342 | 0.907 | 1.59 | 0.87 |

These questions name their chapter's topic, so there was little to gain. The gain is in short questions
on a detail: for three wordings of the pig question, no right passage was in the top 12 before and three or more are now.
15 off-topic questions scored about the same (highest change: -11.0 to -9.2, limit -5.0).

The planner also gives at least two searches for every complete question. It had given a single one to 53% of tries with 11 short questions, now to none.

## Conversation memory (evaluated)

For a textbook question that follows earlier turns, the backend now:

1. gives the model, with a follow-up, the last `history_turns` (default 3) question/answer pairs, with the
   source footer stripped and each answer cut to about 700 characters (`CONVERSATION SO FAR` in
   `prompts/*/human.txt`). The system prompt says to use them only to resolve what the question
   refers to; facts must still come from the textbook passages. A question that is complete on its
   own is answered without them, as in a new chat (see "Earlier answers" below);
2. when the question looks like a follow-up ("it", "they", "the one you mentioned", "summarize your
   last answer", ...), asks the LLM to rewrite it as a standalone question first, and uses that for
   chapter routing and retrieval (`rewrite_follow_ups`, default on). This adds one short LLM call,
   0.6–0.9 s with gpt-4o. If the rewrite fails, the original question is used.

Since December 28, 2026, the planner does step 2 for messages after the first, in the call that also
splits the question into parts. Short follow-ups ("Why not?", "Which sugar is
added first?") often have no word such as "it", and were searched without their topic.

- **First call, without the chat** (`plan_alone`). It runs during the search, like the planner call of
  a first question, and also says whether the message stands alone. If it names its own subject, it is
  a complete question and is used exactly as typed, also when an earlier answer mentions that
  subject. For an off-topic question it plans no searches, and the question is refused after this call.
- **Second call, with the chat** (`plan_message`), only for follow-ups. The message is searched as a
  full question, and the answering model gets both wordings. The results of the first search are
  dropped, because they were found without the topic.
- A short message that plainly points back ("Why not?", "Which enzymes make it?") goes straight to
  the second call (`rag/follow_ups.py`, a word list). A wrong guess there only costs tokens, because
  the second call recognises complete questions too.
- The second call reads the last `history_turns` questions with their answers, and before those up to 30
  older questions, so a follow-up can go back to "my first question". The latest 10 of these come
  with the first 700 characters of their answer.
- It names the past questions whose answers are needed (`refers_to`). The answering model gets up to
  3 of these answers in full, as conversation: facts still have to come from the book passages. Past
  answers are not ranked together with the passages, because "my first answer" has no topic to rank
  by, and an answer must not become a source for the next one.
- Older messages that name no topic themselves ("Why not?") are left out. The planner notes this in
  `messages.names_topic`. The other questions keep their number in the chat.
- If the second call fails, the message is searched together with the previous question.
- The free option uses the planner only to read the question; the planned searches are not run
  ([choose-llm.md](choose-llm.md)).
- With `sub_queries` 0 there is no planner: every message after the first is
  rewritten by a call of its own, which reads only the last `history_turns` turns.

**What a follow-up is answered from**, for "Which sugar is added first?" after a question on N-glycans:

1. The first call finds that it is a follow-up. The passages found for the message as typed are dropped: without the topic they can be about another pathway.
2. The second call returns the full question ("Which sugar is added first in N-glycan synthesis?"), up to 4 short searches and the numbers of the past questions whose answers are needed.
3. The book is searched with the full question (best 12 of 20 candidates), with the short searches (up to 8 more passages), and with the full question once more (1 more, `question_chunks`). The repeat looks at 30 candidates and adds the best passage that no other search has chosen, for example one that vector search put in place 21 to 30.
4. The answering model gets these passages as the only source of facts and citations. The last 3 questions and shortened answers, up to 3 past answers in full and both wordings of the message only show what the user means. They are not ranked with the passages, so a mistake in one answer does not become a source for the next.

**The three versions compared.**

| | 359918d: rewrite if a reference word occurs | Intermediate: one planner call, always with the chat | Final: two calls, chat only for follow-ups |
|---|---|---|---|
| Planner gets | The message (after the rewrite, if any) | The message and the chat | The message; a follow-up again with the chat |
| Extra call | One short rewrite call for messages with "it", "that", "one" … | None | A second planner call for follow-ups that do not plainly point back |
| Answering model gets | Last 3 questions and answers | The same, plus past answers that the planner names | The same, plus past answers that the planner names |
| New question | 2.9 s; 505 / 152; $0.13 | 3.5 s; 3,682 / 201; $0.47 | 2.8 s; 633 / 157; $0.14 |
| Follow-up that points back | 5.0 s; 904 / 289; $0.23 | 4.6 s; 3,678 / 318; $0.53 | 4.5 s; 3,678 / 286; $0.51 |
| Other follow-up | 3.0 s; 439 / 188; $0.14, but searched without its topic | 4.3 s; 3,679 / 286; $0.51 | 5.6 s; 4,309 / 349; $0.61 |
| Off-topic, refused | 0.3 s; no call | 2.7 s; 3,680 / 188; $0.46 | 1.2 s; 681 / 32; $0.08 (2.2 s and $0.12 before searches were left out; measured later, 8 questions) |

Each cell: median time until writing starts; mean planner and rewrite tokens per message, input / output; cost per 1,000 messages at list prices ($0.10 and $0.50 per million), without the answer itself. 30 messages in one chat of 15 questions (10 new, 8, 8 and 4 off-topic), one run on a laptop.

In all three versions the answering model got the last 3 questions and shortened answers also with a new question: about 2,850 characters, roughly 700 tokens or $0.07 per 1,000 questions. This has since changed:

**Earlier answers are given only with a follow-up.** The model repeated mistakes of its earlier answers, although the prompt says to take facts only from the passages. A question that the planner finds complete is now answered without the chat. If the planner fails, or with `sub_queries` 0, the chat is still given.

| Same place in the graded chats, gpt-6-luna | With the last 3 answers | Without them |
|---|---|---|
| "What is the Sda epitope", after an answer with the wrong structure: wrong again | 10 of 10 | 1 of 10 |
| "What is the function of Sda": wrong structure | 2 of 10 | 0 of 10 |
| 15 study questions, book key / original key, mean of 2 runs | 8.01 / 8.23 | 8.12 / 8.23 |
| Earlier messages sent to the model, typical | 2,577 characters | 0 |

In 120 tries with 30 follow-ups the planner took none for a new question, and in 24 tries with 6 new questions none for a follow-up. A follow-up still gets the chat, so it can still repeat a mistake of the answer it refers to.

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

**Questions in other languages.** The book and both search models are in English, so a question in another
language found nothing and was refused. Since December 29, 2026:

1. The script and frequent words show whether a message is English (`rag/language.py`, no model call). This is
   needed before the search: an English question is searched at once, another one waits for its translation. In
   doubt the planner decides, before the search: a message without common English words that has a word unknown to the book
   and the search model ("N-glicanos?", "Lektine"), or an even mix of two languages. If the main question is in
   English, the message is English ("What are N-glycans? Responde en español", "Hola, what are lectins?").
2. The planner reads such a message before the search, not during it, and in a chat together with the
   conversation, so one call is enough for follow-ups too. In this call it returns the question in
   English, the language of the answer, and the reply for the case that there is no answer.
3. The English question is searched. The answering model gets the user's own question with the English one, and is
   told the language to answer in. "Responde en inglés" or a saved preference for a language goes first.

Only the question is translated, by the planner, for the search; there is no separate translation service. The answer is
not a translation: the model reads the English passages and writes in the user's language. A first question,
step by step:

| Step | In English | In another language, e.g. "¿Qué son los N-glicanos?" |
|---|---|---|
| Planner | Runs during the search and adds searches | Runs before the search; also returns "What are N-glycans?" and "Spanish" |
| Search and ranking | With the words of the question | With "What are N-glycans?" |
| Passages | English | English |
| The answering model gets | Question, passages | Question as typed, its English version, passages, "Answer in Spanish." |
| Answer | Written in English | Written in Spanish; chapter names in English |
| Nothing found in the book | The app's reply in English | The same reply in Spanish, prepared by the planner |

This also holds for follow-ups, styles and preferences. An English follow-up after an answer in another language is
answered in English, unless a preference is saved. The chat keeps the question as typed; the English one is in
`messages.searched_question` and is not shown as a correction. Chapter names stay in English. Spelling is not
checked in other languages.

"What languages do you support?" gets a fixed list in English without a model call. Asked in another language, it is
answered in that language by the planner call alone, as is "Who are you?".

| Checked with gpt-6-luna, December 29 | Result |
|---|---|
| A question on the book in 30 languages, one each | 30 of 30 answered in the language of the question |
| "Which languages do you support?" in the same 30 languages | 30 of 30, in 2.3 to 4.4 s |
| Follow-ups, table, preferences, off-topic, no topic, "answer in English" (12 messages) | 12 of 12 as intended |
| Preferences in 8 languages, 9 messages, 3 tries each | 27 of 27 saved |
| Follow-ups in another language than the question before (8 pairs of languages, 2 tries each) | 16 of 16 in the language of the follow-up |
| English questions taken for another language (632 test and 114 chat questions) | 0 |
| Planner prompts for 379 English questions, before and after | Identical: same time, cost and answers |

The answers were checked for language and topic, not graded. Time and cost of three questions, asked twice in each way:

| Question, answer | Mean time | Tokens in, out | Per 1,000 messages |
|---|---|---|---|
| English, English | 9.8 s | 8,525, 994 | $1.35 |
| English, Spanish (saved preference) | 9.7 s | 8,747, 859 | $1.30 |
| English, Spanish (asked for in the question) | 8.6 s | 8,613, 903 | $1.31 |
| English, Hindi (saved preference) | 9.9 s | 8,737, 964 | $1.36 |
| Spanish, Spanish | 10.5 s | 9,057, 1,036 | $1.42 |
| Hindi, Hindi | 10.9 s | 8,994, 919 | $1.36 |

A question in another language needs the planner before the search, about 1 s more. Other differences are within
the variation from call to call.

The free option uses the same steps, with instructions of its own. Its small model took instructions next to the
question for a part of it, left refusals and confirmations in English, and once wrote an answer of its own in place of
a refusal. So its instructions are in the system message, and these replies are fixed texts in 30 languages
(`rag/replies.py`, not checked by native speakers). A follow-up whose topic the model leaves out gets it from the
planned queries. Of 12 messages, 7 were handled as intended before; the other 5 are now planned as intended (one try
each, because a free key allows few calls a day), and the two of them that need the book are answered from it. Answers of the small model in other languages can have more errors
in the facts: one in Arabic gave chitin an α1-4 linkage instead of β1-4.

A question in a language that is not in the list is answered if possible. If there is no answer, the reply is the usual
message in that language, or in English if there is none, and below it a note in English: the language may not be
supported, with the list of the 31 languages.

Checked on December 30: of 511 English questions (394 test, 117 chat) the planner has to decide on 2, both "I am ..."
with a name; the others go on as before. In 8 doubtful messages gpt-6-luna named the right language every time, and took
typing errors ("kitin?") for English; Hindi in Latin letters and Swahili were answered in the same language. The free
model took "N-glicanos?", "Lektine" and an even mix of Spanish and English for English, and found the topic in each.

**Questions without an answer.** Four cases get four replies, and none of them says that a book does
not have something:

| Case | Example | Who decides | Reply |
|---|---|---|---|
| Off-topic | "What is the capital of France?", then "And of Spain?" | Planner (plans no searches), and no passage fits | Only glycobiology questions |
| First message without a topic | "Why not?", "What are the symptoms?" | First planner call | Needs more context: name the glycan, enzyme, pathway, organism, or disease |
| Follow-up that nothing in the chat explains | "Explain the figure I uploaded", "What did we discuss in my other chat?" | Second planner call | A short question written by the planner for what is missing; the user can answer it in a few words ("I mean Gaucher disease") |
| On topic, but no source answers it | "What is the melting point of sialic acid?" | Gate, or the answering model (`in_scope` false) | Could not find enough information, please add more context. |

**How off-topic questions are recognised.** The first question of a chat is searched first. Only if no
passage fits is the planner asked why (about 1.3 s in all, $0.08 per 1,000 such questions). Later in a
chat the first planner call runs during the search.

That call says whether the question is complete and plans its searches. For an off-topic question it
plans none, so "complete, but no searches" marks it as off-topic. Leaving the searches out also makes
the call shorter: 32 instead of 123 output tokens, 1.2 instead of 2.2 s, $0.08 instead of $0.12 per
1,000. Of 386 real questions 385 still get their searches; the other one is about "the end of this
chapter".

The search alone would do for first questions, but not for follow-ups, which look the same to it:

| 671 messages, best score below the gate (-5.0) | |
|---|---|
| Off-topic | 40 of 40 |
| New questions | 1 of 430 |
| Follow-ups, searched without their chat ("Is there a treatment?") | 44 of 176, of which 23 have no word that points back |

For first questions the planner is asked all the same: it costs almost nothing, and an unclear question
("What are the symptoms?") gets a request for context instead of the reply for off-topic ones.

Most off-topic questions therefore reach the planner: once if they are complete, or if they plainly
point back, and twice for other follow-ups. No LLM call is made for a few words that are recognised locally
(weather, football, stock price, recipe, "write code"; `session/memory.py`).

The planner is told how many questions the chat has and which numbers it does not get: those before the
30 older ones it sees, and short follow-ups such as "Why not?". If a message points to one of them ("my
first question" after 35 questions), it asks what that question was about. It never asks for a file or
picture, because only text can be sent, but for a description in words.

"What I mentioned in my first chat" means the first question of this chat, and a message such as "Tell
me more about my last question" is answered instead of getting the list of questions. The answering
model no longer writes other facts about the topic if no source answers the question. Questions
answered in part, and those for the most, largest or best, are still answered. The free option gives
the same replies, with a softer rule for the last case.

**Misspelled words.** Lost hyphens are restored locally (`rag/hyphens.py`). A word that neither the
books nor the embedding model know ("kitin", "selctins") may be misspelled. The planner then works
before the search and is asked to correct these words only, or to leave them if they may be real names
("quimbolase"). A reply that changes any other word is ignored. This also holds for the first question
of a chat. Questions without such words get the same prompts as before and no extra wait. The free
option corrects them in the same way (not with `sub_queries` set to 0).

**What is saved, and which wording is used.** `messages.content` always keeps the question as typed.
If it was searched in another wording (hyphens restored, spelling corrected, or
a follow-up completed), that wording is saved next to it in `messages.searched_question`.

The page shows corrections only: if spelling or hyphens were corrected, "Understood as: ..." appears in a
box of its own below the question, in italics with the corrected words in bold and with a copy button,
before the answer starts. It is
also printed. This wording is saved in `messages.corrected_question`. The topic filled in for a follow-up
("Which organisms make chitin?" for "Which organisms make it?") is not shown, as the user knows it.

| Typed after "What is chitin?" | Shown | Searched |
|---|---|---|
| Which organisms make it? | Nothing | Which organisms make chitin? |
| Which orgnisms make it? | Which organisms make it? | Which organisms make chitin? |
| What is heparan sulfte? | What is heparan sulfate? | What is heparan sulfate? |

A typo that is itself a known word is not corrected. "How do lessons bind glycans?" is still answered
about lectins, because the other words lead the search to the right passages. "What is a lesson?" is
declined as off-topic.

| | Wording used |
|---|---|
| Search and planner | The searched one |
| Answering model, corrected question | The corrected one |
| Answering model, follow-up | Both, because "explain that more simply" also says how to answer |
| Earlier questions, for the planner and the answering model | The saved searched one if there is one, otherwise as typed |

Not covered: what stands after the first 700 characters of an
older answer, and answers to more than 10 questions before the last `history_turns`, unless the
message names the topic.

**Judged multi-turn test.** Twelve 3-turn conversations (24 follow-ups), real pipeline and gpt-4o,
judged by gpt-4o. Pairwise verdicts count only when they agree with the two conversations shown in both orders.

| | No memory (old) | History only | History + rewrite (default) |
|---|---|---|---|
| Follow-ups whose passages include the conversation's chapter | 14/24 | 14/24 | **23/24** |
| Follow-ups refused for lack of passages | 5/24 | 5/24 | **0/24** |
| Reference resolution (1–5) | 4.62 | 4.83 | **4.96** |
| Responsiveness (1–5) | 3.79 | 4.00 | **4.62** |
| Groundedness (1–5) | 3.83 | 4.12 | **4.83** |
| Pairwise wins vs no memory | – | 7 of 12 (3 lost) | **11 of 12 (0 lost)** |

History alone helps the model understand the question, but retrieval still searches with the
user's words, so "Which enzyme starts the first step of their synthesis?" retrieved deoxysugar
passages. The rewrite ("...of N-glycan synthesis?") fixes that. Set `history_turns: 0` to turn
memory off.

## Inline chapter references (evaluated)

Answers now cite chapters inside the text, e.g. "... at asparagine residues (Ch. 9)." The
model is asked to end factual sentences with the number of the passage they came from
(`[SOURCE 2]`); the server replaces each number with that passage's chapter
(`rag/source_meta.py::link_inline_citations`). Before this, the model wrote bare `[SOURCE n]`
markers in about 1 answer in 8, and readers could not map them to anything.

- A run of sentences from the same chapter gets one reference at the end of the run, within each paragraph.
- Several sources become "(Ch. 9, 10)"; glossary passages become "(Glossary)". Numbers
  outside the context are removed.
- Every chapter cited inline is also listed under **Sources**, not "Related chapters".
- References are removed from the conversation history sent back to the model, so it cites
  the new passages instead of copying old references.
- The prompt also tells the model to cite only what a source says and to leave out its own
  conclusions.

**Test** (60 random study-guide questions, gpt-4o; 118 citations sampled and checked by gpt-4o
against the passages the model was given):

| | Result |
|---|---|
| Answers with chapter references | 60/60 |
| Raw `[SOURCE n]` left in the text | 0 |
| Chapter references that also appear under Sources | 60/60 answers |
| Citation supported by the passage it names | 93 correct, 20 partly, 5 wrong |

Of the 5 wrong, 4 were sentences that no passage supports (the model's own inference), not a
wrong chapter. Inline references make such sentences easier to spot.

## Complete list answers, repeated passages and figure text (evaluated)

**Problem.** Asked for "the nine most common monosaccharide building blocks", the bot sometimes listed eight, leaving out GalNAc. The book's list of nine is shown only in Figure 2.4, an image the PDF text does not contain. The Chapter 2 text never names GalNAc together with the other eight. In the retrieved passages, only a Chapter 20 chunk mentioned GalNAc, and two near-identical Chapter 2 chunks (the 200-character chunk overlap) used two of the twelve context slots for the same text.

**What changed**

- **One search per expected list item.** When a question asks for a number of items ("nine ... monosaccharides", "four classes of"), the planner writes one search per item it expects, naming each by full name and abbreviation, for example "N-acetylgalactosamine (GalNAc) vertebrate glycans" (`rag/generator.py::requested_count`, `PLAN_PROMPT`).
  - These are search terms only; the answer still comes from the passages found.
  - Each item search adds its best new chunk, up to the number asked, and uses 5 candidates so the extra time stays under 1 s.
- **Near-duplicate passages give up their slot.** After reranking, a chunk whose text is mostly (60% or more) contained in a higher-ranked chunk is skipped, and the next most relevant chunk takes its place (`rag/overlap.py::drop_near_duplicates`).
- **Repeated text is cut before the model sees it.** Any passage of 60 or more characters already shown in a higher-ranked chunk is replaced with "…" in the later chunk; a chunk left with almost nothing new is dropped (`rag/overlap.py::trim_overlaps`). The higher-ranked chunk keeps its full text.
- **The last sentence of a dropped passage is kept.** A section often ends in a short chunk that mostly repeats the one before it. What only that chunk says is added to the end of the better chunk, if both are from the same chapter (`rag/overlap.py::keep_rest`). This concerns 67 of the 3,036 chunks and adds up to about 190 characters.
  - Both checks compare exact 30-character snippets, about 0.01 s per answer. A character-by-character diff gave the same result but cost about 1.5 s.
- **Figure text.** `config/figure_text.json` holds the content of figures that exist only as images. Ingestion adds each entry as its own chunk in the chapter and section of the figure's caption. The first entry is Figure 2.4, the nine common monosaccharides.
- **Prompt.** Two changes from the previous prompt:
  - "Do not leave out important details the question needs, such as a named item, enzyme, step, or condition, when a source gives them, even if only briefly or in a different source from the main one. Use only what the sources state."
  - For "N items" questions, look through every source for the items, not only the source that states the list, and list every supported item up to the number asked.

  Outside knowledge is still not allowed.
- **Provider safety refusals.** OpenAI's safety filter rejected one textbook question, about how ricin enters cells (error `bio_policy`). That returned HTTP 500 to the user and stopped evaluation runs. Such refusals now get a polite "please rephrase" answer, and the evaluation records the failed question instead of stopping.
- `CHROMA_COLLECTION` chooses the book collection (default `glyco_corpus`), so a new ingest can be tested beside the live one.

**Measured effect.** All grades were judged by gpt-6-luna.

The nine-monosaccharides question:

| | Before | After |
|---|---|---|
| Answers listing all nine (including GalNAc) | 6 of 7 stored answers | 7 of 7 test answers (5 during development, 2 with the final prompt) |

The graded set (15 questions), with two runs per setup:

| | Previous version, same day | New version |
|---|---|---|
| Book-key grade | 7.14 (6.73 / 7.55) | **7.38** (7.18 / 7.59) |
| Holistic grade | 7.53 | **7.70** |
| Factual errors (2 runs) | 1 | 1 |
| Median words / seconds | 140 / 9.7 | 156 / 9.9 |

The broad set (384 questions):

| | Previous broad run (df51ce2) | New version |
|---|---|---|
| Answers the question (1–5) | 4.530 | **4.609** |
| Grounded (1–5) | 4.893 | **4.903** |
| Expected chapter cited | 89.1% | 89.8% |
| Median words | 115 | 116 |
| Median / p90 seconds | 8.5 / 13.9 | 9.1 / 14.9 |

Switching each change off in turn (`evaluation/ablate.py`) moved the graded grade by less than 0.1; none of them lowers quality. Two runs of identical code on the same day differed by up to 0.8 on the 15-question grade, so the 384-question set is the better guide.

**Rejected: "include everything".** A first version of the prompt told the model to include every item and detail any source supports. It raised "answers the question" to 4.596, but made answers about 25% longer and slower (141 words, 15.9 s median). It was replaced by the "do not leave out important details" rule above, which scores as well at the usual length.

**Search index note.** Chroma's vector search is approximate. Across the 348 single questions it finds about 99% of the 24 true nearest chunks. A freshly built index can still miss the best chunk for an occasional question, so after re-ingesting, a question that used to be answered may be refused. Setting `hnsw:search_ef` when creating the collection had no measurable effect with Chroma 0.6.

**After upgrading**

1. Re-ingest so the figure text is indexed: `docker compose -f docker-compose.ingest.yml up --build`.
2. Rebuild the app: `docker compose -f docker-compose.streamlit.app.yml up --build -d`.
3. Ask "What are the nine most common monosaccharide building blocks found in vertebrate glycans?". The answer should list nine, including N-acetylgalactosamine (GalNAc).

To describe another image-only figure, add it to `config/figure_text.json` under its printed number (for example `"9.3"`), writing only what the figure shows, then re-ingest.
