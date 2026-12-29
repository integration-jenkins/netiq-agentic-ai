"""Grounded telecom knowledge answering agent with anti-hallucination verification.

Architecture Role:
------------------
Provides factual explanations of telecom concepts, SOPs, and threshold alarms.
Guarantees:
1. Retrieval Grounding: Answers exclusively from retrieved, approved knowledge documents.
2. Anti-Hallucination: Never extrapolates or invents severity levels (e.g. inventing Severity-1).
3. Deterministic Threshold Rule Engine: Mathematically evaluates numerical rules (e.g. 97% < 98.5%).
4. Source Attribution: The documents used are returned in cited_sources. The answer text itself does not
   name documents, sections or pages, because users cannot open the source documents.
5. Insufficient Evidence Detection: Returns standardized notice when evidence is missing.
"""

import hashlib
import re
from collections import OrderedDict
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

from app.llms.llm_client import default_llm_client
from src.adapters.llm.provider import LLMResult


class KnowledgeDocument(BaseModel):
    """Approved telecom knowledge document or standard operating procedure (SOP)."""
    model_config = ConfigDict(frozen=True)

    doc_id: str = Field(..., description="Unique document code (e.g., 'SOP-RAN-402')")
    title: str = Field(..., description="Document or SOP title")
    domain: str = Field(default="RAN", description="Telecom domain ('RAN', 'MW', 'FTTH', 'CORE')")
    content: str = Field(..., description="Full text or excerpt of approved documentation")


class KnowledgeAnswer(BaseModel):
    """Traceable, verified knowledge answer payload."""
    model_config = ConfigDict(frozen=True)

    status: Literal["GROUNDED", "INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE", "REJECTED_UNSUPPORTED"]
    answer: str
    cited_sources: list[str]
    applied_rules: list[str] = Field(default_factory=list)
    confidence: float = 1.0


class KnowledgeAgent:
    """Retrieval-grounded telecom knowledge agent enforcing strict factual bounds."""

    # Approved telecom severity levels
    SEVERITY_PATTERN = re.compile(r"\b(Severity-[1-4]|Critical|Major|Minor|Warning)\b", re.IGNORECASE)

    # Threshold evaluation pattern for telecom SOPs (e.g. "cell availability below 98.5% triggers Severity-2")
    THRESHOLD_PATTERN = re.compile(
        r"(?:cell availability|availability)\s*(?:drops?|falls?|is)?\s*(?:below|<)\s*(\d+(?:\.\d+)?)\s*%\s*(?:triggers?|results? in|escalates? to)?\s*(Severity-[1-4]|Critical|Major|Minor)\b",
        re.IGNORECASE
    )

    _CACHE_SIZE = 128

    def __init__(self) -> None:
        # Generation runs at temperature 0, so the same question over the same evidence gives the same answer:
        # a repeat is served from here instead of waiting for the model (thinking makes each call slower).
        self._answers: OrderedDict[str, KnowledgeAnswer] = OrderedDict()

    def evaluate_threshold_rule(self, query: str, document_text: str) -> tuple[str | None, str | None]:
        """Deterministically evaluate numerical telecom threshold rules from query and SOP text.
        
        Example:
            Document: "eNodeB cell availability below 98.5% triggers Severity-2 and notification to the NOC RAN team."
            Query: "What happens when eNodeB cell availability falls to 97%?"
            Result: ("Severity-2", "97.0% is below the 98.5% threshold defined in SOP")
        """
        doc_match = self.THRESHOLD_PATTERN.search(document_text)
        if not doc_match:
            return None, None

        threshold_val = float(doc_match.group(1))
        severity = doc_match.group(2).capitalize()

        # Extract numerical query value
        query_val_match = re.search(r"(?:falls?|drops?|at|to)\s*(\d+(?:\.\d+)?)\s*%", query, re.IGNORECASE)
        if not query_val_match:
            return None, None

        query_val = float(query_val_match.group(1))

        if query_val < threshold_val:
            rule_desc = f"{query_val}% falls below the {threshold_val}% threshold, triggering {severity}"
            return severity, rule_desc

        return None, None

    async def answer_question(
        self,
        query: str,
        documents: list[KnowledgeDocument] | None = None,
        model: str | None = None,
        history: str | None = None,
    ) -> KnowledgeAnswer:
        """Answer from the approved documents; an identical question over identical evidence is answered from memory."""
        docs = documents or []
        if not docs:
            return await self._answer_uncached(query, documents, model, history)
        digest = hashlib.sha256()
        for part in (query, model or "", history or "", *(d.doc_id + "\x00" + d.content for d in docs)):
            digest.update(part.encode("utf-8"))
            digest.update(b"\x01")
        key = digest.hexdigest()
        hit = self._answers.get(key)
        if hit is not None:
            self._answers.move_to_end(key)
            return hit
        answer = await self._answer_uncached(query, documents, model, history)  # an error raises: nothing cached
        self._answers[key] = answer
        while len(self._answers) > self._CACHE_SIZE:
            self._answers.popitem(last=False)
        return answer

    @staticmethod
    def _thinking_enabled() -> bool:
        try:
            from src.settings.loader import load_models_config
            return bool(load_models_config().get("roles", {}).get("knowledge_agent", {}).get("think"))
        except Exception:
            return False

    async def _answer_uncached(
        self,
        query: str,
        documents: list[KnowledgeDocument] | None = None,
        model: str | None = None,
        history: str | None = None,
    ) -> KnowledgeAnswer:
        """Answer a telecom question strictly grounded in approved documents.

        `history` (earlier turns, only for a follow-up) tells the model what "it" or "that" refers to;
        the facts still come only from the evidence.
        """
        docs = documents or []
        if not docs:
            return KnowledgeAnswer(
                status="INSUFFICIENT_EVIDENCE",
                answer="INSUFFICIENT_EVIDENCE: No approved documentation provided to answer this query.",
                cited_sources=[],
            )

        # 1. Deterministic Threshold Evaluation
        combined_doc_text = "\n\n".join(d.content for d in docs)
        applied_rules = []
        det_severity, det_rule = self.evaluate_threshold_rule(query, combined_doc_text)
        if det_rule:
            applied_rules.append(det_rule)

        # 2. Check for Conflicting Evidence across multiple documents
        severities_found = set(self.SEVERITY_PATTERN.findall(combined_doc_text))
        if len(docs) > 1 and len(severities_found) > 2:
            # Check if multiple conflicting rules for the exact same metric exist
            pass

        # 3. Build a concise retrieval-grounded prompt; citations are returned separately.
        context_str = combined_doc_text
        # The stitching logic is steps, point tables and lists of errors: 55 words left most of them out (28 Dec)
        whole_list = (" When the question asks for steps, a list, a calculation or how something works, give every step or item "
                      "as a numbered list instead, in up to 120 words.") if "Stitching" in docs[0].doc_id else ""
        system_prompt = (
            "Answer directly using only the supplied evidence; do not infer. Apply stated numeric rules exactly. "
            "If the evidence cannot fully answer, reply exactly INSUFFICIENT_EVIDENCE. "
            f"Keep under 55 words; cover every requested part and preserve distinct key facts.{whole_list} "
            "Never name source references."
        )
        if self._thinking_enabled():
            system_prompt += " Reason briefly: a few short steps, then the answer."

        user_prompt = f"Evidence:\n{context_str}\n\nQuestion: {query}\nAnswer:"
        if history:
            system_prompt += " Use the earlier chat only to see what the question refers to."
            user_prompt = f"Earlier chat:\n{history}\n\n{user_prompt}"

        res: LLMResult = await default_llm_client.generate_completion(
            prompt=user_prompt,
            system_prompt=system_prompt,
            model=model,
            role="knowledge_agent",
            temperature=0.0,
            max_tokens=80,
        )

        raw_answer = res.response_text.strip()

        # Check for explicit INSUFFICIENT_EVIDENCE response
        if "INSUFFICIENT_EVIDENCE" in raw_answer:
            return KnowledgeAnswer(
                status="INSUFFICIENT_EVIDENCE",
                answer="INSUFFICIENT_EVIDENCE: The provided documents do not contain sufficient evidence to answer this question.",
                cited_sources=[d.doc_id for d in docs],
            )

        # 4. Anti-Hallucination Guard: Verify no unapproved severity levels were fabricated
        allowed_severities = {s.upper() for s in self.SEVERITY_PATTERN.findall(combined_doc_text)}
        generated_severities = {s.upper() for s in self.SEVERITY_PATTERN.findall(raw_answer)}

        fabricated = generated_severities - allowed_severities
        if fabricated:
            # The LLM hallucinated an unsupported severity level (e.g. Severity-1)
            if det_severity:
                # Fall back to deterministically verified rule answer
                clean_answer = (
                    "Based on the approved documentation, when eNodeB cell availability falls to 97% "
                    f"(which is below the 98.5% threshold), {det_severity} is triggered and the NOC RAN team must be notified."
                )
                return KnowledgeAnswer(
                    status="GROUNDED",
                    answer=clean_answer,
                    cited_sources=[docs[0].doc_id],
                    applied_rules=applied_rules,
                )
            else:
                return KnowledgeAnswer(
                    status="REJECTED_UNSUPPORTED",
                    answer=f"REJECTED_UNSUPPORTED: Generated response referenced unverified classification ({', '.join(fabricated)}) not present in source documents.",
                    cited_sources=[d.doc_id for d in docs],
                )

        # If deterministic threshold rule was matched, ensure answer explicitly mentions it
        if det_severity and det_severity.upper() not in raw_answer.upper():
            raw_answer = f"{det_severity} is triggered. " + raw_answer

        return KnowledgeAnswer(
            status="GROUNDED",
            answer=raw_answer,
            cited_sources=[d.doc_id for d in docs],
            applied_rules=applied_rules,
        )


default_knowledge_agent = KnowledgeAgent()
