"""Retrieval + reranking throughput on the backend's CPU, with no LLM calls.

Run inside the backend container (same models, same Chroma):
    docker cp bench_retrieval.py glycochatbot-backend:/tmp/ && docker exec glycochatbot-backend python /tmp/bench_retrieval.py
Prints one JSON line per thread count: latency per query and queries per second.
"""

import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from rag.pipeline import RAGPipeline

QUERIES = [
    "What is the role of the dolichol phosphate in N-glycan biosynthesis?",
    "How do selectins recognize sialyl Lewis x?",
    "What distinguishes O-GlcNAc from other forms of glycosylation?",
    "Explain the calnexin calreticulin cycle.",
    "How does the mannose 6-phosphate pathway target lysosomal enzymes?",
    "What are the main classes of glycosaminoglycans?",
    "Why is CMP-sialic acid hydroxylase loss important in humans?",
    "What is the difference between glycosyltransferases and glycosidases?",
]


def main():
    pipe = RAGPipeline()

    def one(q):
        start = time.perf_counter()
        query = pipe.query_processor.process(q)
        routed = pipe.catalog.match_query(q) or pipe.catalog.match_query(query)
        candidates = pipe.retriever.retrieve(query, routed_chapters=routed)
        pipe.reranker.rerank(query, candidates, routed_chapters=routed)
        return time.perf_counter() - start

    one(QUERIES[0])  # warm up: load models
    for threads in (1, 2, 4, 8, 16, 32):
        total = max(16, threads * 3)
        qs = [QUERIES[i % len(QUERIES)] for i in range(total)]
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=threads) as ex:
            lat = list(ex.map(one, qs))
        wall = time.perf_counter() - start
        lat.sort()
        print(json.dumps({
            "threads": threads, "queries": total,
            "p50_s": round(statistics.median(lat), 3),
            "p95_s": round(lat[int(0.95 * (len(lat) - 1))], 3),
            "qps": round(total / wall, 2),
        }), flush=True)


if __name__ == "__main__":
    main()
