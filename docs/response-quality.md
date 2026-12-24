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
- Retrieval gate threshold calibrated on cross-encoder scores (`min_rerank_score: -5.0`). Off-topic questions are refused before the LLM is called.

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
3. Rebuild the app: `docker compose -f docker-compose.streamlit.app.yml up --build`. The first question downloads the reranker (~90 MB) into the `hf_cache` volume.
4. Ask "what are n-glycans", "what are o-glycans" and "what are fungi"; they should cite Chapters 9, 10 and 23 with `NBK579964`, `NBK579921` and `NBK579942`.

## Further recommendations (not implemented)

- **Hybrid search**: add BM25 keyword search alongside vectors for exact terms (gene names like `MGAT5`, `ST6GAL1`, abbreviations such as CDG).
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

## Conversation memory (evaluated)

For a textbook question that follows earlier turns, the backend now:

1. gives the model the last `history_turns` (default 3) question/answer pairs, with the
   source footer stripped and each answer cut to about 700 characters (`CONVERSATION SO FAR` in
   `prompts/*/human.txt`). The system prompt says to use them only to resolve what the question
   refers to; facts must still come from the textbook passages;
2. when the question looks like a follow-up ("it", "they", "the one you mentioned", "summarize your
   last answer", ...), asks the LLM to rewrite it as a standalone question first, and uses that for
   chapter routing and retrieval (`rewrite_follow_ups`, default on). This adds one short LLM call,
   0.6–0.9 s with gpt-4o. If the rewrite fails, the original question is used.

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
