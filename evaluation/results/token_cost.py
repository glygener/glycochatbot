import sys, json, csv, dataclasses, statistics as st, threading
sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
from concurrent.futures import ThreadPoolExecutor
from rag.pipeline import RAGPipeline
IN, OUT = 0.10, 0.50  # gpt-6-luna list price, $ per 1M tokens
p = RAGPipeline()
base = p.config.llm
graded = [x["question"] for x in json.load(open("/app/evaluation/study_questions.json"))]
broad = [r["question"] for r in csv.DictReader(open("/app/eval_questions.csv")) if not r["conversation"]][::12][:29]
qs = graded + broad
lock = threading.Lock()
for effort in ("medium", "high"):
    object.__setattr__(p.config, "llm", dataclasses.replace(base, reasoning_effort=effort))
    from llm.registry import create_chat_llm
    p.generator.llm = create_chat_llm(p.config.llm); p.generator._json_llm = p.generator._bind_json_mode(p.generator.llm)
    p.generator._planner = None
    usage = []
    def wrap(obj, attr, kind):
        f = getattr(obj, attr)
        def g(m):
            r = f(m)
            u = r.usage_metadata or {}
            with lock: usage.append((kind, u.get("input_tokens", 0), u.get("output_tokens", 0), (u.get("output_token_details") or {}).get("reasoning", 0)))
            return r
        setattr(obj, attr, g)
    wrap(p.generator, "_invoke", "answer")
    planner = p.generator._get_planner(); wrap(planner, "invoke", "planner") if False else None
    orig_get = p.generator._get_planner
    class P:
        def invoke(self, m):
            r = planner.invoke(m); u = r.usage_metadata or {}
            with lock: usage.append(("planner", u.get("input_tokens", 0), u.get("output_tokens", 0), (u.get("output_token_details") or {}).get("reasoning", 0)))
            return r
    p.generator._get_planner = lambda: P()
    with ThreadPoolExecutor(4) as ex: list(ex.map(lambda q: p.ask(q, routing_text=q), qs))
    p.generator._invoke = p.generator.__class__._invoke.__get__(p.generator)
    p.generator._get_planner = orig_get
    n = len(qs)
    def tot(kind=None):
        rows = [u for u in usage if kind is None or u[0] == kind]
        return sum(u[1] for u in rows) / n, sum(u[2] for u in rows) / n, sum(u[3] for u in rows) / n
    for kind in ("answer", "planner", None):
        i, o, r = tot(kind)
        print(f"{effort:6s} {kind or 'total':8s} per question: input {i:.0f} output {o:.0f} (reasoning {r:.0f}) cost/1000 ${(i*IN + o*OUT)/1000:.2f}", flush=True)
