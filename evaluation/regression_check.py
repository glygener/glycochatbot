"""Regression check to run before a change to retrieval, prompts or models ships.

Two parts, both run through the real RAGPipeline.ask():

1. Graded study questions (evaluation/study_questions.json, 15 questions). Each answer
   is graded against the book key: the key points the textbook states (built by
   build_book_key.py). Grade = 10 x (covered + half of partly covered) / points, minus
   one per factual error (at most two). A holistic grade against the original key is
   reported too, for comparison with earlier manual grading.
2. Broad set (eval_questions.csv, 348 single questions + 36 conversation turns). For
   each answer: refused or not, whether an expected chapter is among the cited
   chapters, banned "voice" phrases (passages, the textbook ...), words, seconds, and a
   judge's 1-5 scores for grounding (every claim supported by the context shown) and
   for answering the question.

Usage (inside the backend image, see evaluation/README.md):

    python /app/evaluation/regression_check.py --out /app/evaluation/results/new.json
    python /app/evaluation/regression_check.py --compare old.json new.json

To measure another configuration without rebuilding, override LLM options and the
system prompt, for example the settings before sub-question search:

    python /app/evaluation/regression_check.py --out old.json \
        --set top_k_rerank=6 --set max_chunks_per_chapter=3 --set sub_queries=0 \
        --system-prompt /app/evaluation/prompts/system_before.txt
"""

import argparse
import csv
import dataclasses
import json
import re
import statistics as st
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for sub in ("/app/packages", "/app/apps/backend/src"):
    if sub not in sys.path:
        sys.path.insert(0, sub)

HERE = Path(__file__).resolve().parent

# Phrases the facts-only voice rules forbid (see prompts/openai/system.txt, VOICE).
VOICE_RE = re.compile(
    r"\b(passages|this passage|the (text)?book|provided (sources|context|material|text)"
    r"|the sources (do|does|say|state|describe|show)|excerpts?"
    r"|not (established|specified|described|mentioned|stated|addressed|given) (in|by) the)\b",
    re.I,
)


BOOK_GRADE = """You grade a glycobiology tutor's answer against the key points it should
cover. These key points are all stated in the textbook the tutor answers from.

Question: {question}

Key points:
{points}

Answer:
{answer}

For each key point, in order, say "covered", "partly" or "missed" (equivalent wording
counts as covered). Then list factual errors in the answer (statements that are wrong,
not merely extra or beyond the key points).

Reply in JSON: {{"points": ["covered|partly|missed", ...], "errors": ["...", ...]}}"""

HOLISTIC_GRADE = """You are grading a glycobiology tutor chatbot's answer against an answer key.

Compare the answer with the key for accuracy and coverage of its key points, then adjust for clarity, whether it answered the question that was asked, and any errors.
9-10 = matches the key with no meaningful gaps; 7-8 = correct but missing one or two key points; 5-6 = partly answers; below 5 = misses the core of the question.

Question: {question}

Answer key: {key}

Chatbot answer:
{answer}

Reply in JSON: {{"grade": <integer 0-10>, "missed": "<short list of key points missed or errors>"}}"""

BROAD_JUDGE = """You check a glycobiology tutor's answer. The tutor may only use the
numbered CONTEXT sources below.

QUESTION: {question}
{history}
CONTEXT:
{context}

ANSWER:
{answer}

Score 1-5:
- grounded: 5 = every factual claim is supported by CONTEXT; 1 = mostly unsupported.
- answers: 5 = directly and fully answers the question asked; 1 = does not answer it.

Reply in JSON: {{"grounded": <1-5>, "answers": <1-5>, "note": "<one short sentence>"}}"""


def build_pipeline(overrides: list[str], system_prompt: str | None):
    from langchain_core.prompts import ChatPromptTemplate

    from rag.pipeline import RAGPipeline

    pipeline = RAGPipeline()
    changes = {}
    for item in overrides:
        key, _, raw = item.partition("=")
        current = getattr(pipeline.config.llm, key)
        if current is None or isinstance(current, str):
            value = None if raw.lower() in ("none", "null") else raw
        elif isinstance(current, bool):
            value = raw.lower() in ("1", "true", "yes")
        else:
            value = type(current)(raw)
        changes[key] = value
    if changes:
        llm = dataclasses.replace(pipeline.config.llm, **changes)
        object.__setattr__(pipeline.config, "llm", llm)
    if system_prompt:
        human = (pipeline.config.project_root / pipeline.config.prompt_dir / "human.txt").read_text()
        pipeline.generator.prompt = ChatPromptTemplate.from_messages(
            [("system", Path(system_prompt).read_text()), ("human", human)]
        )

    # Record the context each answer was written from, for the grounding judge.
    seen = threading.local()
    generate = pipeline.generator.generate

    def recording_generate(question, context, history="", **options):
        seen.context = context
        return generate(question, context, history, **options)

    pipeline.generator.generate = recording_generate
    return pipeline, seen


def ask(pipeline, seen, question, prior=None):
    """Ask like api/orchestrator.py does: plain for a first turn, with history after."""
    from session.helpers import (
        build_conversation_history,
        build_planner_conversation,
        enrich_query_with_history,
        format_history,
        past_answers,
    )

    seen.context = ""
    start = time.time()
    prior = prior or []
    history = build_conversation_history(prior, pipeline.config.history_turns)
    if history:
        response = pipeline.ask(
            enrich_query_with_history(question, prior),
            routing_text=question,
            history=format_history(history),
            question=question,
            condense=True,
            conversation=build_planner_conversation(
                prior, pipeline.config.history_turns, pipeline.config.planner_earlier_answers),
            past_answers=past_answers(prior, pipeline.config.history_turns),
        )
    else:
        response = pipeline.ask(question, routing_text=question)
    return response, round(time.time() - start, 1), seen.context, format_history(history) if history else ""


def message(role, content, number):
    from session.store import MessageRecord

    return MessageRecord(id=str(number), session_id="eval", role=role, content=content,
                         citations_json=None, created_at="")


def judge_json(judge, prompt):
    for attempt in range(3):
        try:
            return json.loads(judge.invoke(prompt).content)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def run_graded(pipeline, seen, judge, workers):
    questions = json.loads((HERE / "study_questions.json").read_text(encoding="utf-8"))

    def one(item):
        response, secs, _, _ = ask(pipeline, seen, item["question"])
        answer = response.answer
        cited = sorted({int(str(s.chapter_number)) for s in response.sources
                        if s.cited and str(s.chapter_number).isdigit()})
        key = [int(n) for n in re.findall(r"\d+", item.get("key_chapters") or "")]
        row = {"id": item["id"], "level": item["level"], "answer": answer, "secs": secs,
               "words": len(answer.split()), "cited_chapters": cited, "key_chapters": key,
               "key_cited": sum(k in cited for k in key), "extra_cited": len(set(cited) - set(key))}
        points = item.get("book_key") or []
        if points:
            verdict = judge_json(judge, BOOK_GRADE.format(
                question=item["question"], answer=answer,
                points="\n".join(f"{i + 1}. {p}" for i, p in enumerate(points))))
            marks = (verdict.get("points") or [])[: len(points)]
            marks += ["missed"] * (len(points) - len(marks))
            covered = sum(m == "covered" for m in marks) + 0.5 * sum(m == "partly" for m in marks)
            errors = [e for e in verdict.get("errors") or [] if str(e).strip()]
            row.update(book_grade=round(max(0.0, 10 * covered / len(points) - min(2, len(errors))), 1),
                       book_marks=marks, errors=errors)
        holistic = judge_json(judge, HOLISTIC_GRADE.format(
            question=item["question"], key=item["answer_key"], answer=answer))
        row.update(holistic_grade=holistic.get("grade"), holistic_missed=holistic.get("missed"))
        return row

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, questions))


def load_broad(limit):
    path = HERE.parent / "eval_questions.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    singles = [r for r in rows if not r["conversation"]]
    conversations = defaultdict(list)
    for r in rows:
        if r["conversation"]:
            conversations[r["conversation"]].append(r)
    if limit:
        singles = singles[:limit]
        conversations = dict(list(conversations.items())[: max(1, limit // 30)])
    return singles, [sorted(c, key=lambda r: int(r["turn"])) for c in conversations.values()]


def broad_row(pipeline, seen, judge, row, prior=None):
    try:
        return _broad_row(pipeline, seen, judge, row, prior)
    except Exception as exc:  # one failed request must not lose the whole run
        print(f"question {row['id']} failed: {exc}", flush=True)
        return {"id": int(row["id"]), "set": row["question_set"], "question": row["question"],
                "answer": "", "secs": 0.0, "words": 0, "refused": True, "error": str(exc)[:300],
                "expected_cited": None, "expected_listed": None, "voice_hits": []}, ""


def _broad_row(pipeline, seen, judge, row, prior=None):
    response, secs, context, history = ask(pipeline, seen, row["question"], prior)
    expected = {int(x) for x in re.findall(r"\d+", row["expected_chapters"] or "")}
    def chapters(sources):
        return {int(str(s.chapter_number)) for s in sources if str(s.chapter_number).isdigit()}

    cited = chapters(s for s in response.sources if s.cited)
    listed = chapters(response.sources)
    refused = not response.in_scope
    out = {
        "id": int(row["id"]), "set": row["question_set"], "question": row["question"],
        "searched": response.searched_question, "answer": response.answer, "secs": secs, "words": len(response.answer.split()),
        "refused": refused,
        "expected_cited": bool(expected & cited) if expected else None,
        "expected_listed": bool(expected & listed) if expected else None,
        "voice_hits": sorted({m.group(0).lower() for m in VOICE_RE.finditer(response.answer)}),
    }
    if not refused and context:
        verdict = judge_json(judge, BROAD_JUDGE.format(
            question=row["question"], context=context, answer=response.answer,
            history=f"\nCONVERSATION SO FAR:\n{history}\n" if history else ""))
        out.update(grounded=verdict.get("grounded"), answers=verdict.get("answers"),
                   note=verdict.get("note"))
    return out, response.answer


def run_broad(pipeline, seen, judge, workers, limit):
    singles, conversations = load_broad(limit)

    def single(row):
        return broad_row(pipeline, seen, judge, row)[0]

    def conversation(turns):
        prior, results = [], []
        for turn in turns:
            result, answer = broad_row(pipeline, seen, judge, turn, prior)
            results.append(result)
            asked = message("user", turn["question"], len(prior))
            asked.searched_question = result.get("searched")  # like the app
            prior += [asked,
                      message("assistant", answer, len(prior) + 1)]
        return results

    with ThreadPoolExecutor(workers) as pool:
        single_rows = list(pool.map(single, singles))
        conversation_rows = [r for rows in pool.map(conversation, conversations) for r in rows]
    return single_rows + conversation_rows


def mean(values):
    values = [v for v in values if v is not None]
    return round(st.mean(values), 3) if values else None


def summarize(result):
    summary = {}
    graded = result.get("graded") or []
    if graded:
        summary.update(
            graded_book_grade=mean(r.get("book_grade") for r in graded),
            graded_book_8_plus=sum((r.get("book_grade") or 0) >= 8 for r in graded),
            graded_holistic_grade=mean(r.get("holistic_grade") for r in graded),
            graded_holistic_8_plus=sum((r.get("holistic_grade") or 0) >= 8 for r in graded),
            graded_errors=sum(len(r.get("errors") or []) for r in graded),
            graded_median_secs=st.median(r["secs"] for r in graded),
            graded_median_words=st.median(r["words"] for r in graded),
            # Share of the question set's chapters (e.g. Q3 -> Ch. 6) listed under Sources,
            # and other chapters cited per answer (lower = fewer unnecessary sources).
            graded_key_chapter_cited=round(
                sum(r.get("key_cited", 0) for r in graded)
                / max(1, sum(len(r.get("key_chapters") or []) for r in graded)), 3)
            if any("key_chapters" in r for r in graded) else None,
            graded_extra_cited=mean(r.get("extra_cited") for r in graded),
        )
    broad = result.get("broad") or []
    if broad:
        answered = [r for r in broad if not r["refused"]]
        timed = [r for r in broad if not r.get("error")] or broad
        summary.update(
            broad_questions=len(broad),
            broad_errors=sum(bool(r.get("error")) for r in broad),
            broad_refused=sum(r["refused"] for r in broad),
            broad_expected_chapter_cited=mean(
                float(r["expected_cited"]) for r in broad if r["expected_cited"] is not None),
            broad_expected_chapter_listed=mean(
                float(r["expected_listed"]) for r in broad if r["expected_listed"] is not None),
            broad_grounded=mean(r.get("grounded") for r in answered),
            broad_answers=mean(r.get("answers") for r in answered),
            broad_grounded_below_4=sum((r.get("grounded") or 5) < 4 for r in answered),
            broad_voice_hits=sum(bool(r["voice_hits"]) for r in broad),
            broad_median_words=st.median(r["words"] for r in answered) if answered else None,
            broad_median_secs=st.median(r["secs"] for r in timed),
            broad_p90_secs=sorted(r["secs"] for r in timed)[int(0.9 * (len(timed) - 1))],
        )
    return summary


# A change should not ship if any of these get worse by more than the allowed amount
# (run-to-run noise on the 15 graded questions is about 0.3 points).
CHECKS = [
    ("graded_book_grade", "higher", 0.3),
    ("graded_holistic_grade", "higher", 0.3),
    ("graded_key_chapter_cited", "higher", 0.06),
    ("broad_refused", "lower", 4),
    # The expected (study-guide) chapter must still be shown, under Sources or Related.
    # Whether it is under Sources is only reported: a secondary chapter moves to Related
    # when a more relevant chapter covers the point (run 3 grading feedback).
    ("broad_expected_chapter_listed", "higher", 0.02),
    ("broad_grounded", "higher", 0.1),
    ("broad_answers", "higher", 0.1),
    ("broad_voice_hits", "lower", 2),
]


def compare(old_path, new_path):
    old = json.loads(Path(old_path).read_text())["summary"]
    new = json.loads(Path(new_path).read_text())["summary"]
    failures = []
    print(f"{'metric':34s} {'old':>9s} {'new':>9s} {'change':>9s}")
    for key in new:
        a, b = old.get(key), new.get(key)
        delta = round(b - a, 3) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else ""
        flag = ""
        for name, better, allowed in CHECKS:
            if name == key and delta != "":
                worse = -delta if better == "higher" else delta
                if worse > allowed:
                    flag = "  WORSE"
                    failures.append(key)
        print(f"{key:34s} {str(a):>9s} {str(b):>9s} {str(delta):>9s}{flag}")
    print("\nRESULT:", "FAIL (" + ", ".join(failures) + ")" if failures else "PASS")
    return not failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", help="where to write the results JSON")
    parser.add_argument("--compare", nargs=2, metavar=("OLD", "NEW"))
    parser.add_argument("--set", action="append", default=[], help="LLM option override key=value")
    parser.add_argument("--system-prompt", help="system prompt file to use instead")
    parser.add_argument("--skip-graded", action="store_true")
    parser.add_argument("--skip-broad", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="first N broad questions only")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--judge-model", default="gpt-6-luna",
                        help="grades the study questions; a costlier model only when agreed")
    parser.add_argument("--broad-judge-model", default="gpt-6-luna",
                        help="scores the broad set (same judge for old and new)")
    args = parser.parse_args()

    if args.compare:
        sys.exit(0 if compare(*args.compare) else 1)
    if not args.out:
        parser.error("--out is required unless --compare is given")

    from langchain_openai import ChatOpenAI

    def make_judge(model):
        return ChatOpenAI(model=model, reasoning_effort="medium", timeout=180,
                          max_retries=2).bind(response_format={"type": "json_object"})

    pipeline, seen = build_pipeline(args.set, args.system_prompt)
    llm = pipeline.config.llm
    result = {"settings": {
        "model": llm.model, "top_k_rerank": llm.top_k_rerank,
        "max_chunks_per_chapter": llm.max_chunks_per_chapter, "sub_queries": llm.sub_queries,
        "overrides": args.set, "system_prompt": args.system_prompt or "(built in)",
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }}
    if not args.skip_graded:
        result["graded"] = run_graded(pipeline, seen, make_judge(args.judge_model), args.workers)
        print("graded:", json.dumps(summarize({"graded": result["graded"]})), flush=True)
    if not args.skip_broad:
        result["broad"] = run_broad(pipeline, seen, make_judge(args.broad_judge_model),
                                    args.workers, args.limit)
    result["summary"] = summarize(result)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=1))


if __name__ == "__main__":
    main()
