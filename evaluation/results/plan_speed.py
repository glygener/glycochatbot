import sys, time, json, dataclasses, statistics as st
sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
from rag.pipeline import RAGPipeline
p = RAGPipeline()
qs = [q["question"] for q in json.load(open("/app/evaluation/study_questions.json"))]
for effort in ("low", "none"):
    object.__setattr__(p.config, "llm", dataclasses.replace(p.config.llm, planner_reasoning_effort=effort))
    p.generator._planner = None
    ts, out = [], []
    for q in qs:
        t = time.time(); s = p.generator.plan_queries(q); ts.append(time.time() - t); out.append(s)
    print(effort, f"median {st.median(ts):.2f}s mean parts {st.mean(len(s) for s in out):.1f}")
    for q, s in list(zip(qs, out))[5:9]: print("   ", q[:60], "->", s)
# candidate count for sub-query rerank
p.reranker.rerank("warm", p.retriever.retrieve("warm"))
for k in (20, 10):
    ts = []
    for q in qs[:8]:
        docs = p.retriever.vectorstore.similarity_search(q, k=k)
        t = time.time(); p.reranker.rerank(q, docs); ts.append(time.time() - t)
    print(f"rerank {k} docs: {st.median(ts):.2f}s")
