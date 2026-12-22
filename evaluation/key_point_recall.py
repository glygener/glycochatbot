"""Where do missed answer-key points get lost: in retrieval or in answer writing?

For each of the 15 study questions, the question is asked through the real pipeline and
the context shown to the model is recorded. A judge then checks every answer-key point
the textbook contains (key_points with status "stated" or "partly") twice:

* in_context: do the retrieved passages contain it?
* in_answer:  does the answer state it?

A point missed by the answer but present in the context was retrieved but not used
(retrieval changes cannot help; prompt or answer writing must). A point missing from the
context was never retrieved (more or better search can help).

    evaluation/run.sh key_point_recall.py --out /app/evaluation/results/recall.json
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from regression_check import ask, build_pipeline, judge_json  # noqa: E402

JUDGE = """You check where facts appear. Below are a glycobiology QUESTION, the CONTEXT
passages a tutor was given, the tutor's ANSWER, and numbered KEY POINTS.

For each key point, in order, say whether its substance is present
- in_context: "yes", "partly" or "no" (anywhere in the CONTEXT passages)
- in_answer: "yes", "partly" or "no" (in the ANSWER)
Equivalent wording counts as present.

QUESTION: {question}

CONTEXT:
{context}

ANSWER:
{answer}

KEY POINTS:
{points}

Reply in JSON: {{"points": [{{"in_context": "yes|partly|no", "in_answer": "yes|partly|no"}}, ...]}}"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--judge-model", default="gpt-6-luna")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--set", action="append", default=[], help="LLM option override key=value")
    parser.add_argument("--system-prompt", help="system prompt file to use instead")
    args = parser.parse_args()

    from langchain_openai import ChatOpenAI

    judge = ChatOpenAI(model=args.judge_model, reasoning_effort="medium", timeout=180,
                       max_retries=2).bind(response_format={"type": "json_object"})
    pipeline, seen = build_pipeline(args.set, args.system_prompt)
    questions = json.loads((HERE / "study_questions.json").read_text(encoding="utf-8"))

    def one(item):
        points = [p for p in item.get("key_points") or [] if p.get("status") in ("stated", "partly")]
        response, secs, context, _ = ask(pipeline, seen, item["question"])
        listed = "\n".join(f"{i + 1}. {p.get('book_version') or p['point']}" for i, p in enumerate(points))
        verdict = judge_json(judge, JUDGE.format(
            question=item["question"], context=context, answer=response.answer, points=listed))
        marks = (verdict.get("points") or [])[: len(points)]
        marks += [{"in_context": "no", "in_answer": "no"}] * (len(points) - len(marks))
        rows = []
        for point, mark in zip(points, marks):
            rows.append({"point": point["point"], "chapter": point.get("chapter"),
                         "in_context": mark.get("in_context"), "in_answer": mark.get("in_answer")})
        return {"id": item["id"], "answer": response.answer, "secs": secs, "points": rows}

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(one, questions))

    def count(pred):
        return sum(pred(p) for r in results for p in r["points"])

    total = count(lambda p: True)
    missed = lambda p: p["in_answer"] != "yes"  # noqa: E731
    summary = {
        "points": total,
        "answered": count(lambda p: p["in_answer"] == "yes"),
        "missed_or_partly": count(missed),
        "missed_but_in_context": count(lambda p: missed(p) and p["in_context"] == "yes"),
        "missed_partly_in_context": count(lambda p: missed(p) and p["in_context"] == "partly"),
        "missed_not_in_context": count(lambda p: missed(p) and p["in_context"] == "no"),
        "in_context": count(lambda p: p["in_context"] == "yes"),
        "median_secs": sorted(r["secs"] for r in results)[len(results) // 2],
    }
    out = Path(args.out)
    out.write_text(json.dumps({"summary": summary, "questions": results}, indent=1,
                              ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for r in results:
        for p in r["points"]:
            if missed(p):
                print(f"Q{r['id']} ch{p['chapter']} context={p['in_context']:6s} "
                      f"answer={p['in_answer']:6s} {p['point'][:110]}")


if __name__ == "__main__":
    main()
