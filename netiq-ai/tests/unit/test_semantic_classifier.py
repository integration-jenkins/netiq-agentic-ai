"""Unit tests for Phase 6 Structured Semantic Classifier & Provider Extensions."""

from __future__ import annotations

import asyncio
import json
import httpx
import pytest
from pydantic import ValidationError

from app.agents.intent_classifier import (
    ConversationContextHint,
    IntentClassifier,
    SemanticClassifierProtocol,
    classify_intent_deterministic,
)
from app.agents.semantic_classifier import (
    SemanticClassifier,
    SemanticErrorCategory,
    SemanticExtractionError,
)
from app.llms.llm_client import LLMClient
from app.llms.model_manager import ModelManager
from app.llms.model_registry import (
    ModelVerificationError,
    ModelVerificationStatus,
    VerifiedModelRecord,
)
from app.llms.prompts import INTENT_CLASSIFICATION_SYSTEM_PROMPT
from app.llms.report_selector import ReportSelector
from app.orchestrator.entities import extract_entities_deterministic
from src.adapters.llm.provider import (
    LLMMetrics,
    LLMProviderError,
    LLMResult,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaTimeoutError,
    default_llm_provider,
)
from src.schemas.intent import (
    EntityOrigin,
    ExtractionStatus,
    IntentCategory,
    IntentExtractionDraft,
    IntentResult,
    RequestedCircleScope,
    RequestedOperation,
    UnresolvedEntity,
)
from src.settings.loader import load_models_config


def _make_metrics() -> LLMMetrics:
    return LLMMetrics(
        total_duration_seconds=0.12,
        eval_count_tokens=45,
        eval_tokens_per_second=120.0,
        prompt_eval_count_tokens=80,
        prompt_eval_duration_seconds=0.04,
    )


class _FakeProvider:
    def __init__(self, results: list[LLMResult | Exception]) -> None:
        self.results = list(results)
        self.calls: list[dict] = []

    async def generate(self, **kwargs) -> LLMResult:
        self.calls.append(kwargs)
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# ---------------------------------------------------------------------------
# 1-4. OllamaProvider & LLMClient format forwarding + backward compatibility
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_ollama_provider_forwards_dict_schema_and_string_format() -> None:
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"response": '{"intent":"REPORT"}', "done": True, "done_reason": "stop", "eval_count": 10, "eval_duration": 100000000},
        )

    transport = httpx.MockTransport(handler)
    provider = OllamaProvider(base_url="http://localhost:11434", transport=transport)
    schema = IntentExtractionDraft.model_json_schema()

    res1 = await provider.generate(prompt="p1", role="structured_understanding", format=schema)
    res2 = await provider.generate(prompt="p2", role="structured_understanding", format="json")
    await provider.close()

    assert isinstance(captured_payloads[0]["format"], dict)
    assert captured_payloads[0]["format"] == schema
    assert captured_payloads[0]["think"] is False
    assert captured_payloads[0]["options"]["temperature"] == 0.0
    assert captured_payloads[0]["options"]["num_predict"] == load_models_config()["roles"]["structured_understanding"]["max_tokens"]
    assert captured_payloads[1]["format"] == "json"
    assert res1.done_reason == "stop"
    assert res2.done is True


@pytest.mark.anyio
async def test_llm_client_forwards_format_and_preserves_legacy_calls() -> None:
    fake = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text="{}", metrics=_make_metrics()),
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text="ok", metrics=_make_metrics()),
    ])
    client = LLMClient(provider=fake)  # type: ignore[arg-type]

    schema = {"type": "object"}
    await client.generate_completion(prompt="q1", role="structured_understanding", format=schema)
    await client.generate_completion(prompt="q2", role="intent_classifier")

    assert fake.calls[0]["format"] == schema
    assert "format" not in fake.calls[1]


# ---------------------------------------------------------------------------
# 5-10. Model Role Config & Identity Verification
# ---------------------------------------------------------------------------

def test_structured_understanding_role_config_and_legacy_preserved() -> None:
    cfg = load_models_config()
    roles = cfg["roles"]
    su = roles["structured_understanding"]
    assert su["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert su["registry_key"] == "primary"
    assert su["temperature"] == 0.0
    assert su["max_tokens"] == 1024  # raised from 512 on 8 Dec (intent router)
    assert su["think"] is False

    # Legacy roles preserved
    assert roles["intent_classifier"]["max_tokens"] == 8
    assert roles["intent_classifier"]["think"] is False
    assert roles["knowledge_agent"]["think"] is True
    assert "REPORT" in INTENT_CLASSIFICATION_SYSTEM_PROMPT


@pytest.mark.anyio
async def test_model_identity_failure_blocks_semantic_without_retry() -> None:
    mgr = ModelManager()
    mgr._identity_records["structured_understanding"] = VerifiedModelRecord(
        role="structured_understanding",
        configured_model_tag="qwen3:4b-instruct-2507-q4_K_M",
        status=ModelVerificationStatus.IDENTITY_MISMATCH,
        available=False,
        mismatch_reason="Digest mismatch",
    )
    fake = _FakeProvider([])
    client = LLMClient(provider=fake, manager=mgr)  # type: ignore[arg-type]
    sc = SemanticClassifier(llm_client=client, max_repair_retries=1)
    stage = classify_intent_deterministic("Show network changes")

    with pytest.raises(SemanticExtractionError) as exc_info:
        await sc.classify_semantic("Show network changes", stage_result=stage)
    assert exc_info.value.category == SemanticErrorCategory.MODEL_IDENTITY_FAILURE
    assert exc_info.value.model_calls == 1
    assert exc_info.value.retry_count == 0
    assert len(fake.calls) == 0


# ---------------------------------------------------------------------------
# 11-24. Successful Extractions & NETIQ Metadata Validation Boundary
# ---------------------------------------------------------------------------

@pytest.mark.anyio
@pytest.mark.parametrize(
    ("question", "payload"),
    [
        (
            "Show Nokia 4G cells in Maharashtra",
            {"intent": "REPORT", "operations": ["LIST"], "entities": {"domains": ["RAN"], "vendors": ["Nokia"], "technologies": ["4G"], "circles": ["Maharashtra"], "report_candidates": ["RAN_CELL_4G"]}},
        ),
        (
            "What is a ghost node?",
            {"intent": "KNOWLEDGE", "operations": ["EXPLAIN"], "entities": {"node_types": ["GHOST"]}},
        ),
        (
            "Give me vendor-wise MW node counts in Karnataka",
            {"intent": "REPORT", "operations": ["COUNT", "GROUP_BY"], "entities": {"domains": ["MW"], "circles": ["Karnataka"], "group_by": ["vendor"], "report_candidates": ["MW_UBR_NODE_INVENTORY"]}},
        ),
        (
            "Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat",
            {
                "intent": "REPORT",
                "operations": ["COMPARE"],
                "entities": {"domains": ["RAN"], "vendors": ["Nokia", "Ericsson"], "technologies": ["4G", "5G"], "circles": ["Maharashtra", "Gujarat"], "comparison_dimension": "circle"},
                "sub_requests": [
                    {"sub_request_id": "op_1", "intent": "REPORT", "operations": ["LIST"], "entities": {"domains": ["RAN"], "vendors": ["Nokia"], "technologies": ["4G"], "circles": ["Maharashtra"]}, "question_segment": "Nokia 4G cells in Maharashtra"},
                    {"sub_request_id": "op_2", "intent": "REPORT", "operations": ["LIST"], "entities": {"domains": ["RAN"], "vendors": ["Ericsson"], "technologies": ["5G"], "circles": ["Gujarat"]}, "question_segment": "Ericsson 5G cells in Gujarat"},
                ],
            },
        ),
        (
            "What is a ghost node and how many are in Delhi?",
            {
                "intent": "COMBINED",
                "operations": ["EXPLAIN", "COUNT"],
                "entities": {"node_types": ["GHOST"], "circles": ["Delhi"]},
                "sub_requests": [
                    {"sub_request_id": "sub_1", "intent": "KNOWLEDGE", "operations": ["EXPLAIN"], "entities": {"node_types": ["GHOST"]}, "question_segment": "What is a ghost node"},
                    {"sub_request_id": "sub_2", "intent": "REPORT", "operations": ["COUNT"], "entities": {"node_types": ["GHOST"], "circles": ["Delhi"]}, "question_segment": "how many are in Delhi"},
                ],
            },
        ),
        (
            "Export the previous report in Excel",
            {"intent": "EXPORT", "operations": ["EXPORT"], "entities": {"export_format": "XLSX"}, "is_followup": True, "requires_previous_context": True},
        ),
        (
            "What about Ericsson?",
            {"intent": "REPORT", "operations": [], "entities": {"vendors": ["Ericsson"]}, "is_followup": True, "requires_previous_context": True},
        ),
    ],
)
async def test_semantic_classifier_valid_extractions(question: str, payload: dict) -> None:
    fake = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text=json.dumps(payload), metrics=_make_metrics())
    ])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake))  # type: ignore[arg-type]
    assert isinstance(sc, SemanticClassifierProtocol)
    stage = classify_intent_deterministic(question)
    draft = await sc.classify_semantic(question, stage_result=stage)
    assert draft.intent.value == payload["intent"]
    assert sc.last_call_stats["model_calls"] == 1
    assert sc.last_call_stats["validation_ok"] is True


@pytest.mark.anyio
async def test_metadata_validation_rejects_hallucinations_and_fixes_provenance() -> None:
    payload = {
        "intent": "REPORT",
        "operations": ["LIST"],
        "entities": {
            "circles": ["Uttar Pradesh", "Punjab"],
            "requested_circle_scope": "ALL",
            "vendors": ["AcmeTel"],
            "technologies": ["6G", "4G"],
            "report_candidates": ["FAKE_REPORT_999", "RAN_CELL_4G"],
            "report_codes": ["fake-code"],
            "site_ids": ["S_0042"],
        },
        "confidence": 0.99,
    }
    fake = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text=json.dumps(payload), metrics=_make_metrics())
    ])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake))  # type: ignore[arg-type]
    q = "Show 4G cells for site id S_0042 in Punjab and Uttar Pradesh"
    stage = classify_intent_deterministic(q)
    draft = await sc.classify_semantic(q, stage_result=stage)
    norm = sc.validate_semantic_draft(draft, original_question=q, stage_result=stage)

    assert "6G" not in norm.entities.technologies
    assert "4G" in norm.entities.technologies
    assert "FAKE_REPORT_999" not in norm.entities.report_candidates
    assert "RAN_CELL_4G" in norm.entities.report_candidates
    assert "fake-code" not in norm.entities.report_codes
    assert "AcmeTel" in norm.entities.vendors
    assert norm.entities.requested_circle_scope != RequestedCircleScope.ALL
    assert norm.needs_clarification is True
    assert any(u.entity_type == "technology" and u.raw_value == "6G" for u in norm.unresolved_entities)
    assert any(u.entity_type == "report_candidate" and u.raw_value == "FAKE_REPORT_999" for u in norm.unresolved_entities)
    # Provenance: AcmeTel was NOT in original_question -> INFERRED; Punjab WAS -> EXPLICIT
    vendor_prov = [p for p in norm.provenance if "vendors" in p.entity_path]
    assert vendor_prov and vendor_prov[0].origin == EntityOrigin.INFERRED


# ---------------------------------------------------------------------------
# 25-45. Validation Errors, Provider Errors, and Bounded Retries
# ---------------------------------------------------------------------------

@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response_text", "done", "done_reason", "expected_cat"),
    [
        ("not json at all", True, "stop", SemanticErrorCategory.INVALID_JSON),
        ("", True, "stop", SemanticErrorCategory.INVALID_JSON),
        ('{"intent": "UNKNOWN_INTENT"}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "operations": ["DROP_TABLE"]}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('[{"intent": "REPORT"}]', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "extra_hack": 1}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "user_roles": ["ADMIN"]}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "entities": {"permitted_circles": ["*"]}}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "entities": {"limit": -5}}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "entities": {"filters": [{"field": "c", "operator": "BETWEEN", "value": "x"}]}}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT", "sub_requests": [{"sub_request_id": "1"}]}', True, "stop", SemanticErrorCategory.INVALID_SCHEMA),
        ('{"intent": "REPORT"', True, "length", SemanticErrorCategory.INCOMPLETE_GENERATION),
        ('{"intent": "REPORT"}', False, None, SemanticErrorCategory.INCOMPLETE_GENERATION),
    ],
)
async def test_invalid_or_incomplete_responses_rejected(
    response_text: str,
    done: bool,
    done_reason: str | None,
    expected_cat: SemanticErrorCategory,
) -> None:
    fake = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text=response_text, metrics=_make_metrics(), done=done, done_reason=done_reason),
    ])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake), max_repair_retries=0)  # type: ignore[arg-type]
    stage = classify_intent_deterministic("Show nodes")
    with pytest.raises(SemanticExtractionError) as exc_info:
        await sc.classify_semantic("Show nodes", stage_result=stage)
    assert exc_info.value.category == expected_cat


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("exc", "expected_cat"),
    [
        (OllamaTimeoutError("timeout"), SemanticErrorCategory.TIMEOUT),
        (OllamaConnectionError("conn refused"), SemanticErrorCategory.CONNECTION_ERROR),
        (OllamaModelNotFoundError("not found"), SemanticErrorCategory.MODEL_UNAVAILABLE),
        (LLMProviderError("HTTP 500"), SemanticErrorCategory.PROVIDER_ERROR),
    ],
)
async def test_provider_errors_mapped_without_retry(exc: Exception, expected_cat: SemanticErrorCategory) -> None:
    fake = _FakeProvider([exc])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake), max_repair_retries=1)  # type: ignore[arg-type]
    stage = classify_intent_deterministic("Show nodes")
    with pytest.raises(SemanticExtractionError) as exc_info:
        await sc.classify_semantic("Show nodes", stage_result=stage)
    assert exc_info.value.category == expected_cat
    assert exc_info.value.model_calls == 1
    assert exc_info.value.retry_count == 0


@pytest.mark.anyio
async def test_bounded_repair_retry_succeeds_and_enforces_limit() -> None:
    # 1 bad JSON then 1 valid JSON -> succeeds with 2 calls, 1 retry
    fake_ok = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text="{bad", metrics=_make_metrics()),
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text='{"intent": "REPORT", "operations": ["LIST"]}', metrics=_make_metrics()),
    ])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake_ok), max_repair_retries=1)  # type: ignore[arg-type]
    stage = classify_intent_deterministic("Show nodes")
    draft = await sc.classify_semantic("Show nodes", stage_result=stage)
    assert draft.intent == IntentCategory.REPORT
    assert sc.last_call_stats["model_calls"] == 2
    assert sc.last_call_stats["retry_count"] == 1

    # 2 bad JSONs -> stops after 2 calls
    fake_fail = _FakeProvider([
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text="{bad", metrics=_make_metrics()),
        LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text="{still bad", metrics=_make_metrics()),
    ])
    sc2 = SemanticClassifier(llm_client=LLMClient(provider=fake_fail), max_repair_retries=1)  # type: ignore[arg-type]
    with pytest.raises(SemanticExtractionError) as exc_info:
        await sc2.classify_semantic("Show nodes", stage_result=stage)
    assert exc_info.value.model_calls == 2
    assert exc_info.value.retry_count == 1


# ---------------------------------------------------------------------------
# 46-54 + Phase 5 Defect Regressions
# ---------------------------------------------------------------------------

def test_prompt_context_contains_no_credentials_and_respects_boundaries() -> None:
    sc = SemanticClassifier()
    stage = classify_intent_deterministic("What about Ericsson?")
    ctx = sc.build_prompt_context(
        "What about Ericsson?",
        stage_result=stage,
        context_hint=ConversationContextHint(has_previous_result=True, previous_intent=IntentCategory.REPORT, previous_domain="RAN"),
    )
    assert "JSESSIONID" not in ctx
    assert "password" not in ctx.lower()
    assert "user_roles" not in ctx.lower()
    assert "previous_domain=RAN" in ctx


def test_phase_5_defect_regressions() -> None:
    # Count patterns fixed
    for q in [
        "Vendor-wise MW node counts in Karnataka",
        "Compare MW and UBR node counts",
        "Cell count by vendor",
        "Number of nodes per circle",
    ]:
        det = extract_entities_deterministic(q)
        assert RequestedOperation.COUNT in det.operation_hints, f"Missing COUNT for: {q}"

    # Conceptual knowledge question with 'count' must NOT get COUNT
    know_det = extract_entities_deterministic("How does NETIQ count duplicate nodes?")
    assert RequestedOperation.COUNT not in know_det.operation_hints

    # Complex comparison requires semantic understanding
    cmp_stage = IntentClassifier().classify("Compare Nokia 4G cells in Maharashtra with Ericsson 5G cells in Gujarat.")
    assert cmp_stage.requires_semantic_understanding is True
    assert cmp_stage.entities_complete is False

    # IntentResult invariants: UNSUPPORTED cannot have SUCCESS; unresolved geo cannot have SUCCESS
    with pytest.raises(ValidationError):
        IntentResult(original_question="x", intent=IntentCategory.UNSUPPORTED, extraction_status=ExtractionStatus.SUCCESS)
    with pytest.raises(ValidationError):
        IntentResult(
            original_question="x",
            intent=IntentCategory.REPORT,
            extraction_status=ExtractionStatus.SUCCESS,
            unresolved_entities=[UnresolvedEntity(entity_type="circle", raw_value="JH", reason="unresolved", candidate_values=[])],
        )

    # ReportSelector unchanged
    sel = ReportSelector().select_report("Show 4G cells in Bihar")
    assert sel.status == "MATCH"


@pytest.mark.anyio
async def test_waiting_for_a_turn_with_the_model_is_not_part_of_the_deadline() -> None:
    """On a busy server the 15 s limit ran out while the question waited behind other AI calls."""
    class _QueuedProvider(_FakeProvider):
        def turn(self):
            return default_llm_provider.turn()

        async def generate(self, **kwargs) -> LLMResult:
            async with default_llm_provider.turn():  # the real provider takes a turn around every call
                await asyncio.sleep(0.05)
                return await super().generate(**kwargs)

    payload = {"intent": "REPORT", "operations": ["LIST"], "entities": {}}
    fake = _QueuedProvider([LLMResult(model="qwen3:4b-instruct-2507-q4_K_M", response_text=json.dumps(payload),
                                      metrics=_make_metrics())])
    sc = SemanticClassifier(llm_client=LLMClient(provider=fake), overall_timeout_seconds=0.2)  # type: ignore[arg-type]

    async def an_answer_holds_the_model() -> None:
        async with default_llm_provider.turn():
            await asyncio.sleep(0.3)

    busy = asyncio.create_task(an_answer_holds_the_model())
    await asyncio.sleep(0)  # the answer gets its turn first
    draft = await sc.classify_semantic("Show nodes", stage_result=classify_intent_deterministic("Show nodes"))
    await busy
    assert draft.intent.value == "REPORT"
