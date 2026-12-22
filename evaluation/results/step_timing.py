import sys, time, json, statistics as st
sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
from rag.pipeline import RAGPipeline
from rag.context_builder import build_context
p = RAGPipeline()
qs = [q["question"] for q in json.load(open("/app/evaluation/study_questions.json"))][:10]
p.reranker.rerank("warm up", p.retriever.retrieve("warm up"))
T = {k: [] for k in ("plan", "main_retrieve", "main_rerank", "sub_retrieve", "sub_rerank", "generate", "n_sub", "pairs")}
for q in qs:
    t = time.time(); subs = p.generator.plan_queries(q); T["plan"].append(time.time() - t)
    query = p.query_processor.process(q); routed = p.catalog.match_query(q)
    t = time.time(); c = p.retriever.retrieve(query, routed_chapters=routed); T["main_retrieve"].append(time.time() - t)
    t = time.time(); ranked = p.reranker.rerank(query, c, routed_chapters=routed); T["main_rerank"].append(time.time() - t)
    pairs = len(c); sr = ss = 0
    for s in subs:
        t = time.time(); f = p.retriever.retrieve(s, routed_chapters=routed); sr += time.time() - t
        t = time.time(); p.reranker.rerank(s, f, routed_chapters=routed); ss += time.time() - t; pairs += len(f)
    T["sub_retrieve"].append(sr); T["sub_rerank"].append(ss); T["n_sub"].append(len(subs)); T["pairs"].append(pairs)
    docs = [d for d, _ in ranked]
    t = time.time(); p.generator.generate(q, build_context(docs, p.catalog)); T["generate"].append(time.time() - t)
for k, v in T.items(): print(f"{k:14s} median {st.median(v):.2f}  mean {st.mean(v):.2f}")
