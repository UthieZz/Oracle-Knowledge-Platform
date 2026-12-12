"""Minimal Answer Stage.

Converts resolved query context + compatible evidence into structured grounded answer.
Does not redefine dimensions, change envelope statuses, invent evidence/provenance,
resolve conflicts independently, generate unsupported expansions, or mutate packages/snapshots.

Enforces I-08 deterministically: every material factual claim in the final answer
must be entailed by at least one frozen evidence span, never trusting LLM-emitted
JSON or syntax-only [Source N] markers.

Locked: design/context-aware-reasoning/03-answer-stage-contract.md
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from okc.context.models import (
    ExpansionAffordance,
    ParameterStatus,
    QueryContextEnvelope,
    Sensitivity,
)
from okc.context.registry import ContextRegistry

_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from",
    "has", "have", "he", "in", "is", "it", "its", "of", "on", "or", "she",
    "that", "the", "their", "them", "they", "this", "to", "was", "were",
    "will", "with",
}
_SOURCE_MARKER_RE = re.compile(r"\[(?:Source|source)\s+\d+\]")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def _tokenize_content(text: str) -> Tuple[Set[str], Set[str]]:
    """Return (content_tokens, numeric_tokens) after stripping [Source N] markers."""
    cleaned = _SOURCE_MARKER_RE.sub("", text or "").lower()
    all_tokens = set(_TOKEN_RE.findall(cleaned))
    content_tokens = {t for t in all_tokens if t not in _STOPWORDS and len(t) > 1}
    numeric_tokens = set(_NUMBER_RE.findall(cleaned))
    return content_tokens, numeric_tokens


def _split_claims(generated_text: str) -> List[str]:
    """Split generated prose into individual declarative sentences."""
    if not generated_text or not generated_text.strip():
        return []
    raw_parts = re.split(r"(?<=[.!?])\s+|\n+", generated_text.strip())
    return [part.strip() for part in raw_parts if part and part.strip()]


def verify_claim_entailment(
    claim_text: str,
    evidence_spans: List[Dict[str, Any]],
    min_overlap: float = 0.5,
) -> List[str]:
    """Deterministically verify which evidence_spans entail claim_text (I-08).

    Ignores [Source N] syntax markers completely; checks actual lexical and
    numeric entailment against each span's content. Returns matching span_ids.
    """
    claim_tokens, claim_numbers = _tokenize_content(claim_text)
    if not claim_tokens and not claim_numbers:
        return []

    matching_refs: List[str] = []
    for span in evidence_spans:
        span_id = span.get("span_id") or span.get("id")
        span_content = span.get("content") or ""
        if not span_id or not span_content:
            continue
        span_tokens, span_numbers = _tokenize_content(span_content)
        if not span_tokens and not span_numbers:
            continue
        # All numeric figures in the claim must appear in the supporting span
        if claim_numbers and not claim_numbers.issubset(span_numbers):
            continue
        if not claim_tokens:
            matching_refs.append(str(span_id))
            continue
        overlap = len(claim_tokens & span_tokens) / len(claim_tokens)
        required = 1.0 if len(claim_tokens) <= 2 else min_overlap
        if overlap >= required:
            matching_refs.append(str(span_id))
    return matching_refs


class Claim(BaseModel):
    text: str
    support_status: str  # supported | partial | background | conflicted | assumption
    evidence_refs: List[str] = Field(default_factory=list)


class AnswerContent(BaseModel):
    content: str
    scope: str = "query-scoped"
    qualifications: List[str] = Field(default_factory=list)
    claims: List[Claim] = Field(default_factory=list)


class AnswerContext(BaseModel):
    envelope_id: str
    revision: int
    applied_assumptions: List[Dict[str, Any]] = Field(default_factory=list)
    unresolved_dimensions: List[str] = Field(default_factory=list)
    conflicted_dimensions: List[str] = Field(default_factory=list)
    unavailable_dimensions: List[str] = Field(default_factory=list)


class AnswerEvidence(BaseModel):
    supporting_refs: List[str] = Field(default_factory=list)
    background_refs: List[str] = Field(default_factory=list)
    partial_support_refs: List[str] = Field(default_factory=list)
    conflicting_refs: List[str] = Field(default_factory=list)


class Completion(BaseModel):
    answer_delivered: bool
    contextually_complete: bool
    reason: Optional[str] = None


class AnswerResult(BaseModel):
    answer_id: str
    query_id: str
    answer: AnswerContent
    context: AnswerContext
    evidence: AnswerEvidence
    expansion_affordances: List[ExpansionAffordance]
    completion: Completion

    def to_disclosure_summary(self) -> str:
        """Plain-text disclosure of content, qualifications, and completion status.
        Does not invent facts or alter eligibility. Presentation aid only.
        """
        parts = [self.answer.content]
        if self.answer.qualifications:
            parts.append("Qualifications: " + "; ".join(self.answer.qualifications))
        c = self.completion
        status = f"Delivered={c.answer_delivered}, ContextuallyComplete={c.contextually_complete}"
        if c.reason:
            status += f", Reason={c.reason}"
        parts.append(status)
        if self.context.unresolved_dimensions:
            parts.append("Unresolved: " + ", ".join(self.context.unresolved_dimensions))
        if self.context.unavailable_dimensions:
            parts.append("Unavailable: " + ", ".join(self.context.unavailable_dimensions))
        if self.context.conflicted_dimensions:
            parts.append("Conflicts: " + ", ".join(self.context.conflicted_dimensions))
        return " | ".join(parts)


class AnswerStage:
    """Minimal deterministic Answer Stage."""

    def __init__(self, registry: ContextRegistry) -> None:
        self.registry = registry

    def _context_disclosure(
        self,
        envelope: QueryContextEnvelope,
        conflicts: List[str],
    ) -> Tuple[List[Dict[str, Any]], List[str], List[str], bool]:
        applied = []
        unresolved = []
        unavailable = []
        for dim_id, param in envelope.parameters.items():
            if param.assumption is not None:
                applied.append({
                    "dimension_id": dim_id,
                    "assumption": param.assumption,
                    "source": param.source or "assumption",
                })
            dim = self.registry.get(dim_id)
            if dim and dim.sensitivity == Sensitivity.HIGH:
                if param.status in (ParameterStatus.MISSING, ParameterStatus.PARTIALLY_RESOLVED):
                    unresolved.append(dim_id)
                    if param.status == ParameterStatus.MISSING and not dim.can_be_assumed:
                        unavailable.append(dim_id)
        contextually_complete = len(unresolved) == 0 and len(conflicts) == 0
        return applied, unresolved, unavailable, contextually_complete

    def produce(
        self,
        envelope: QueryContextEnvelope,
        affordances: List[ExpansionAffordance],
        evidence_summary: Optional[Dict[str, List[str]]] = None,
        conflicts: Optional[List[str]] = None,
        rule_resolutions: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> AnswerResult:
        evidence_summary = evidence_summary or {}
        conflicts = conflicts or []
        rule_resolutions = rule_resolutions or {}

        applied, unresolved, unavailable, contextually_complete = self._context_disclosure(
            envelope, conflicts
        )

        # Minimal useful answer when any evidence or assumption exists
        has_material = (
            bool(evidence_summary.get("supporting"))
            or bool(evidence_summary.get("partial"))
            or bool(evidence_summary.get("conflicting"))
            or bool(applied)
            or any(p.status == ParameterStatus.RESOLVED for p in envelope.parameters.values())
        )
        answer_delivered = has_material

        claims = []
        content_parts = []
        if applied:
            for a in applied:
                claims.append(
                    Claim(
                        text=f"Assuming {a['dimension_id']}={a['assumption']} (assumption)",
                        support_status="assumption",
                    )
                )
                content_parts.append(f"Under assumption {a['dimension_id']}={a['assumption']}")
        if evidence_summary.get("supporting"):
            claims.append(
                Claim(
                    text="Primary findings supported by compatible evidence",
                    support_status="supported",
                    evidence_refs=evidence_summary["supporting"],
                )
            )
            content_parts.append("Supported findings available.")
        if evidence_summary.get("partial"):
            claims.append(
                Claim(
                    text="Partial support from partially-compatible evidence (qualification required)",
                    support_status="partial",
                    evidence_refs=evidence_summary["partial"],
                )
            )
            content_parts.append("Partial findings available with qualification.")
        if evidence_summary.get("background"):
            claims.append(
                Claim(
                    text="Background context from unconstrained evidence (not used to establish dimensions)",
                    support_status="background",
                    evidence_refs=evidence_summary["background"],
                )
            )
        # Disclose retained conflicts as material claims (no silent winner)
        if conflicts:
            claims.append(
                Claim(
                    text=f"Conflicts retained and disclosed for dimensions: {', '.join(conflicts)} (neither value treated as established)",
                    support_status="conflicted",
                    evidence_refs=evidence_summary.get("conflicting", []),
                )
            )
            if not content_parts:
                content_parts.append(f"Conflicting evidence retained for: {', '.join(conflicts)}.")
        # Disclose domain-rule resolutions (C2) while preserving that conflict existed
        for dim_id, res in rule_resolutions.items():
            claims.append(
                Claim(
                    text=f"Resolved {dim_id}={res['resolved_value']} via domain rule: {res['rationale']} (conflicting values retained: {res['preserved_values']})",
                    support_status="supported",
                )
            )
            content_parts.append(f"Domain rule applied to {dim_id}")
        if not content_parts:
            content_parts.append("No material evidence or assumptions for a useful answer.")

        qualifications = []
        if unresolved:
            qualifications.append(f"Unresolved high-sensitivity dimensions: {', '.join(unresolved)}")
        if unavailable:
            qualifications.append(f"Unavailable (cannot be assumed): {', '.join(unavailable)}")
        if conflicts:
            qualifications.append(f"Conflicts retained: {', '.join(conflicts)}")
        if evidence_summary.get("partial"):
            qualifications.append("Partial compatibility disclosed; not full substantiation.")
        if rule_resolutions:
            quals = [f"{d}: {r['rationale']}" for d, r in rule_resolutions.items()]
            qualifications.append(f"Domain rules applied: {'; '.join(quals)}")

        reason = None
        if not answer_delivered:
            reason = "insufficient_evidence"
        elif not contextually_complete:
            if unresolved:
                reason = "unresolved_high_sensitivity"
            elif conflicts:
                reason = "conflicts_retained"
            else:
                reason = "context_incomplete"

        return AnswerResult(
            answer_id=f"ans-{envelope.envelope_id}-r{envelope.revision}",
            query_id=envelope.query_id,
            answer=AnswerContent(
                content="; ".join(content_parts),
                qualifications=qualifications,
                claims=claims,
            ),
            context=AnswerContext(
                envelope_id=envelope.envelope_id,
                revision=envelope.revision,
                applied_assumptions=applied,
                unresolved_dimensions=unresolved,
                conflicted_dimensions=conflicts,
                unavailable_dimensions=unavailable,
            ),
            evidence=AnswerEvidence(
                supporting_refs=evidence_summary.get("supporting", []),
                background_refs=evidence_summary.get("background", []),
                partial_support_refs=evidence_summary.get("partial", []),
                conflicting_refs=evidence_summary.get("conflicting", []),
            ),
            expansion_affordances=affordances,  # pre-authorized only; no mutation
            completion=Completion(
                answer_delivered=answer_delivered,
                contextually_complete=contextually_complete,
                reason=reason,
            ),
        )

    def verify_and_produce(
        self,
        envelope: QueryContextEnvelope,
        affordances: List[ExpansionAffordance],
        generated_text: str,
        evidence_spans: List[Dict[str, Any]],
        conflicts: Optional[List[str]] = None,
        rule_resolutions: Optional[Dict[str, Dict[str, Any]]] = None,
        min_overlap: float = 0.5,
    ) -> AnswerResult:
        """Deterministically verify LLM-generated prose against evidence_spans (I-08).

        Never trusts LLM-emitted JSON or [Source N] syntax markers alone.
        Drops unentailed claims and fails closed with insufficient_evidence when
        no material claim is entailed by the frozen evidence spans.
        """
        conflicts = conflicts or []
        rule_resolutions = rule_resolutions or {}
        applied, unresolved, unavailable, contextually_complete = self._context_disclosure(
            envelope, conflicts
        )

        if not evidence_spans:
            return self.produce(
                envelope=envelope,
                affordances=affordances,
                evidence_summary={},
                conflicts=conflicts,
                rule_resolutions=rule_resolutions,
            )

        sentences = _split_claims(generated_text)
        verified_claims: List[Claim] = []
        verified_sentences: List[str] = []
        rejected_claims: List[str] = []
        supporting_refs: List[str] = []

        for sent in sentences:
            refs = verify_claim_entailment(sent, evidence_spans, min_overlap=min_overlap)
            if refs:
                cleaned = _SOURCE_MARKER_RE.sub("", sent).strip()
                verified_claims.append(
                    Claim(
                        text=cleaned,
                        support_status="supported",
                        evidence_refs=refs,
                    )
                )
                verified_sentences.append(cleaned)
                for r in refs:
                    if r not in supporting_refs:
                        supporting_refs.append(r)
            else:
                rejected_claims.append(sent)

        qualifications: List[str] = []
        if unresolved:
            qualifications.append(f"Unresolved high-sensitivity dimensions: {', '.join(unresolved)}")
        if unavailable:
            qualifications.append(f"Unavailable (cannot be assumed): {', '.join(unavailable)}")
        if conflicts:
            qualifications.append(f"Conflicts retained: {', '.join(conflicts)}")
        if rejected_claims:
            qualifications.append(
                f"Rejected {len(rejected_claims)} unentailed claim(s) failing I-08 verification."
            )

        if not verified_claims:
            return AnswerResult(
                answer_id=f"ans-{envelope.envelope_id}-r{envelope.revision}",
                query_id=envelope.query_id,
                answer=AnswerContent(
                    content="Insufficient entailed evidence to support a grounded answer.",
                    qualifications=qualifications,
                    claims=[],
                ),
                context=AnswerContext(
                    envelope_id=envelope.envelope_id,
                    revision=envelope.revision,
                    applied_assumptions=applied,
                    unresolved_dimensions=unresolved,
                    conflicted_dimensions=conflicts,
                    unavailable_dimensions=unavailable,
                ),
                evidence=AnswerEvidence(supporting_refs=[]),
                expansion_affordances=affordances,
                completion=Completion(
                    answer_delivered=False,
                    contextually_complete=False,
                    reason="insufficient_evidence",
                ),
            )

        reason = None
        if not contextually_complete:
            if unresolved:
                reason = "unresolved_high_sensitivity"
            elif conflicts:
                reason = "conflicts_retained"
            else:
                reason = "context_incomplete"

        return AnswerResult(
            answer_id=f"ans-{envelope.envelope_id}-r{envelope.revision}",
            query_id=envelope.query_id,
            answer=AnswerContent(
                content=" ".join(verified_sentences),
                qualifications=qualifications,
                claims=verified_claims,
            ),
            context=AnswerContext(
                envelope_id=envelope.envelope_id,
                revision=envelope.revision,
                applied_assumptions=applied,
                unresolved_dimensions=unresolved,
                conflicted_dimensions=conflicts,
                unavailable_dimensions=unavailable,
            ),
            evidence=AnswerEvidence(
                supporting_refs=supporting_refs,
            ),
            expansion_affordances=affordances,
            completion=Completion(
                answer_delivered=True,
                contextually_complete=contextually_complete,
                reason=reason,
            ),
        )
