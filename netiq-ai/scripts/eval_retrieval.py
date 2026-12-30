"""Measure retrieval quality: keyword-only vs vector-only vs hybrid, and the relevance gate.

Run from the netiq-ai folder, with Ollama running and the index built (`python -m scripts.ingest_knowledge`):
    python -m scripts.eval_retrieval              # every approved question and its rephrasings
    python -m scripts.eval_retrieval --limit 100  # a random sample

Gold answers come from data/knowledge/netiq_chatbot_knowledge_base.json (document + section per entry).
A hit is a passage from the same document whose section is the gold section or one of its
sub-sections (ingestion stores the heading number of every chunk, so no page ranges are needed).

What the numbers mean, for the first k passages:
    hit@k        the questions with at least one right passage
    precision@k  how many of the k passages are right (the chat sends 5, so with one short gold section it stays low)
    recall@k     how many of the question's gold sections are found
    MRR          how high the first right passage is (1.0 = always first)
"""
from __future__ import annotations

import os

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")  # ChromaDB must not send usage pings from here

import argparse
import json
import random
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB_FILE = ROOT / "data" / "knowledge" / "netiq_chatbot_knowledge_base.json"
TESTSET_FILE = ROOT / "data" / "knowledge" / "kb_testset.jsonl"
UNANSWERABLE_FILE = ROOT / "data" / "knowledge" / "kb_unanswerable.jsonl"  # questions the documents cannot answer

Gold = list[tuple[str, str]]  # (source_file, section number, e.g. "9.10.6")


KS = (1, 3, 5)


def _is_from(metadata: dict, source_file: str, number: str) -> bool:
    section = str(metadata.get("section") or "")
    return metadata.get("source_file") == source_file and (section == number or section.startswith(number + "."))


def first_hit_rank(metadatas: list[dict], gold: Gold) -> int | None:
    return next((rank for rank, m in enumerate(metadatas, start=1) if any(_is_from(m, *g) for g in gold)), None)


def precision_recall(metadatas: list[dict], gold: Gold, k: int) -> tuple[float, float]:
    """precision@k: right passages / k. recall@k: gold sections found in the first k / all gold sections."""
    top, sections = metadatas[:k], set(gold)
    return (sum(any(_is_from(m, *g) for g in sections) for m in top) / k,
            sum(any(_is_from(m, *g) for m in top) for g in sections) / len(sections))


def load_cases(aliases: dict[str, str]) -> list[tuple[str, Gold]]:
    from app.knowledge.retrieval.metadata_filter import detect

    cases = []
    for entry in json.loads(KB_FILE.read_text(encoding="utf-8"))["entries"]:
        gold: Gold = []
        for ref in entry.get("source_references") or []:
            source_file = detect(str(ref.get("document", "")), aliases).get("source_file")
            for number in re.findall(r"§\s*(\d+(?:\.\d+)*)", str(ref.get("section", ""))):
                if source_file:
                    gold.append((source_file, number))
        if gold:
            cases += [(q, gold) for q in [entry["question"], *(entry.get("alternate_questions") or [])]]
    return cases


def report(name: str, results: list[tuple[list[dict], Gold]], pool: str) -> None:
    n = len(results)
    ranks = [first_hit_rank(*r) for r in results]
    mrr = sum(1 / r for r in ranks if r) / n
    in_pool = sum(1 for r in ranks if r) / n
    print(f"  {name:<18} MRR {mrr:.3f}   in {pool} {in_pool:6.1%}")
    for k in KS:
        precision, recall = (sum(x) / n for x in zip(*(precision_recall(*r, k) for r in results)))
        hit = sum(1 for r in ranks if r and r <= k) / n
        print(f"      k={k}   hit {hit:6.1%}   precision {precision:6.1%}   recall {recall:6.1%}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=0, help="evaluate a random sample of this many questions")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--quick", action="store_true", help="ranking comparison only; skip the slower full-pipeline run")
    args = parser.parse_args()

    from app.knowledge.retrieval import FOUND, NOT_FOUND, reranker, retrieve
    from app.knowledge.retrieval.bm25_search import index_for
    from app.knowledge.retrieval.rrf import fuse
    from app.knowledge.retrieval.vector_search import query_by_vector, query_text
    from app.knowledge.vector_store import get_knowledge_store
    from src.settings.loader import load_knowledge_config

    cfg = load_knowledge_config()["retrieval"]
    store = get_knowledge_store()
    cases = load_cases(cfg["document_aliases"])
    if args.limit:
        random.Random(args.seed).shuffle(cases)
        cases = cases[: args.limit]
    read_jsonl = lambda path: [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    negatives = ([(r["question"], "out_of_domain") for r in read_jsonl(TESTSET_FILE)
                  if r.get("expected_route") == "OUT_OF_DOMAIN"]
                 + [(r["question"], r["kind"]) for r in read_jsonl(UNANSWERABLE_FILE)])
    unanswerable = [q for q, _ in negatives]

    instruction = cfg["vector"].get("query_instruction") or ""
    print(f"Embedding {len(cases)} answerable + {len(unanswerable)} unanswerable questions ...")
    vectors = store._embed([query_text(q, instruction) for q, _ in cases])
    neg_vectors = store._embed([query_text(q, instruction) for q in unanswerable])
    index = index_for(store, cfg["bm25"]["k1"], cfg["bm25"]["b"])
    fusion = cfg["fusion"]
    rcfg = cfg.get("reranker") or {}
    scorer = (reranker.load(str(ROOT / rcfg["model_file"]), str(ROOT / rcfg["tokenizer_file"]),
                            int(rcfg.get("max_length", 512))) if rcfg.get("enabled") else None)

    ranked: dict[str, list[tuple[list[dict], Gold]]] = {name: [] for name in
        ("keyword (BM25)", "vector", "hybrid (RRF)", *(["hybrid + reranker"] if scorer else []))}
    top1_answerable = []
    for (question, gold), vector in zip(cases, vectors):
        keyword = index.search(question, 20)
        semantic = query_by_vector(store.collection, vector, 20)
        hybrid = fuse(keyword[: cfg["bm25"]["top_n"]], semantic[: cfg["vector"]["top_n"]],
                      fusion["rrf_k"], fusion["candidates"])
        top1_answerable.append(semantic[0].score)
        for name, items in (("keyword (BM25)", keyword), ("vector", semantic), ("hybrid (RRF)", hybrid)):
            ranked[name].append(([c.metadata for c in items], gold))
        if scorer:
            reranked = reranker.rerank(question, hybrid, scorer, int(rcfg.get("top_n", 20)))
            ranked["hybrid + reranker"].append(([p.metadata for p in reranked], gold))
    top1_unanswerable = [query_by_vector(store.collection, v, 1)[0].score for v in neg_vectors]

    found, final, latency, rejected = 0, [], [], 0
    for question, gold in ([] if args.quick else cases):
        t = time.perf_counter()
        result = retrieve(question, store=store, config=cfg)
        latency.append((time.perf_counter() - t) * 1000)
        found += result.status == FOUND
        final.append(([p.metadata for p in result.passages], gold))
    if not args.quick:
        rejected = sum(retrieve(q, store=store, config=cfg).status == NOT_FOUND for q in unanswerable)

    quantiles = lambda xs: statistics.quantiles(xs, n=20) if len(xs) > 1 else xs * 19
    print(f"\nRanking quality before the gate ({len(cases)} questions; hybrid uses "
          f"BM25 top {cfg['bm25']['top_n']} + vector top {cfg['vector']['top_n']}):")
    for name, results in ranked.items():
        report(name, results, "candidates" if "hybrid" in name else "top 20")
    if not args.quick:
        print(f"\nFull pipeline (gate max_distance {cfg['validation']['max_distance']}, final top {cfg['final_top_k']}):")
        report("returned passages", final, "result")
        print(f"  answerable marked FOUND      {found}/{len(cases)} = {found / len(cases):.1%}")
        print(f"  unanswerable marked NOT_FOUND {rejected}/{len(unanswerable)}")
        q = quantiles(latency)
        print(f"  latency per question         p50 {q[9]:.0f} ms   p95 {q[18]:.0f} ms")
    a, u = quantiles(top1_answerable), sorted(top1_unanswerable)
    print("\nTop-1 cosine distance (to tune max_distance):")
    print(f"  answerable    p5 {a[0]:.3f}   median {a[9]:.3f}   p95 {a[18]:.3f}")
    print(f"  unanswerable  min {u[0]:.3f}   median {statistics.median(u):.3f}   max {u[-1]:.3f}")
    near = [d for d, (_, kind) in zip(top1_unanswerable, negatives) if kind == "near_domain"]
    print("  max_distance   answerable kept   unanswerable rejected   of which telecom-near rejected")
    for limit in (0.35, 0.38, 0.40, 0.42, 0.45, 0.50, 0.60, 0.80):
        kept = sum(d <= limit for d in top1_answerable) / len(top1_answerable)
        print(f"  {limit:<14.2f} {kept:>15.1%}   {sum(d > limit for d in u):>12}/{len(u)}"
              f"   {sum(d > limit for d in near):>18}/{len(near)}")


if __name__ == "__main__":
    main()
