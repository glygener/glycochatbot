# Choose LLM / LLM API from configuration

Runtime selection of the **chat** model used for response generation. Embeddings and ranking are not switched with this setting.

## How to switch

In `.env` at the project root:

```env
LLM_OPTION=free
```

| Value | Model | Key required |
|-------|--------|----------------|
| `free` (default if unset or empty) | Groq `openai/gpt-oss-20b` | `GROQ_API_KEY` |
| `openai` | OpenAI `gpt-6-luna` | `OPENAI_API_KEY` |

Restart the backend after changing `LLM_OPTION`. Ingestion does not need a restart for this value.

Confirm the active model, on the server itself:

```bash
curl http://127.0.0.1:8000/status
```

The response includes `llm_option`, `llm_provider`, and `llm_model`. Like `/health`, this address cannot be reached
from outside the server.

## Configuration file

[`config/llms.json`](../config/llms.json) is the catalog. `LLM_OPTION` must match a key under `options`.

Each option stores:

- `provider` / `model` / `temperature`
- `prompt_dir`
- `chunk_size` / `chunk_overlap` (documented per LLM; ingest uses the `ingest` block instead)
- `top_k_retrieval` / `top_k_rerank` / `min_rerank_score`
- `ranking_strategy` (`cross_encoder`, or `none` to skip reranking; the LLM never ranks)

The `ingest` block is always used for embedding generation (MiniLM). The `reranker` block sets the ranking model (`cross-encoder/ms-marco-MiniLM-L-6-v2`); the chat LLM is not used for ranking.

Optional override: `LLM_CONFIG_PATH` pointing at another JSON file.

To use a different Groq model, change `options.free.model` in `llms.json`.

## What differs between the free and the paid option

Both options use the same code, pages, database, library and search. They differ in the model, in the
settings in `config/llms.json` and in the prompt.

**Same in both:** hyphen repair, spelling correction, the check whether a message is a follow-up,
follow-ups made into a full question, separate replies for off-topic and unclear questions, "Understood
as: ..." with its copy button, references, saved chats, limits per user,
questions in other languages, keyword search with the words of the question, no earlier answers with a complete question, preferences for a
chat and styles for one answer ([response-quality.md](response-quality.md)), and the core answer rules
(tutor tone, answer every part, only facts from the sources, no remarks on what is missing).

| | `openai` (paid) | `free` (Groq) | Why, and what it means |
|---|---|---|---|
| Model | gpt-6-luna, high reasoning effort | gpt-oss-20b, low effort (set in `packages/llm/groq.py`) | A smaller model: simpler answers, more mistakes, and it follows the rules less strictly |
| Planner | Reads the question and plans up to 4 searches, which are run | Only reads the question (`max_extra_chunks` 0) | The extra searches took 0.5 to 1.0 s. Without them, one part of a long question can lack a passage |
| Instructions of the planner | With rules for splitting a question into searches | Without these rules; with examples of the reply for preferences and styles instead | The searches are not run, and the small model leaves out what the examples do not show |
| Start of the planner, first question | Once a good passage is found | Together with the search | It adds almost no waiting time |
| Passages for the answer | 12, plus up to 9 | 6 | Groq counts tokens per minute |
| Passages per chapter | 6 | 3 | |
| Search for each item of a list ("the nine ...") | Yes | No | |
| Answers while they are written (`CHAT_STREAMING`) | Appear bit by bit | Appear in one piece | Groq sends a JSON reply only when it is complete, after about 1 s ([details](react-frontend.md#answers-while-they-are-written)) |
| Refusals and confirmations in other languages | Translated by the planner | Fixed texts (`rag/replies.py`) | The small model left them in English or wrote an answer of its own |
| Earlier answers the planner sees in part (`planner_earlier_answers`) | 10 | 3 | Older questions are still listed, without their answer |
| No source answers the question | The model must say so and not write other facts | Softer rule | With the strict rule the small model refused questions that it could answer in part |
| Prompt | Full rules | Short version | Not in the free prompt: rules for lists of a set number of items, whole definitions, exceptions and rarer forms, citing the main chapter, and the list of phrases to avoid |
| Length asked for | 120 to 180 words, 260 to 420 for several parts | 120 to 180, 200 to 300 | The free model often writes less |
| Graded | Yes (runs 1 to 10) | No | The grades in `evaluation/` say nothing about the free option |

**Measured with the free option** (December 28, 2026; 5 study questions, one run each, one at a time):

| | Before, no planner | Planner with searches | Now |
|---|---|---|---|
| Time per first question | 1.6 s | 2.7 s | 1.6 s |
| Model calls, first question | 1 | 2 | 2 |
| Tokens in / out | 2,450 / 460 | 4,450 / 490 | 3,540 / 420 |
| "Where is kitin found and what breaks it down?" | Refused | Answered | Read as chitin; answered in 1 of 2 tries |
| "What are the symptoms?" as first message | Guessed a disease | Asks for more context | Asks for more context |
| Off-topic | "Could not find enough information" | "I can only help with glycobiology questions" | Same |

With preferences and styles (one chat, December 28) the first question took 2.4 s and about 3,930 tokens in and
490 out; later complete questions took 1.1 to 1.5 s.

**Limits of a free Groq key.** Ours allowed 100 calls a day and 8,000 tokens a minute, for all users
together. That is about 50 questions a day (100 first questions without the planner) and 2 a minute, so
the free option suits trying the chatbot, not a class. The limits of a key are on its Groq account page.

**Known limits of the free option:** a question with two parts can be refused if the passages cover only
one, and an answer can still say that the sources do not describe something. It follows wishes about style less closely, above all "in detail" when
short answers are saved.

To run it without the planner, set `sub_queries` to 0: one call for a first question and two later in a
chat, but without spelling correction and the separate replies.

## Prompts folder

Prompts are files, not hardcoded in the generator:

```text
prompts/
  free/
    system.txt
    human.txt
  openai/
    system.txt
    human.txt
```

`{context}` and `{question}` in `human.txt` are filled at runtime. JSON examples in `system.txt` use doubled braces (`{{` / `}}`) so LangChain does not treat them as variables.

## Source changes

| Area | Change |
|------|--------|
| `packages/llm/` | Load JSON, load prompt files, build Groq or OpenAI chat client |
| `apps/backend/src/rag/generator.py` | Uses `create_chat_llm()` and prompt files instead of hardcoded `ChatGroq` |
| `apps/backend/src/rag/config.py` | Reads `LLM_OPTION` + `config/llms.json` |
| `apps/ingestion/` | Chunk/embed settings from the JSON `ingest` block; **ignores** `LLM_OPTION` |
| `apps/backend/src/rag/pipeline.py` | Retrieval embeddings stay MiniLM |
| `apps/backend/src/rag/reranker.py` | Same ranking model for both options |
| `.env.example` | Documents `LLM_OPTION`, `OPENAI_API_KEY` |
| Docker backend/ingest images | Copy `config/` (and `prompts/` for backend) |

## What stays the same

- Ingest and query embeddings: `sentence-transformers/all-MiniLM-L6-v2`
- Reranking: `cross-encoder/ms-marco-MiniLM-L-6-v2`
- UI, sessions, Chroma collection, citation JSON schema
