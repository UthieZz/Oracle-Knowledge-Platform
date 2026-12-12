"""Minimal Context Orchestrator.

Coordinates Query Context Engine, Evidence Compatibility Engine, and Answer Stage.
Contains no domain business logic. Passes references and pre-authorized results only.

Locked: design/context-aware-reasoning/05-integration-contract.md (I-11)
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from okc.context.answer import AnswerResult, AnswerStage
from okc.context.compatibility import EvidenceCompatibilityEngine
from okc.context.models import ExpansionAffordance, QueryContextEnvelope, QueryParameter, ParameterStatus
from okc.context.query_engine import QueryContextEngine
from okc.context.registry import ContextRegistry
from okc.context.snapshot_store import EvidenceSnapshotStore
from okc.models.knowledge_package import KnowledgePackage
from okc.context.package_adapter import extract_evidence_spans


class ContextOrchestrator:
    """Thin coordinator. No dimension logic, no evidence interpretation, no status mutation."""

    def __init__(
        self,
        registry: ContextRegistry,
        snapshot_store: Optional[EvidenceSnapshotStore] = None,
    ) -> None:
        self.registry = registry
        self.query_engine = QueryContextEngine(snapshot_store=snapshot_store)
        self.compatibility = EvidenceCompatibilityEngine(registry)
        self.answer_stage = AnswerStage(registry)
        self.snapshot_store = snapshot_store

    @staticmethod
    def _filter_spans_by_scope(
        spans: List[Dict[str, Any]],
        tenant_id: Optional[str],
        silo_id: Optional[str],
    ) -> List[Dict[str, Any]]:
        if tenant_id is None and silo_id is None:
            return spans
        filtered: List[Dict[str, Any]] = []
        for s in spans:
            prov = s.get("provenance") or {}
            if tenant_id is not None and prov.get("tenant_id") != tenant_id:
                continue
            if silo_id is not None and prov.get("silo_id") != silo_id:
                continue
            filtered.append(s)
        return filtered

    def process_query(
        self,
        query_id: str,
        package_ref: str,
        envelope_id: str,
        initial_parameters: Optional[Dict[str, QueryParameter]] = None,
        evidence_spans: Optional[List[Dict[str, Any]]] = None,
        package: Optional[KnowledgePackage] = None,
        retrieval_paths: Optional[Dict[str, str]] = None,
        conflicts: Optional[List[str]] = None,
        evidence_summary: Optional[Dict[str, List[str]]] = None,
        domain_rules: Optional[Dict[str, Dict[str, Any]]] = None,
        strict_permissions: bool = False,
        tenant_id: Optional[str] = None,
        silo_id: Optional[str] = None,
        relationships: Optional[List[Dict[str, Any]]] = None,
        llm_fn: Optional[Callable[[str, List[Dict[str, Any]]], str]] = None,
    ) -> tuple[QueryContextEnvelope, List[ExpansionAffordance], AnswerResult]:
        """Create envelope, request affordances from compatibility engine, produce answer.

        Enforces tenant_id / silo_id and permission boundaries before freezing
        EvidenceSnapshot records. Applies temporal supersession before conflict
        detection and answer production. Fails closed with zero LLM calls when
        no usable evidence remains.
        """
        if evidence_spans is None and package is not None:
            spans = extract_evidence_spans(
                package,
                strict_permissions=strict_permissions,
                tenant_id=tenant_id,
                silo_id=silo_id,
            )
        else:
            spans = self._filter_spans_by_scope(
                evidence_spans or [], tenant_id=tenant_id, silo_id=silo_id
            )

        # Temporal supersession (SUPERSEDES edges and explicit timestamps)
        active_spans, _superseded = self.compatibility.resolve_temporal_supersession(
            spans, relationships=relationships
        )

        evidence_refs = None
        if self.snapshot_store and active_spans:
            evidence_refs = [s.get("span_id") for s in active_spans if s.get("span_id")]
        envelope = self.query_engine.create_envelope(
            envelope_id=envelope_id,
            query_id=query_id,
            package_ref=package_ref,
            parameters=initial_parameters,
            evidence_refs=evidence_refs,
        )
        affordances = self.compatibility.generate_affordances(
            envelope, evidence_spans=active_spans, retrieval_paths=retrieval_paths or {}
        )
        # Auto-detect simple conflicts when caller does not supply them (C1 retention)
        if conflicts is None and active_spans:
            dim_ids = list(envelope.parameters.keys()) if envelope.parameters else None
            conflicts = self.compatibility.detect_simple_conflicts(active_spans, dim_ids)

        # Apply optional domain rules for C2 (preserve evidence; no silent winner)
        rule_resolutions: Dict[str, Dict[str, Any]] = {}
        remaining_conflicts = conflicts or []
        if domain_rules and conflicts and active_spans:
            rule_resolutions = self.compatibility.apply_simple_domain_rules(
                conflicts, active_spans, domain_rules
            )
            if rule_resolutions:
                updated_params = dict(envelope.parameters)
                for dim_id, res in rule_resolutions.items():
                    updated_params[dim_id] = QueryParameter(
                        dimension_id=dim_id,
                        status=ParameterStatus.RESOLVED,
                        value=res["resolved_value"],
                        source="domain_rule",
                    )
                envelope = self.query_engine.create_revision(envelope, updated_params)
                remaining_conflicts = [c for c in remaining_conflicts if c not in rule_resolutions]

        # Populate conflicting_refs automatically when conflicts exist and caller didn't supply summary
        effective_summary = evidence_summary
        if effective_summary is None and remaining_conflicts and active_spans:
            conflict_ids = [
                str(s.get("span_id") or s.get("id"))
                for s in active_spans
                if (s.get("span_id") or s.get("id"))
                and any(dim in (s.get("constraints") or {}) for dim in remaining_conflicts)
            ]
            if conflict_ids:
                effective_summary = {"conflicting": conflict_ids}

        # Fail-closed gate: zero LLM calls when no usable evidence spans exist
        if llm_fn is not None and active_spans:
            generated_text = llm_fn(query_id, active_spans)
            result = self.answer_stage.verify_and_produce(
                envelope=envelope,
                affordances=affordances,
                generated_text=generated_text,
                evidence_spans=active_spans,
                conflicts=remaining_conflicts,
                rule_resolutions=rule_resolutions,
            )
        else:
            result = self.answer_stage.produce(
                envelope,
                affordances=affordances,
                evidence_summary=effective_summary,
                conflicts=remaining_conflicts,
                rule_resolutions=rule_resolutions,
            )
        return envelope, affordances, result

    def apply_expansion(
        self,
        parent_envelope: QueryContextEnvelope,
        dimension_id: str,
        new_value: Any,
        evidence_refs: Optional[List[str]] = None,
    ) -> QueryContextEnvelope:
        """Apply an expansion by creating a new immutable revision (I-09)."""
        if evidence_refs and self.snapshot_store:
            return self.query_engine.promote_with_evidence(
                parent_envelope,
                dimension_id=dimension_id,
                evidence_value=new_value,
                evidence_refs=evidence_refs,
            )
        assumed = QueryParameter(
            dimension_id=dimension_id,
            status=ParameterStatus.MISSING,
            assumption=new_value,
            source="expansion",
        )
        return self.query_engine.create_revision(parent_envelope, {dimension_id: assumed})

    def answer_from_envelope(
        self,
        envelope: QueryContextEnvelope,
        evidence_spans: Optional[List[Dict[str, Any]]] = None,
        retrieval_paths: Optional[Dict[str, str]] = None,
        conflicts: Optional[List[str]] = None,
        evidence_summary: Optional[Dict[str, List[str]]] = None,
    ) -> AnswerResult:
        """Produce answer from an existing envelope revision (e.g. after apply_expansion)."""
        spans = evidence_spans or []
        affordances = self.compatibility.generate_affordances(
            envelope, evidence_spans=spans, retrieval_paths=retrieval_paths or {}
        )
        if conflicts is None and spans:
            dim_ids = list(envelope.parameters.keys()) if envelope.parameters else None
            conflicts = self.compatibility.detect_simple_conflicts(spans, dim_ids)
        return self.answer_stage.produce(
            envelope,
            affordances=affordances,
            evidence_summary=evidence_summary,
            conflicts=conflicts,
        )

    def retrieve_for_affordance(
        self,
        envelope: QueryContextEnvelope,
        affordance: ExpansionAffordance,
        package: Optional[KnowledgePackage] = None,
        extra_spans: Optional[List[Dict[str, Any]]] = None,
        strict_permissions: bool = False,
        tenant_id: Optional[str] = None,
        silo_id: Optional[str] = None,
    ) -> QueryContextEnvelope:
        """Coordinate retrieval for a RETRIEVABLE affordance."""
        if affordance.availability != "retrievable":
            raise ValueError("retrieve_for_affordance only accepts RETRIEVABLE affordances")
        if affordance.source_envelope_id != envelope.envelope_id or affordance.source_revision != envelope.revision:
            raise ValueError("affordance does not match envelope revision")

        spans = self._filter_spans_by_scope(
            extra_spans or [], tenant_id=tenant_id, silo_id=silo_id
        )
        if package is not None:
            spans = extract_evidence_spans(
                package,
                strict_permissions=strict_permissions,
                tenant_id=tenant_id,
                silo_id=silo_id,
            ) + spans
        relevant = [s for s in spans if s.get("span_id")]
        if not relevant:
            raise ValueError("no retrievable evidence spans available")

        evidence_refs = [s["span_id"] for s in relevant]
        evidence_value = affordance.target_value
        for s in relevant:
            constraints = s.get("constraints") or {}
            if affordance.dimension_id in constraints:
                evidence_value = constraints[affordance.dimension_id]
                break

        if not self.snapshot_store:
            raise ValueError("snapshot store required for retrieval path")

        return self.query_engine.promote_with_evidence(
            envelope,
            dimension_id=affordance.dimension_id,
            evidence_value=evidence_value,
            evidence_refs=evidence_refs,
        )

    def confirm_parameter(
        self,
        envelope: QueryContextEnvelope,
        dimension_id: str,
        confirmed_value: Any,
    ) -> QueryContextEnvelope:
        """Explicit user confirmation of a parameter."""
        return self.query_engine.promote_with_user_confirmation(
            envelope,
            dimension_id=dimension_id,
            confirmed_value=confirmed_value,
        )
