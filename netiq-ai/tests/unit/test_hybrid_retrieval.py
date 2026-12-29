"""Hybrid retrieval: tokenizer, BM25, fusion, filters, relevance gate and the full pipeline."""
from app.knowledge.retrieval.bm25_search import BM25Index, tokenize

UM = "NETIQ_User_Manual_Avendum_v3.5_04-10-2026.pdf"
SD = "NETIQ_Solution_Document_v3.3_04-10-2026.pdf"


def meta(source_file=UM, page=1, chunk=1, **extra):
    return {"source_file": source_file, "document_title": source_file[:-4].replace("_", " "),
            "page": page, "chunk": chunk, "doc_type": "NETIQ_OFFICIAL_DOCUMENTATION",
            "source_path": f"data/knowledge/{source_file}", **extra}


# --- tokenizer -------------------------------------------------------------------------

def test_tokenizer_keeps_codes_whole_and_also_indexes_their_parts():
    tokens = tokenize("Check SOP-RAN-402 in section 9.10.6 for 4G MW/UBR links.")
    for expected in ("sop-ran-402", "sop", "ran", "402", "9.10.6", "4g", "mw/ubr", "mw", "ubr", "links"):
        assert expected in tokens
    assert "in" not in tokens and "for" not in tokens


def test_tokenizer_drops_hinglish_fillers():
    assert tokenize("RSL kya hai") == ["rsl"]


# --- BM25 ------------------------------------------------------------------------------

CORPUS = [
    ("c1", "RSL threshold classifies degraded microwave links", meta(page=10)),
    ("c2", "Login with your NETIQ user name and password", meta(page=3)),
    ("c3", "Microwave link inventory and RSL values per hop", meta(page=11)),
]


def test_bm25_puts_the_chunk_matching_more_query_words_first():
    hits = BM25Index(CORPUS).search("RSL threshold", top_n=10)
    assert [h.chunk_id for h in hits] == ["c1", "c3"]
    assert [h.rank for h in hits] == [1, 2]
    assert hits[0].score > hits[1].score > 0


def test_bm25_returns_nothing_when_no_query_word_is_in_any_chunk():
    assert BM25Index(CORPUS).search("cricket score today", top_n=10) == []


def test_bm25_prefers_the_shorter_chunk_when_both_contain_the_word_once():
    chunks = [("long", "alarm " + "filler words here " * 20, meta()),
              ("short", "alarm summary", meta())]
    hits = BM25Index(chunks).search("alarm", top_n=10)
    assert [h.chunk_id for h in hits] == ["short", "long"]


def test_bm25_filter_keeps_only_the_named_document():
    chunks = [("um", "RSL threshold", meta(UM)), ("sd", "RSL threshold", meta(SD))]
    hits = BM25Index(chunks).search("RSL", top_n=10, filters={"source_file": SD})
    assert [h.chunk_id for h in hits] == ["sd"]


def test_bm25_returns_at_most_top_n():
    assert len(BM25Index(CORPUS).search("RSL microwave links", top_n=1)) == 1


# --- RRF fusion and deduplication -----------------------------------------------------

from app.knowledge.retrieval.deduplication import dedupe
from app.knowledge.retrieval.rrf import fuse
from app.knowledge.retrieval.schemas import Candidate, Passage


def cand(chunk_id, rank, score, text=None):
    return Candidate(chunk_id=chunk_id, text=text or f"text {chunk_id}", metadata=meta(), rank=rank, score=score)


def test_rrf_puts_a_chunk_found_by_both_searches_first():
    bm25 = [cand("A", 1, 7.5), cand("B", 2, 3.0)]
    vector = [cand("C", 1, 0.20), cand("A", 2, 0.30)]
    fused = fuse(bm25, vector, k=60, limit=20)
    assert [p.chunk_id for p in fused] == ["A", "C", "B"]
    top = fused[0]
    assert abs(top.rrf_score - (1 / 61 + 1 / 62)) < 1e-12
    assert (top.bm25_rank, top.bm25_score, top.vector_rank, top.vector_distance) == (1, 7.5, 2, 0.30)
    assert fused[2].vector_rank is None and fused[2].vector_distance is None


def test_rrf_keeps_only_the_candidate_limit():
    bm25 = [cand(c, r, 1.0) for r, c in enumerate("ABCD", start=1)]
    assert [p.chunk_id for p in fuse(bm25, [], k=60, limit=2)] == ["A", "B"]


def test_dedupe_drops_a_later_chunk_with_the_same_text():
    passages = [Passage("p1", "RSL  Threshold.", meta(), 0.03),
                Passage("p2", "rsl threshold.", meta(), 0.02),
                Passage("p3", "Login steps", meta(), 0.01)]
    assert [p.chunk_id for p in dedupe(passages)] == ["p1", "p3"]


# --- metadata filters ------------------------------------------------------------------

from app.knowledge.retrieval.metadata_filter import detect, to_chroma_where

ALIASES = {"user manual": UM, "solution document": SD}


def test_an_explicit_document_name_in_the_question_becomes_a_filter():
    assert detect("What does the User Manual say about login?", ALIASES) == {"source_file": UM}


def test_no_filter_when_no_document_or_both_documents_are_named():
    assert detect("how do I log in", ALIASES) == {}
    assert detect("compare the user manual and the solution document", ALIASES) == {}


def test_filters_become_a_chroma_where_clause():
    assert to_chroma_where({}) is None
    assert to_chroma_where({"source_file": UM}) == {"source_file": UM}
    assert to_chroma_where({"source_file": UM, "page": 4}) == {"$and": [{"source_file": UM}, {"page": 4}]}


# --- relevance gate --------------------------------------------------------------------

from app.knowledge.retrieval.retrieval_validation import validate
from app.knowledge.retrieval.schemas import FOUND, NOT_FOUND, RETRIEVAL_ERROR


def passage(chunk_id, distance=None, bm25=None):
    return Passage(chunk_id, f"text {chunk_id}", meta(), 0.01, bm25_score=bm25, vector_distance=distance)


def test_gate_keeps_only_passages_within_the_max_distance():
    status, kept = validate([passage("near", 0.30), passage("far", 0.90), passage("unknown")],
                            bm25_ok=True, vector_ok=True, max_distance=0.8, bm25_min_score=0.0)
    assert status == FOUND and [p.chunk_id for p in kept] == ["near"]


def test_gate_judges_the_question_by_its_closest_passage_and_keeps_others_up_to_the_passage_limit():
    near, mid, far = passage("near", 0.40), passage("mid", 0.55), passage("far", 0.70)
    status, kept = validate([mid, near, far], bm25_ok=True, vector_ok=True, max_distance=0.42,
                            bm25_min_score=0.0, max_passage_distance=0.60)
    assert status == FOUND and [p.chunk_id for p in kept] == ["mid", "near"]  # reranker order kept
    assert validate([mid], bm25_ok=True, vector_ok=True, max_distance=0.42, bm25_min_score=0.0,
                    max_passage_distance=0.60) == (NOT_FOUND, [])  # nothing close enough: still unanswerable


def test_gate_says_not_found_when_every_passage_is_too_far_or_there_are_none():
    for passages in ([passage("far", 0.95)], []):
        status, kept = validate(passages, bm25_ok=True, vector_ok=True, max_distance=0.8, bm25_min_score=0.0)
        assert (status, kept) == (NOT_FOUND, [])


def test_gate_reports_a_retrieval_error_not_not_found_when_both_searches_failed():
    status, kept = validate([], bm25_ok=False, vector_ok=False, max_distance=0.8, bm25_min_score=0.0)
    assert (status, kept) == (RETRIEVAL_ERROR, [])


def test_gate_uses_bm25_scores_when_vector_search_is_down():
    status, kept = validate([passage("kw", bm25=2.4), passage("none")],
                            bm25_ok=True, vector_ok=False, max_distance=0.8, bm25_min_score=0.0)
    assert status == FOUND and [p.chunk_id for p in kept] == ["kw"]


# --- source references -----------------------------------------------------------------

from app.knowledge.retrieval.source_references import attach_sources


def test_sources_are_copied_from_ingestion_metadata():
    [p] = attach_sources([Passage("id1", "text", meta(UM, page=41, chunk=2), 0.01)])
    s = p.source
    assert (s.chunk_id, s.document_name, s.source_file, s.page, s.section) == (
        "id1", "NETIQ User Manual Avendum v3.5 04-10-2026", UM, 41, None)


def test_section_is_included_once_ingestion_provides_it():
    [p] = attach_sources([Passage("id1", "text", meta(UM, page=41, section="4.1.2.2", section_title="How to use it"), 0.01)])
    assert (p.source.section, p.source.section_title) == ("4.1.2.2", "How to use it")


def test_a_passage_without_a_file_or_without_page_and_section_is_dropped_not_guessed():
    no_page = {k: v for k, v in meta().items() if k != "page"}
    no_file = {k: v for k, v in meta().items() if k != "source_file"}
    kept = attach_sources([Passage("a", "t", no_page, 0.02), Passage("b", "t", no_file, 0.01),
                           Passage("c", "t", meta(), 0.005)])
    assert [p.chunk_id for p in kept] == ["c"]


def test_a_markdown_passage_is_sourced_by_section_without_a_page():
    md = {k: v for k, v in meta().items() if k != "page"}
    [p] = attach_sources([Passage("m", "t", {**md, "section": "9.10.6.4", "section_title": "MW Node Identification"}, 0.01)])
    assert (p.source.page, p.source.section, p.source.section_title) == (None, "9.10.6.4", "MW Node Identification")


# --- full pipeline over a real in-memory ChromaDB (only the Ollama call is replaced) ----

import logging
import uuid

import chromadb
import httpx
import pytest
from chromadb.config import Settings

from app.knowledge.retrieval import bm25_search, retrieval_pipeline
from app.knowledge.retrieval.retrieval_pipeline import retrieve

AXES = ("rsl", "login", "alarm")


def fake_embed(texts):
    """One axis per topic word; text with none of them points along a fourth 'other' axis."""
    vectors = []
    for text in texts:
        v = [1.0 if word in text.lower() else 0.0 for word in AXES]
        vectors.append(v + [0.0] if any(v) else [0.0, 0.0, 0.0, 1.0])
    return vectors


def ollama_down(texts):
    raise httpx.ConnectError("connection refused")


class StoreForTests:
    """Same two attributes the retrieval code uses on OfflineKnowledgeStore."""

    def __init__(self, collection, embed):
        self.collection = collection
        self._embed = embed


CHUNKS = [
    ("um-rsl", "RSL threshold classifies degraded microwave links", meta(UM, page=10)),
    ("um-login", "Login with your NETIQ user name and password", meta(UM, page=3)),
    ("sd-rsl", "Microwave RSL values are checked per hop", meta(SD, page=40)),
    ("sd-alarm", "Alarm summary shows active alarms", meta(SD, page=50)),
]

CONFIG = {
    "bm25": {"k1": 1.5, "b": 0.75, "top_n": 10},
    "vector": {"top_n": 5, "query_instruction": ""},
    "fusion": {"rrf_k": 60, "candidates": 20},
    "final_top_k": 5,
    "validation": {"max_distance": 0.8, "bm25_min_score": 0.0},
    "degraded_modes": {"allow_bm25_only": True, "allow_vector_only": True},
    "document_aliases": {"user manual": UM, "solution document": SD},
}


@pytest.fixture
def collection():
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    name = f"test_{uuid.uuid4().hex[:12]}"
    col = client.create_collection(name, metadata={"hnsw:space": "cosine"})
    col.add(ids=[c[0] for c in CHUNKS], documents=[c[1] for c in CHUNKS],
            metadatas=[c[2] for c in CHUNKS], embeddings=fake_embed([c[1] for c in CHUNKS]))
    yield col
    client.delete_collection(name)


def test_hybrid_search_returns_the_rsl_chunks_with_their_sources(collection):
    result = retrieve("What is the RSL threshold?", store=StoreForTests(collection, fake_embed), config=CONFIG)
    assert result.status == "FOUND" and result.degraded is None
    assert [p.chunk_id for p in result.passages] == ["um-rsl", "sd-rsl"]
    assert [(s.source_file, s.page) for s in result.sources] == [(UM, 10), (SD, 40)]


def test_an_unrelated_question_is_not_found(collection):
    result = retrieve("Who won the cricket match today?", store=StoreForTests(collection, fake_embed), config=CONFIG)
    assert (result.status, result.passages) == ("NOT_FOUND", [])


def test_naming_a_document_limits_both_searches_to_it(collection):
    result = retrieve("RSL in the solution document", store=StoreForTests(collection, fake_embed), config=CONFIG)
    assert result.filters == {"source_file": SD}
    assert [p.chunk_id for p in result.passages] == ["sd-rsl"]


def test_a_keyword_only_hit_still_gets_its_own_vector_distance(collection):
    config = {**CONFIG, "vector": {"top_n": 1, "query_instruction": ""}}
    result = retrieve("RSL threshold", store=StoreForTests(collection, fake_embed), config=config)
    assert sorted(p.chunk_id for p in result.passages) == ["sd-rsl", "um-rsl"]
    assert all(p.vector_distance is not None and p.vector_distance < 0.01 for p in result.passages)


def test_final_top_k_caps_the_passages(collection):
    result = retrieve("RSL threshold", store=StoreForTests(collection, fake_embed), config=CONFIG, top_k=1)
    assert [p.chunk_id for p in result.passages] == ["um-rsl"]


def test_ollama_down_falls_back_to_keyword_search(collection):
    result = retrieve("RSL threshold", store=StoreForTests(collection, ollama_down), config=CONFIG)
    assert (result.status, result.degraded) == ("FOUND", "bm25_only")
    assert [p.chunk_id for p in result.passages] == ["um-rsl", "sd-rsl"]


def test_ollama_down_is_a_retrieval_error_when_keyword_only_mode_is_off(collection):
    config = {**CONFIG, "degraded_modes": {"allow_bm25_only": False, "allow_vector_only": True}}
    result = retrieve("RSL threshold", store=StoreForTests(collection, ollama_down), config=config)
    assert (result.status, result.error, result.passages) == ("RETRIEVAL_ERROR", "vector_search_failed", [])


def test_a_missing_index_is_a_retrieval_error_not_not_found(monkeypatch):
    def no_index():
        raise FileNotFoundError("data/chromadb missing")
    monkeypatch.setattr(retrieval_pipeline, "get_knowledge_store", no_index)
    result = retrieve("RSL threshold", config=CONFIG)
    assert (result.status, result.error) == ("RETRIEVAL_ERROR", "index_unavailable")


def test_the_top_passage_brings_the_next_chunks_of_its_own_section():
    """The answer table sits in chunk 2 of the section, without the question's words; it must still be sent."""
    section = {"section": "4.1.6", "section_path": "4 Features > 4.1.6 RSL dashboards"}

    def md(chunk, **where):  # markdown chunks have a section and no page
        m = meta(UM, chunk=chunk, **(where or section))
        del m["page"]
        return m
    chunks = [
        ("rsl-1", "RSL dashboards overview", md(1)),
        ("rsl-2", "Degraded Link Audit | Frequency Deviation", md(2)),
        ("rsl-3", "Baseline Parameter Audit | GPS Suggestion", md(3)),
        ("rsl-4", "Figure 70 caption", md(4)),
        ("other-2", "Login screen", md(2, section="3.1", section_path="3 UI > 3.1 Login")),
    ]
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    col = client.create_collection(f"test_{uuid.uuid4().hex[:12]}", metadata={"hnsw:space": "cosine"})
    col.add(ids=[c[0] for c in chunks], documents=[c[1] for c in chunks], metadatas=[c[2] for c in chunks],
            embeddings=fake_embed([c[1] for c in chunks]))
    store = StoreForTests(col, fake_embed)
    config = {**CONFIG, "next_chunks": 2, "next_chunks_for_top": 1}
    result = retrieve("RSL dashboards overview", store=store, config=config, top_k=1)
    assert [p.chunk_id for p in result.passages] == ["rsl-1", "rsl-2", "rsl-3"]  # chunk 4 is past the limit
    assert all(p.source is not None for p in result.passages)
    assert [p.chunk_id for p in retrieve("RSL dashboards overview", store=store, config=CONFIG, top_k=1).passages] == ["rsl-1"]
    client.delete_collection(col.name)


def test_a_question_assuming_netiq_changes_the_network_still_gets_the_out_of_scope_section():
    """No passage is close to it (gate says NOT_FOUND), but the pinned section corrects its premise."""
    chunks = [
        ("rsl", "RSL threshold classifies degraded microwave links", meta(SD, page=10)),
        ("scope", "Out of scope: alarm actions; writing configuration back to the network",
         meta(SD, page=12, section="3.2")),
    ]
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    col = client.create_collection(f"test_{uuid.uuid4().hex[:12]}", metadata={"hnsw:space": "cosine"})
    col.add(ids=[c[0] for c in chunks], documents=[c[1] for c in chunks], metadatas=[c[2] for c in chunks],
            embeddings=fake_embed([c[1] for c in chunks]))
    store = StoreForTests(col, fake_embed)
    config = {**CONFIG, "pinned_sections": [
        {"source_file": SD, "section": "3.2", "when_question_matches": [r"\bpush(es|ed|ing)?\b"]}]}
    question = "Why does NETIQ push corrected PCI values?"
    assert retrieve(question, store=store, config=CONFIG).status == "NOT_FOUND"
    result = retrieve(question, store=store, config=config)
    assert (result.status, [p.chunk_id for p in result.passages]) == ("FOUND", ["scope"])
    assert result.passages[0].source is not None
    assert retrieve("Who won the cricket match today?", store=store, config=config).status == "NOT_FOUND"
    client.delete_collection(col.name)


@pytest.mark.parametrize("question, section", [
    ("what are all the steps of the stitching logic", "1.2"), ("how does stitching work", "1.2"),
    ("when is a service called partial in stitching", "12.2"), ("what does suggested mean in stitching", "12.2"),
    ("how does NETIQ associate the Core node", "6.1"), ("MW aur UBR dono ho to kaunsa choose hoga", "3.1"), ("what is the maximum VLAN ID", None),
])
def test_stitching_questions_get_the_steps_and_the_score_ranges(question, section):
    """24 Dec: only the last step came back, and Partial was said to be "below 80%" instead of 70 to 79."""
    import re
    from pathlib import Path

    import yaml
    rules = yaml.safe_load(Path("configs/knowledge.yaml").read_text(encoding="utf-8"))["knowledge"]["retrieval"]["pinned_sections"]
    sent = [r["section"] for r in rules if re.search("|".join(r["when_question_matches"]), question, re.I)]
    assert section in sent if section else not sent
    text = Path("data/knowledge/NETIQ_Service_Stitching_Knowledge_Base.md").read_text(encoding="utf-8")
    steps = text[text.index("\n## 1.2 "):text.index("\n## 1.3 ")]
    assert all(f"Step {n} " in steps for n in range(1, 6)) and "|PARTIAL|70 to 79|" in text[text.index("\n## 12.2 "):text.index("\n## 12.3 ")]


def test_a_question_in_the_words_of_one_topic_may_have_its_closest_passage_further_away(collection):
    """28 Dec: "Same-Service / Alternate IP validation (Case D)?" was refused although its section was found first."""
    store = StoreForTests(collection, fake_embed)
    strict = {**CONFIG, "validation": {"max_distance": 0.2, "bm25_min_score": 0.0}}
    looser = {**strict, "validation": {**strict["validation"], "max_distance_for": [
        {"when_question_matches": [r"\brsl\b"], "max_distance": 0.6}]}}
    question = "RSL dashboards of a login"
    assert retrieve(question, store=store, config=strict).status == "NOT_FOUND"
    assert retrieve(question, store=store, config=looser).status == "FOUND"
    assert retrieve("RSLs and dashboards of a login", store=store, config=looser).status == "NOT_FOUND"


@pytest.mark.parametrize("question", [
    "What is Same-Service / Alternate IP validation (Case D)?", "stiching kaise kaam karta hai", "CoLoco_AP kya hai", "what is Default_AGW",
    "MISSING_TX_HOP matlab", "how is the AGW found", "what is a hop chain", "Key ID logic", "TXN Link ID format",
    "what is XPIC", "what is S1-U", "what is N3 interface used for", "where does OAM traffic end", "what is a service entity", "why is my path stopped at L2", "Explain probability match", "Parent uniqueness rule",
    "proximity search kya hai", "AI suggestion confidence levels"])
def test_the_stitching_words_are_known_and_no_unanswerable_question_has_one(question):
    import json
    import re
    from pathlib import Path

    import yaml
    rules = yaml.safe_load(Path("configs/knowledge.yaml").read_text(encoding="utf-8"))["knowledge"]["retrieval"]["validation"]["max_distance_for"]
    words = re.compile("|".join(w for r in rules for w in r["when_question_matches"]), re.I)
    assert words.search(question)
    lines = Path("data/knowledge/kb_unanswerable.jsonl").read_text(encoding="utf-8").splitlines()
    assert not [q for q in (json.loads(x)["question"] for x in lines if x.strip()) if words.search(q)]


def test_an_empty_question_searches_nothing(collection):
    calls = []
    result = retrieve("   ", store=StoreForTests(collection, lambda texts: calls.append(texts)), config=CONFIG)
    assert (result.status, result.error, calls) == ("NOT_FOUND", "empty_query", [])


def test_the_keyword_index_picks_up_new_chunks(collection):
    store = StoreForTests(collection, fake_embed)
    assert bm25_search.index_for(store).search("vlan", top_n=5) == []
    collection.add(ids=["um-vlan"], documents=["VLAN probability match"], metadatas=[meta(UM, page=35)],
                   embeddings=fake_embed(["VLAN probability match"]))
    assert [h.chunk_id for h in bm25_search.index_for(store).search("vlan", top_n=5)] == ["um-vlan"]


def test_the_search_log_line_never_holds_the_question_text(collection, caplog):
    question = "What is the RSL threshold for ACME-SECRET-77?"
    logger = logging.getLogger("app.knowledge.retrieval")
    logger.addHandler(caplog.handler)  # logging.yaml may have turned propagation off for this logger
    try:
        with caplog.at_level(logging.INFO, logger="app.knowledge.retrieval"):
            retrieve(question, store=StoreForTests(collection, fake_embed), config=CONFIG)
    finally:
        logger.removeHandler(caplog.handler)
    records = [r for r in caplog.records if r.getMessage() == "knowledge_search"]
    assert records
    record = records[0]
    assert record.question_chars == len(question) and record.status == "FOUND"
    assert all("ACME-SECRET-77" not in str(v) for v in vars(record).values())


# --- evaluation script helpers ---------------------------------------------------------

from scripts.eval_retrieval import first_hit_rank


def test_first_hit_rank_needs_the_same_document_and_the_gold_section_or_a_sub_section():
    metas = [{"source_file": SD, "section": "4.1"}, {"source_file": UM, "section": "4.1.2"}]
    assert first_hit_rank(metas, [(UM, "4.1")]) == 2          # 4.1.2 is inside 4.1
    assert first_hit_rank(metas, [(UM, "4.2")]) is None
    assert first_hit_rank(metas, [(UM, "4.1.2.1")]) is None   # a parent section is not a hit for its child
    assert first_hit_rank([{"source_file": UM, "section": "4.10"}], [(UM, "4.1")]) is None  # not a prefix match


# --- reranker (cross-encoder) ----------------------------------------------------------

from pathlib import Path

from app.knowledge.retrieval.reranker import OnnxCrossEncoder, rerank

RERANK_ON = {**CONFIG, "reranker": {"enabled": True, "top_n": 20}}


def test_rerank_orders_by_the_scorer_and_keeps_unscored_passages_after():
    scores = {"text a": 0.1, "text b": 2.0}
    out = rerank("q", [passage("a"), passage("b"), passage("c")],
                 lambda query, texts: [scores[t] for t in texts], top_n=2)
    assert [p.chunk_id for p in out] == ["b", "a", "c"]
    assert (out[0].rerank_score, out[2].rerank_score) == (2.0, None)


def test_the_reranker_reorders_the_returned_passages(collection):
    prefer_hops = lambda query, texts: [1.0 if "hop" in t else 0.0 for t in texts]
    result = retrieve("What is the RSL threshold?", store=StoreForTests(collection, fake_embed),
                      config=RERANK_ON, reranker_scorer=prefer_hops)
    assert [p.chunk_id for p in result.passages] == ["sd-rsl", "um-rsl"]


def test_a_failing_reranker_keeps_the_fusion_order(collection):
    def broken(query, texts):
        raise RuntimeError("onnx session failed")
    result = retrieve("What is the RSL threshold?", store=StoreForTests(collection, fake_embed),
                      config=RERANK_ON, reranker_scorer=broken)
    assert result.status == "FOUND" and [p.chunk_id for p in result.passages] == ["um-rsl", "sd-rsl"]


def test_missing_reranker_files_keep_the_fusion_order(collection, tmp_path):
    config = {**CONFIG, "reranker": {"enabled": True, "top_n": 20, "max_length": 512,
                                     "model_file": str(tmp_path / "missing.onnx"),
                                     "tokenizer_file": str(tmp_path / "missing.json")}}
    result = retrieve("What is the RSL threshold?", store=StoreForTests(collection, fake_embed), config=config)
    assert result.status == "FOUND" and [p.chunk_id for p in result.passages] == ["um-rsl", "sd-rsl"]


MODEL_DIR = Path(__file__).resolve().parents[2] / "data" / "models" / "ms-marco-MiniLM-L-6-v2"


@pytest.mark.skipif(not (MODEL_DIR / "onnx" / "model.onnx").is_file(), reason="reranker model not downloaded")
def test_the_onnx_reranker_scores_the_answering_passage_higher():
    model = OnnxCrossEncoder(MODEL_DIR / "onnx" / "model.onnx", MODEL_DIR / "tokenizer.json")
    good, bad = model("When is a microwave link marked as degraded?",
                      ["A microwave link is marked degraded when its RSL stays below the configured threshold.",
                       "Log in with your NETIQ user name and password."])
    assert good > bad


# --- chat integration: _load_knowledge_docs uses the hybrid retrieval ------------------

import app.knowledge.retrieval as retrieval_package
from app.knowledge.retrieval.schemas import RetrievalResult, SourceReference
from app.orchestrator.chat_service import _load_knowledge_docs


def found(*passages):
    return lambda query, top_k=None: RetrievalResult("FOUND", query, passages=list(passages))


def sourced(chunk_id, text, page, section=None, title=None):
    p = Passage(chunk_id, text, meta(SD, page=page), 0.01)
    p.source = SourceReference(chunk_id, "NETIQ Solution Document v3.3 04-10-2026", SD, page, section, title)
    return p


def test_chat_gets_passages_with_section_citations_and_one_source_per_section_page(monkeypatch):
    monkeypatch.setattr(retrieval_package, "retrieve", found(
        sourced("a", "MW nodes are matched by VLAN.", 35, "9.10.6.4", "MW Node Identification"),
        sourced("b", "Probability is computed per VLAN.", 35, "9.10.6.4", "MW Node Identification"),
        sourced("c", "Executive summary text.", 9, None, "Executive Summary"),
    ))
    docs = _load_knowledge_docs("How are MW nodes identified?", top_k=5)
    assert [d.doc_id for d in docs] == ["NETIQ Solution Document v3.3 04-10-2026 §9.10.6.4 p.35",
                                         "NETIQ Solution Document v3.3 04-10-2026 p.9"]
    assert docs[0].content == "MW nodes are matched by VLAN.\n\nProbability is computed per VLAN."
    assert docs[0].title == "NETIQ Solution Document v3.3 04-10-2026, §9.10.6.4 MW Node Identification (page 35)"


def test_chat_cites_markdown_passages_by_section_without_a_page(monkeypatch):
    p = Passage("m", "MW nodes are matched by VLAN.", {"source_file": "x.md"}, 0.01)
    p.source = SourceReference("m", "NETIQ Solution Document Knowledge Base", "x.md", None, "9.10.6.4", "MW Node Identification")
    q = Passage("n", "Executive summary text.", {"source_file": "x.md"}, 0.01)
    q.source = SourceReference("n", "NETIQ Solution Document Knowledge Base", "x.md", None, None, "Executive Summary")
    monkeypatch.setattr(retrieval_package, "retrieve", found(p, q))
    docs = _load_knowledge_docs("How are MW nodes identified?", top_k=5)
    assert [d.doc_id for d in docs] == ["NETIQ Solution Document Knowledge Base §9.10.6.4",
                                         "NETIQ Solution Document Knowledge Base Executive Summary"]
    assert docs[0].title == "NETIQ Solution Document Knowledge Base, §9.10.6.4 MW Node Identification"


def test_chat_gets_no_passages_when_retrieval_finds_nothing(monkeypatch):
    monkeypatch.setattr(retrieval_package, "retrieve", lambda query, top_k=None: RetrievalResult("NOT_FOUND", query))
    assert _load_knowledge_docs("How do I bake a cake?", top_k=5) == []


def test_a_retrieval_error_reaches_the_chat_as_an_error_not_as_no_passages(monkeypatch):
    monkeypatch.setattr(retrieval_package, "retrieve",
                        lambda query, top_k=None: RetrievalResult("RETRIEVAL_ERROR", query, error="index_unavailable"))
    with pytest.raises(RuntimeError, match="index_unavailable"):
        _load_knowledge_docs("How are MW nodes identified?", top_k=5)
