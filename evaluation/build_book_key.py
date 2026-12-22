"""Build a book-grounded answer key for the graded study questions.

The study-question answer key was written from general knowledge, so it rewards facts
the textbook never states (and a textbook-grounded chatbot cannot give). This script
splits each key answer into atomic key points, searches the indexed textbook for each
point, and asks a judge model whether the retrieved passages state it. Points the book
states (or the part of a point it states) become the book key used by
regression_check.py; the rest are kept in the file, marked "not_found", for review.

Run inside the backend image so it can reach ChromaDB (see evaluation/README.md):

    python /app/evaluation/build_book_key.py --in /app/evaluation/study_questions.json
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for sub in ("/app/packages", "/app/apps/backend/src"):
    if sub not in sys.path:
        sys.path.insert(0, sub)


SPLIT = """Split this answer key into its atomic key points: each a single fact a grader
would check for (a named item, step, mechanism, residue, enzyme, number or distinction).
Keep the key's own wording and specifics. Usually 4 to 10 points.

Question: {question}

Answer key: {key}

Reply in JSON: {{"points": ["...", "..."]}}"""

CHECK = """You check whether a glycobiology textbook states a fact. Below are passages
from the textbook, each labelled with its chapter.

Fact to check: {point}
(It is one key point of the answer to: {question})

Decide:
- "stated": the passages state this fact (paraphrase or equivalent terms are fine).
- "partly": the passages state part of it; give the part they state as book_version,
  in one sentence, using the passages' facts only.
- "not_found": the passages do not state it.
Be strict: a fact you know is true but the passages do not say is "not_found".

PASSAGES:
{passages}

Reply in JSON: {{"status": "stated|partly|not_found", "book_version": "<the supported
statement, or empty>", "chapter": <chapter number of the best passage, or null>,
"quote": "<short supporting quote from that passage, or empty>"}}"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--in", dest="path", default="/app/evaluation/study_questions.json")
    parser.add_argument("--judge-model", default="gpt-6-luna",
                        help="checks key points; a costlier model only when agreed")
    parser.add_argument("--only", type=int, nargs="*", help="question ids to (re)build")
    parser.add_argument("--review-only", action="store_true",
                        help="only rewrite book_key.md from the JSON (no API calls)")
    args = parser.parse_args()

    path = Path(args.path)
    questions = json.loads(path.read_text(encoding="utf-8"))
    if args.review_only:
        write_review(questions, path.with_name("book_key.md"))
        return

    from langchain_core.documents import Document
    from langchain_openai import ChatOpenAI
    from sklearn.feature_extraction.text import TfidfVectorizer

    from rag.pipeline import RAGPipeline

    pipeline = RAGPipeline()
    store = pipeline.retriever.vectorstore
    judge = ChatOpenAI(
        model=args.judge_model, reasoning_effort="medium", timeout=180, max_retries=2
    ).bind(response_format={"type": "json_object"})

    # Keyword search over every chunk catches exact terms (for example "en bloc") that
    # the small embedding model ranks low.
    everything = store.get(include=["documents", "metadatas"])
    docs = [Document(page_content=d, metadata=m)
            for d, m in zip(everything["documents"], everything["metadatas"])]
    tfidf = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2))
    matrix = tfidf.fit_transform([d.page_content for d in docs])

    def keyword(text: str, n: int = 6) -> list[Document]:
        scores = (matrix @ tfidf.transform([text]).T).toarray().ravel()
        return [docs[i] for i in scores.argsort()[::-1][:n] if scores[i] > 0]

    def evidence(question: str, point: str) -> str:
        found = (store.similarity_search(f"{question} {point}", k=8)
                 + store.similarity_search(point, k=6) + keyword(point))
        seen, parts = set(), []
        for doc in found:
            text = doc.page_content.strip()
            if text in seen:
                continue
            seen.add(text)
            chapter = doc.metadata.get("chapter_number")
            parts.append(f"[Chapter {chapter}] {text}")
        return "\n\n".join(parts[:16])

    def ask_json(prompt: str) -> dict:
        return json.loads(judge.invoke(prompt).content)

    def check(question: str, point: str) -> dict:
        try:
            verdict = ask_json(CHECK.format(point=point, question=question,
                                            passages=evidence(question, point)))
        except Exception as exc:  # keep going; the point is reported as unchecked
            return {"point": point, "status": "error", "error": str(exc)}
        status = str(verdict.get("status") or "not_found").lower()
        return {
            "point": point,
            "status": status if status in ("stated", "partly", "not_found") else "not_found",
            "book_version": verdict.get("book_version") or "",
            "chapter": verdict.get("chapter"),
            "quote": verdict.get("quote") or "",
        }

    for item in questions:
        if args.only and item["id"] not in args.only:
            continue
        points = ask_json(SPLIT.format(question=item["question"], key=item["answer_key"]))["points"]
        with ThreadPoolExecutor(6) as pool:
            checked = list(pool.map(lambda p: check(item["question"], p), points))
        item["key_points"] = checked
        item["book_key"] = [
            c["point"] if c["status"] == "stated" else c["book_version"]
            for c in checked
            if c["status"] == "stated" or (c["status"] == "partly" and c["book_version"])
        ]
        counts = {s: sum(c["status"] == s for c in checked) for s in ("stated", "partly", "not_found")}
        print(f"Q{item['id']}: {counts}", flush=True)
        path.write_text(json.dumps(questions, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_review(questions, path.with_name("book_key.md"))


def write_review(questions: list[dict], path: Path) -> None:
    """A readable copy of the key for people to review. Edit the JSON, not this file."""
    marks = {"stated": "In the book", "partly": "Partly", "not_found": "Not found", "error": "Error"}
    lines = [
        "# Book-grounded answer key",
        "",
        "Generated by `evaluation/build_book_key.py` from `study_questions.json`; edit the",
        "JSON (`book_key` lists what is graded) and rerun with `--review-only` to refresh this",
        "file. **In the book**: the key point is graded as written. **Partly**: only the",
        "book's version (shown) is graded. **Not found**: not graded.",
        "",
    ]
    for item in questions:
        points = item.get("key_points") or []
        counts = {k: sum(p["status"] == k for p in points) for k in marks}
        lines += [
            f"## Q{item['id']} ({item['level']}): {item['title']}",
            "",
            item["question"],
            "",
            f"{counts['stated']} in the book, {counts['partly']} partly, "
            f"{counts['not_found']} not found; {len(item.get('book_key') or [])} points graded.",
            "",
            "| Key point | Book | Graded as | Chapter |",
            "|---|---|---|---|",
        ]
        for p in points:
            graded = p["point"] if p["status"] == "stated" else (
                p.get("book_version") if p["status"] == "partly" else "—")
            cell = lambda text: " ".join(str(text or "").split()).replace("|", "/")
            lines.append(f"| {cell(p['point'])} | {marks.get(p['status'], p['status'])} | "
                         f"{cell(graded)} | {cell(p.get('chapter') or '')} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
