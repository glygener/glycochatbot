import sys, csv, re, time, statistics as st
sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
from sentence_transformers import CrossEncoder
from rag.pipeline import RAGPipeline
from rag.reranker import CHAPTER_BOOST, _diversify, _chapter
p = RAGPipeline()
rows = [r for r in csv.DictReader(open("/app/eval_questions.csv")) if not r["conversation"]]
prepared = []
for r in rows:
    q = p.query_processor.process(r["question"]); routed = p.catalog.match_query(r["question"])
    prepared.append((q, routed, p.retriever.retrieve(q, routed_chapters=routed),
                     {int(x) for x in re.findall(r"\d+", r["expected_chapters"])}))
for name in ("cross-encoder/ms-marco-MiniLM-L-6-v2", "BAAI/bge-reranker-base"):
    model = CrossEncoder(name, max_length=512)
    model.predict([("warm", "up")])
    first = top6 = top12 = 0; secs = []
    for q, routed, docs, exp in prepared:
        t = time.time(); scores = model.predict([(q, d.page_content) for d in docs], show_progress_bar=False); secs.append(time.time() - t)
        scored = sorted(((d, float(s) + (CHAPTER_BOOST if _chapter(d) in routed else 0)) for d, s in zip(docs, scores)), key=lambda x: -x[1])
        ranked = [_chapter(d) for d, _ in _diversify(scored, 12, 6)]
        first += ranked[0] in exp; top6 += bool(exp & set(ranked[:6])); top12 += bool(exp & set(ranked))
    n = len(prepared)
    print(f"{name}: first {first/n:.3f} top6 {top6/n:.3f} top12 {top12/n:.3f} | median {st.median(secs):.2f}s per {st.median(len(x[2]) for x in prepared):.0f} passages", flush=True)
