"""The stitching logic of 21 Dec 2026 in the knowledge index: one file, no old rules next to it, and every question finds it."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app.knowledge import vector_store
from app.knowledge.markdown_sections import iter_sections
from app.llms.knowledge_agent import KnowledgeAgent, KnowledgeDocument
from app.llms.llm_client import default_llm_client
from app.orchestrator import stitching_page
from app.orchestrator.chat_service import _asks_column_names, _strip_document_references

STITCHING = "NETIQ_Service_Stitching_Knowledge_Base.md"
FOLDER = Path("data/knowledge")


def _documents() -> list[str]:
    return yaml.safe_load(Path("configs/models.yaml").read_text(encoding="utf-8"))["models"]["knowledge_index"]["documents"]


def _pins() -> list[dict]:
    return yaml.safe_load(Path("configs/knowledge.yaml").read_text(encoding="utf-8"))["knowledge"]["retrieval"]["pinned_sections"]


def test_the_stitching_logic_is_indexed_from_one_file_only():
    """The Solution Document had the rules of 29 Sep: "MPLANE is ignored", 50 points for the AGW, UBR without a VLAN check."""
    assert STITCHING in _documents()
    others = "\n".join((FOLDER / d).read_text(encoding="utf-8") for d in _documents() if d != STITCHING)
    for old in ("9.10.6.5", "MPLANE is ignored", "no VLAN check", "AGW (L2 + L3)", "Port Type** is not a separate column"):
        assert old not in others, old


def test_the_new_rules_are_in_the_file():
    text = (FOLDER / STITCHING).read_text(encoding="utf-8")
    for fact in ("RAN Cascade Report", "EMS/NMS", "|RAN → UBR|Parent UBR node found|10|", "|L3 direct from RAN, no L2|Gateway IP and VLAN|75|",
                 "L2_ME_Label", "19 error categories", "PROXIMITY_100M", "10KM radius"):
        assert fact in text, fact
    listed = re.findall(r"^- ([A-Z0-9_]{8,}):", text, re.M)
    explained = re.findall(r"^## 16\.\d+ ([A-Z0-9_]+)$", text, re.M)
    assert len(listed) == 19 and set(listed) <= set(explained)
    assert not re.search(r"\bSME\b|\bNexus\b|§|\bsection \d", text, re.I)  # users can't open the document


def test_stitched_till_l2_has_its_score_where_it_is_explained():
    """29 Dec: the passage named no score, so the model took Partial's 70 to 79; Suggested services (30 to 69) count too."""
    sections = {s.number: s.text for s in iter_sections((FOLDER / STITCHING).read_text(encoding="utf-8"))}
    for number in ("17.37", "12.2"):
        assert re.search(r"Stitched till L2.*Partial or Suggested service.*30 to 79", sections[number], re.S), number


def test_every_section_sent_for_a_kind_of_question_exists():
    for pin in _pins():
        numbers = {s.number for s in iter_sections((FOLDER / pin["source_file"]).read_text(encoding="utf-8"))}
        assert pin["section"] in numbers, pin


@pytest.fixture
def store(tmp_path, monkeypatch):
    doc = tmp_path / "guide.md"
    doc.write_text("## 1.1 Kept\n\nThis stays.\n\n## 1.2 Old rule\n\nMPLANE is ignored.\n", encoding="utf-8")
    monkeypatch.setattr(vector_store, "_paths", lambda: (tmp_path / "db", [doc]))
    store = vector_store.OfflineKnowledgeStore()
    store.sent = []

    def embed(texts):
        store.sent += texts
        return [[float(len(t)), 1.0] for t in texts]
    monkeypatch.setattr(store, "_embed", embed)
    return store, doc


def test_a_changed_document_replaces_its_old_passages_and_embeds_only_the_new_ones(store):
    """Without --force the removed rules stayed in the index, and every run embedded all passages again."""
    store, doc = store
    store.ingest()
    assert len(store.sent) == 2
    store.sent.clear()
    doc.write_text("## 1.1 Kept\n\nThis stays.\n\n## 1.2 New rule\n\nMPLANE ends at the EMS.\n", encoding="utf-8")
    result = store.ingest()
    texts = store.collection.get(include=["documents"])["documents"]
    assert len(store.sent) == 1 and "EMS" in store.sent[0]
    assert len(texts) == 2 == result["vectors_stored"] and not any("ignored" in t for t in texts)
    store.sent.clear()
    store.ingest()
    assert store.sent == []
    store.ingest(force=True)
    assert len(store.sent) == 2


@pytest.mark.parametrize("first, listed", [(f"{STITCHING} §1.2", True), ("NETIQ_User_Manual_Knowledge_Base.md §4.2", False)])
@pytest.mark.anyio
async def test_a_stitching_question_may_get_every_step(monkeypatch, first, listed):
    """55 words were too few for "all the steps" or "the points"; other questions keep the short answer."""
    asked = []

    async def answer(**kwargs):
        asked.append(kwargs["system_prompt"])
        return SimpleNamespace(response_text="1. RAN service. 2. Parent node.")
    monkeypatch.setattr(default_llm_client, "generate_completion", answer)
    docs = [KnowledgeDocument(doc_id=d, title=d, content="Steps.") for d in (first, "NETIQ_Solution_Document_Knowledge_Base.md §9")]
    await KnowledgeAgent().answer_question("What are the steps?", documents=docs)
    assert ("every step or item" in asked[0]) is listed and "under 55 words" in asked[0]


@pytest.mark.parametrize("written, shown", [
    ("The steps are:\n1. RAN service.\n2. Parent node.\n3. Hop chain.", "The steps are:\n1. RAN service.\n2. Parent node.\n3. Hop chain."),
    ("The threshold is 70%. Reason: Evidence explicitly states \"70%\".", "The threshold is 70%."),
    ("CoLoco_AP is an Access POP. Reason: Defined in 17.8 and 11.4.", "CoLoco_AP is an Access POP."),
    ("Check the MW Link Report. Reason:.", "Check the MW Link Report."),
    ("1. NO L2\n2. VLAN MISMATCH\n\nReason: These are explicitly listed as gap types.", "1. NO L2\n2. VLAN MISMATCH"),
    ("MPLANE ends at the EMS/NMS. This is stated in Section 17.22, and 6.2.", "MPLANE ends at the EMS/NMS."),
    ("The path is dropped. Reason: the VLAN is not on the MW port.", "The path is dropped. Reason: the VLAN is not on the MW port."),
    ("1. MW node\n2. UBR node\n\nReason: The order is described in Section 3.1, nearest first.", "1. MW node\n2. UBR node"),
    ("Core comes last.\n\n(Answer based on evidence; no GPS changes.)", "Core comes last."),
    ("Stitching runs in cycles. The exact time is not specified in the evidence.", "Stitching runs in cycles. The exact time is not specified."),
    ("Free inventory is an MW node with a free port. This is defined by the IF frequency.",
     "Free inventory is an MW node with a free port. This is defined by the IF frequency."),
])
def test_the_answer_keeps_its_list_and_never_talks_about_its_source(written, shown):
    assert _strip_document_references(written, []) == shown


@pytest.mark.parametrize("question", [
    "stitching ke saare steps batao", "Which reports are used as input for stitching?", "Which reports feed stitching?", "List the stitching flags",
    "Who changed the confidence score method in stitching?", "Which service type is used for 4G control plane?", "Score bands for stitching",
    "Some VLANs are missing on Wireline but all are on MW, which one is chosen?", "No VLAN on MW and Wireline, what does stitching do?",
    "If another IP of the same service is on an AGW, is that AGW used?", "Which core node is used for 5G control plane?",
    "4G user plane ka core node kaunsa hai", "How many points for a 100% VLAN match?", "Show an example of a stitched path",
    "What is the target for stitching coverage?", "How are UP, CP and MP planes defined?", "Service entity in stitching",
    "Why does a RAN node get only one parent transmission connection?", "Wireline vs MW decision", "Default interface for UBR link", "FTTH hop chain",
    "100 metre proximity rule", "NO_TX_NODE cause", "Which port types are preferred when connecting MW to Wireline?", "Port priority SFP FETH GETH ETH",
    "Which port is chosen for MW to wireline?", "AGW to Core connection", "RAN to MW internal link", "AI audit feedback loop", "AI audit gap types",
    "Placeholder nodes in stitching", "Fix partial stitching", "Will AI suggestions change my inventory?", "how many error categories are there in stitching",
    "stitching ka flow batao", "which links are created first, internal or external", "MW aur UBR dono ho to kaunsa choose hoga",
    "which remark is shown when frequency does not match", "what is planned vs configured used for in stitching", "is stitching done by AI",
    "GATEWAY_IP_NOT_FOUND_IN_WIRELINE kyu aata hai", "which IP is used for 4G user plane core", "L2_LOC_CODE kahan se aata hai",
    "6 km ke andar kuch nahi mila to kya hoga", "which KPI measures VLAN matching", "what is the alert limit for stitch coverage",
    "example of end to end path from RAN to core", "which team owns the stitching module",
    "What if all RAN VLANs are on both Wireline and MW?", "What happens if the RAN node is standalone in the cascade report?",
    "Is there an API for stitching results?", "agar MW node nahi hai to kya hota hai", "Difference between MW, UBR and FTTH checks in stitching",
    "Parent uniqueness rule", "UBR parent rule", "Can the 70 percent threshold be changed?", "Scenario table for connection hierarchy", "Explain probability match",
    "Default cloud connection penalty", "Default latitude longitude sheet", "FREE_INVENTORY_FOUND flag", "NO_TX_NODE",
    "What confidence is given to free inventory with a planning link?", "Planning inventory mismatch remark", "What gives 95 points?",
    "Score breakdown by segment", "AI suggestion confidence levels",
])
def test_a_question_about_the_logic_goes_to_the_documents(question):
    """28 Dec: "core node", "port", "VLAN" and "input" were taken for a report, so 40 of 312 such questions got a table."""
    assert stitching_page.asks_logic(question)


@pytest.mark.parametrize("question", [
    "how many sites are stitched in Gujarat", "stitching status circle wise", "unstitched sites in Punjab", "show partial sites", "why is BR0456 not stitched",
    "stitching errors in BR", "services with NO_TX_NODE flag", "list of services with MISSING_AGW", "show stitching flags of Bihar", "how many VLAN_MISMATCH",
    "average stitching confidence", "stitching report dikhao", "show core nodes", "MW ports in Bihar", "how many AGW are there", "stitching summary",
    "stitching trend of last 3 months", "port utilization in Kerala", "4G control plane services", "how many user plane services are stitched",
    "count of stitched sites", "show internal links", "stitching KPIs", "MW links in Bihar", "sites with confidence below 80 in stitching",
    "show MW and UBR nodes", "how many MW and UBR links", "user plane core nodes in Gujarat", "remarks of unstitched sites in Bihar", "L2_LOC_CODE is empty",
    "internal links and external links in Bihar", "stitching VLAN mismatch list",
    "MW and UBR nodes which are down", "stitching records limit 10", "stitching report flag is VLAN_MISMATCH", "stitching sites changed today", "RAN cascade report of Bihar", "free inventory in Bihar", "free inventory list", "inventory mismatch in Kerala", "standalone RAN nodes",
])
def test_a_question_for_numbers_or_records_stays_with_the_reports(question):
    assert not stitching_page.asks_logic(question)


@pytest.mark.parametrize("question, asks", [
    ("Stitching report columns", True), ("planned vs configured report fields?", True),
    ("stitching report columns circle and status only", False), ("stitching report of Bihar", False),
])
def test_report_columns_at_the_end_asks_for_the_column_names(question, asks):
    """29 Dec: "Stitching report columns" gave the records."""
    assert _asks_column_names(question) is asks
