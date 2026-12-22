import sys, json, time, statistics as st
sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
from rag.pipeline import RAGPipeline
p = RAGPipeline()
seen = []
inv = p.generator._invoke
def rec(m):
    t = time.time(); r = inv(m); seen.append((time.time() - t, r)); return r
p.generator._invoke = rec
for q in [x["question"] for x in json.load(open("/app/evaluation/study_questions.json"))][:6]:
    p.ask(q, routing_text=q)
for secs, r in seen:
    u = r.usage_metadata or {}
    d = (u.get("output_token_details") or {})
    data = json.loads(r.content)
    print(f"{secs:5.1f}s in {u.get('input_tokens')} out {u.get('output_tokens')} reasoning {d.get('reasoning')} | answer {len(data.get('answer','').split())} words, {len(data.get('sources') or [])} sources, json chars {len(r.content)} answer chars {len(data.get('answer',''))}")
