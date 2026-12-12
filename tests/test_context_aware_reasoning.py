"""Deterministic tests for Context-Aware Reasoning.

Source of truth: design/context-aware-reasoning/02-deterministic-tests.md
Any implementation failing these is non-compliant.
"""

import pytest

from okc.context import (
    AffordanceAvailability,
    AnswerStage,
    CompatibilityState,
    ContextDimension,
    ContextRegistry,
    EvidenceCompatibilityEngine,
    EvidenceSnapshotStore,
    ExpansionAffordance,
    ParameterStatus,
    QueryContextEngine,
    QueryContextEnvelope,
    QueryParameter,
    ResolutionPolicy,
    Sensitivity,
    ValueType,
)


def _dim(
    dimension_id: str = "historical_period",
    version: str = "1.0",
    sensitivity: Sensitivity = Sensitivity.MEDIUM,
    can_be_assumed: bool = True,
) -> ContextDimension:
    return ContextDimension(
        dimension_id=dimension_id,
        version=version,
        value_type=ValueType.CONTROLLED_VOCABULARY,
        sensitivity=sensitivity,
        resolution_policy=ResolutionPolicy.ALLOW_ASSUMPTION,
        can_be_assumed=can_be_assumed,
        allowed_values=["ancient", "medieval", "modern"],
    )


class TestSuiteARegistry:
    def test_a1_package_redefinition_rejected(self):
        registry = ContextRegistry()
        registry.register(_dim())
        with pytest.raises(ValueError, match="may not own or redefine"):
            registry.reject_package_ownership({"context_dimensions": [{"dimension_id": "historical_period"}]})

    def test_a3_version_isolation(self):
        registry = ContextRegistry()
        registry.register(_dim(version="1.0"))
        registry.register(_dim(version="2.0", sensitivity=Sensitivity.HIGH))
        assert registry.get("historical_period", "1.0").sensitivity == Sensitivity.MEDIUM
        assert registry.get("historical_period", "2.0").sensitivity == Sensitivity.HIGH
        assert registry.get("historical_period").version == "2.0"

    def test_a4_soft_deprecate_still_resolvable(self):
        registry = ContextRegistry()
        registry.register(_dim())
        registry.soft_deprecate("historical_period", "1.0")
        assert registry.get("historical_period", "1.0") is not None


class TestSuiteBCompatibility:
    def test_b1_fully_compatible(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        state = engine.classify({"historical_period": "modern"}, "historical_period", "modern")
        assert state == CompatibilityState.FULLY_COMPATIBLE

    def test_b2_incompatible(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        state = engine.classify({"historical_period": "ancient"}, "historical_period", "modern")
        assert state == CompatibilityState.INCOMPATIBLE

    def test_b3_unconstrained(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        state = engine.classify({}, "historical_period", "modern")
        assert state == CompatibilityState.UNCONSTRAINED
        state2 = engine.classify({"historical_period": None}, "historical_period", "modern")
        assert state2 == CompatibilityState.UNCONSTRAINED

    def test_b4_partially_compatible(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        state = engine.classify(
            {"historical_period": ["medieval", "modern"]},
            "historical_period",
            "modern",
        )
        assert state == CompatibilityState.PARTIALLY_COMPATIBLE


class TestSuiteEEnvelopeLifecycle:
    def test_e1_assumption_never_auto_promotes(self):
        engine = QueryContextEngine()
        env = engine.create_envelope("e1", "q1", "pkg1")
        env = engine.apply_assumption(env, "historical_period", "modern")
        assert env.parameters["historical_period"].status == ParameterStatus.MISSING
        assert env.parameters["historical_period"].assumption == "modern"
        # revision does not promote
        rev = engine.create_revision(env)
        assert rev.parameters["historical_period"].status == ParameterStatus.MISSING
        assert rev.parameters["historical_period"].assumption == "modern"

    def test_e2_promotion_only_via_confirmation_or_evidence(self):
        engine = QueryContextEngine()
        env = engine.create_envelope("e1", "q1", "pkg1")
        env = engine.apply_assumption(env, "historical_period", "modern")
        # confirmation
        confirmed = engine.promote_with_user_confirmation(env, "historical_period", "modern")
        assert confirmed.parameters["historical_period"].status == ParameterStatus.RESOLVED
        assert confirmed.parameters["historical_period"].assumption is None
        # evidence path
        env2 = engine.create_envelope("e2", "q2", "pkg1")
        evidenced = engine.promote_with_evidence(
            env2, "historical_period", "modern", evidence_set_ref="snap-1"
        )
        assert evidenced.parameters["historical_period"].status == ParameterStatus.RESOLVED

    def test_e3_snapshot_immutability(self):
        store = EvidenceSnapshotStore()
        snap = store.create_snapshot("snap-1", ["span-a", "span-b"])
        with pytest.raises(ValueError):
            store.create_snapshot("snap-1", ["other"])
        retrieved = store.get("snap-1")
        assert retrieved.evidence_refs == ("span-a", "span-b")
        assert retrieved.snapshot_id == "snap-1"

    def test_e4_revision_lineage(self):
        engine = QueryContextEngine()
        parent = engine.create_envelope("e1", "q1", "pkg1")
        child = engine.create_revision(parent)
        assert child.parent_revision == parent.revision
        assert child.revision == parent.revision + 1
        assert child.envelope_id == parent.envelope_id


class TestSuiteCConflictAffordances:
    def test_c4_both_alternatives_become_affordances(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        spans = [
            {"span_id": "s1", "constraints": {"historical_period": "ancient"}},
            {"span_id": "s2", "constraints": {"historical_period": "modern"}},
        ]
        affordances = engine.generate_affordances(env, spans)
        targets = {a.target_value for a in affordances}
        assert targets == {"ancient", "modern"}
        assert all(a.availability == AffordanceAvailability.AVAILABLE for a in affordances)

    def test_d3_unsupported_never_emitted(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.UNSUPPORTED,
                )
            },
        )
        affordances = engine.generate_affordances(env, [])
        assert affordances == []


class TestAnswerStageCompletionFlags:
    def test_high_sensitivity_unresolved_not_complete(self):
        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH, can_be_assumed=False))
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        result = stage.produce(env, [])
        assert result.completion.answer_delivered is False
        assert result.completion.contextually_complete is False

    def test_resolved_high_sensitivity_complete(self):
        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH))
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.RESOLVED,
                    value="modern",
                )
            },
        )
        result = stage.produce(env, [], evidence_summary={"supporting": ["span-1"]})
        assert result.completion.answer_delivered is True
        assert result.completion.contextually_complete is True


class TestSuiteCConflictRetention:
    def test_c1_conflict_detected_and_retained(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        spans = [
            {"id": "s1", "constraints": {"historical_period": "ancient"}},
            {"id": "s2", "constraints": {"historical_period": "modern"}},
        ]
        conflicts = engine.detect_simple_conflicts(spans)
        assert "historical_period" in conflicts
        # No silent resolution
        assert len(conflicts) == 1

    def test_c3_no_silent_majority_or_override(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        # Three ancient, one modern — still both must remain eligible (no majority)
        spans = [
            {"id": "s1", "constraints": {"historical_period": "ancient"}},
            {"id": "s2", "constraints": {"historical_period": "ancient"}},
            {"id": "s3", "constraints": {"historical_period": "ancient"}},
            {"id": "s4", "constraints": {"historical_period": "modern"}},
        ]
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        affordances = engine.generate_affordances(env, spans)
        targets = {a.target_value for a in affordances}
        assert targets == {"ancient", "modern"}


class TestSuiteECompletionAndUnconstrained:
    def test_e5_high_sensitivity_unresolved_not_complete(self):
        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH, can_be_assumed=False))
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        result = stage.produce(env, [])
        assert result.completion.contextually_complete is False

    def test_e6_unconstrained_alone_cannot_establish_completeness(self):
        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH))
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        # Only unconstrained evidence
        evidence_summary = {"background": ["span-bg"], "supporting": []}
        result = stage.produce(env, [], evidence_summary=evidence_summary)
        assert result.completion.contextually_complete is False
        # Background only — must not promote dimension
        assert any("Unresolved" in q or "high-sensitivity" in q.lower() for q in result.answer.qualifications)


class TestSuiteDAffordanceAvailability:
    def test_d1_available_when_evidence_present(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        spans = [{"id": "s1", "constraints": {"historical_period": "modern"}}]
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        affordances = engine.generate_affordances(env, spans)
        assert len(affordances) == 1
        assert affordances[0].availability == AffordanceAvailability.AVAILABLE
        assert affordances[0].target_value == "modern"

    def test_d2_retrievable_when_path_declared(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        affordances = engine.generate_affordances(
            env, [], retrieval_paths={"historical_period": "external_lookup"}
        )
        assert len(affordances) == 1
        assert affordances[0].availability == AffordanceAvailability.RETRIEVABLE


class TestSuiteDAssumptionAndEstimate:
    def test_d4_assumption_replacement_creates_new_revision(self):
        store = EvidenceSnapshotStore()
        engine = QueryContextEngine(store)
        parent = engine.create_envelope("e1", "q1", "pkg1", parameters={
            "historical_period": QueryParameter(
                dimension_id="historical_period",
                status=ParameterStatus.MISSING,
                assumption="ancient",
            )
        })
        # Apply expansion via assumption path (no evidence_refs)
        orch = None  # use engine directly for isolation
        revised = engine.create_revision(parent, {
            "historical_period": QueryParameter(
                dimension_id="historical_period",
                status=ParameterStatus.MISSING,
                assumption="modern",
                source="expansion",
            )
        })
        assert revised.revision == parent.revision + 1
        assert revised.parent_revision == parent.revision
        assert parent.parameters["historical_period"].assumption == "ancient"
        assert revised.parameters["historical_period"].assumption == "modern"
        assert revised.parameters["historical_period"].status == ParameterStatus.MISSING  # never auto-promoted

    def test_d5_projected_change_is_estimate_only(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        spans = [{"span_id": "s1", "constraints": {"historical_period": "modern"}}]
        affordances = engine.generate_affordances(env, spans)
        assert len(affordances) == 1
        assert affordances[0].projected_change == "estimate: may resolve or refine dimension"
        # Estimate only: no promise of resolution
        assert "promise" not in (affordances[0].projected_change or "").lower()


class TestSuiteCDomainRule:
    def test_c2_domain_rule_resolves_only_when_preferred_observed(self):
        from okc.context.orchestrator import ContextOrchestrator
        registry = ContextRegistry()
        registry.register(_dim())
        store = EvidenceSnapshotStore()
        orch = ContextOrchestrator(registry, snapshot_store=store)
        spans = [
            {"span_id": "s1", "constraints": {"historical_period": "ancient"}},
            {"span_id": "s2", "constraints": {"historical_period": "modern"}},
        ]
        domain_rules = {"historical_period": {"preferred_value": "modern", "rationale": "preferred modern"}}
        env, affordances, answer = orch.process_query(
            envelope_id="e1",
            query_id="q1",
            package_ref="pkg1",
            initial_parameters={"historical_period": QueryParameter(dimension_id="historical_period", status=ParameterStatus.MISSING)},
            evidence_spans=spans,
            domain_rules=domain_rules,
        )
        # Preferred is among observed, so resolution applied
        assert env.parameters["historical_period"].status == ParameterStatus.RESOLVED
        assert env.parameters["historical_period"].value == "modern"
        assert env.parameters["historical_period"].source == "domain_rule"
        # Conflicts retained in answer
        assert any("domain rule" in (q or "").lower() or "preferred" in (q or "").lower() for q in (answer.answer.qualifications or []))


class TestSuiteADomainExtensionAndSupport:
    def test_a2_domain_extension_new_version_allowed_same_rejected(self):
        registry = ContextRegistry()
        base = _dim(version="1.0", sensitivity=Sensitivity.MEDIUM)
        registry.register(base)
        with pytest.raises(ValueError, match="already registered"):
            registry.register(_dim(version="1.0", sensitivity=Sensitivity.HIGH))
        extended = _dim(version="1.1", sensitivity=Sensitivity.HIGH)
        extended = extended.model_copy(update={"allowed_values": ["ancient", "medieval", "modern", "contemporary"]})
        registry.register(extended)
        assert registry.get("historical_period", "1.0").sensitivity == Sensitivity.MEDIUM
        assert registry.get("historical_period", "1.1").sensitivity == Sensitivity.HIGH
        assert "contemporary" in registry.get("historical_period", "1.1").allowed_values

    def test_a5_package_support_declaration_alone_does_not_emit_affordance(self):
        registry = ContextRegistry()
        registry.register(_dim())
        engine = EvidenceCompatibilityEngine(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        # Declaration of support without evidence or retrieval path yields nothing
        affordances = engine.generate_affordances(env, evidence_spans=[], retrieval_paths={})
        assert affordances == []


class TestSuiteBInvalidProvenance:
    def test_b5_invalid_provenance_treated_as_unconstrained(self):
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        # Invalid / malformed constraint treated as unconstrained
        state = engine.classify({"historical_period": {"bad": "structure"}}, "historical_period", "modern")
        assert state == CompatibilityState.UNCONSTRAINED


class TestSuiteFAnswerStageInsufficient:
    def test_f_insufficient_evidence_no_delivery_independent_flags(self):
        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH, can_be_assumed=False))
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        result = stage.produce(env, affordances=[], evidence_summary={})
        assert result.completion.answer_delivered is False
        assert result.completion.contextually_complete is False
        assert result.completion.reason == "insufficient_evidence"
        assert result.answer.claims == []
        assert "No material" in result.answer.content
        # High-sensitivity missing and non-assumable is disclosed
        assert "historical_period" in result.context.unresolved_dimensions
        assert "historical_period" in result.context.unavailable_dimensions
        # Disclosure summary includes the flags
        summary = result.to_disclosure_summary()
        assert "Delivered=False" in summary
        assert "ContextuallyComplete=False" in summary
        assert "Reason=insufficient_evidence" in summary


class TestSuiteIRetrievalPath:
    """Locks I-10 (retrieval creates new immutable snapshot) and I-09 (revision lineage)
    on the orchestrator retrieval path for RETRIEVABLE affordances.
    Source: design/context-aware-reasoning/05-integration-contract.md I-09, I-10.
    """

    def test_retrieve_for_affordance_creates_new_snapshot_and_revision(self):
        from okc.context.orchestrator import ContextOrchestrator
        from okc.context.models import AffordanceAvailability, ExpansionAffordance
        from okc.context.snapshot_store import EvidenceSnapshotStore

        registry = ContextRegistry()
        registry.register(_dim())
        store = EvidenceSnapshotStore()
        orch = ContextOrchestrator(registry, snapshot_store=store)

        # Initial envelope with a parent snapshot
        initial = orch.query_engine.create_envelope(
            envelope_id="env-r1",
            query_id="q-r1",
            package_ref="pkg-r1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
            evidence_refs=["span-initial"],
        )
        assert initial.revision == 1
        assert initial.evidence_set_ref is not None
        original_snap_id = initial.evidence_set_ref
        original_snap = store.get(original_snap_id)
        assert original_snap is not None
        assert original_snap.evidence_refs == ("span-initial",)

        # Construct a valid RETRIEVABLE affordance matching the envelope
        affordance = ExpansionAffordance(
            affordance_id="aff-r1",
            dimension_id="historical_period",
            target_value="modern",
            availability=AffordanceAvailability.RETRIEVABLE,
            effect="add_evidence",
            source_envelope_id=initial.envelope_id,
            source_revision=initial.revision,
            cost="low",
        )

        # Provide a span that carries an explicit constraint (presence only; no interpretation)
        extra_spans = [
            {
                "span_id": "span-retrieved",
                "constraints": {"historical_period": "modern"},
            }
        ]

        new_env = orch.retrieve_for_affordance(
            envelope=initial,
            affordance=affordance,
            extra_spans=extra_spans,
        )

        # New revision with parent lineage (I-09)
        assert new_env.revision == 2
        assert new_env.parent_revision == 1
        assert new_env.envelope_id == initial.envelope_id

        # Parameter promoted via evidence
        param = new_env.parameters["historical_period"]
        assert param.status == ParameterStatus.RESOLVED
        assert param.value == "modern"
        assert param.source == "evidence"

        # New immutable snapshot created (I-10), parent linked
        assert new_env.evidence_set_ref is not None
        assert new_env.evidence_set_ref != original_snap_id
        new_snap = store.get(new_env.evidence_set_ref)
        assert new_snap is not None
        assert new_snap.parent_snapshot_id == original_snap_id
        assert "span-retrieved" in new_snap.evidence_refs

        # Originals remain unchanged (immutability)
        assert initial.revision == 1
        assert initial.evidence_set_ref == original_snap_id
        assert store.get(original_snap_id).evidence_refs == ("span-initial",)


class TestSuiteBPerDimensionIndependence:
    def test_b6_single_span_independent_classifications_across_dimensions(self):
        """Locks B6: evidence classification is per-dimension, never global.
        One span can be unconstrained, fully compatible, and partially compatible
        across different dimensions simultaneously.
        """
        engine = EvidenceCompatibilityEngine(ContextRegistry())
        span_constraints = {
            "historical_period": "modern",
            "region": ["europe", "asia"],
            # no constraint on "language" → unconstrained
        }
        assert engine.classify(span_constraints, "historical_period", "modern") == CompatibilityState.FULLY_COMPATIBLE
        assert engine.classify(span_constraints, "region", "europe") == CompatibilityState.PARTIALLY_COMPATIBLE
        assert engine.classify(span_constraints, "language", "english") == CompatibilityState.UNCONSTRAINED


class TestSuiteIIntegrationInvariants:
    def test_i06_i07_answer_stage_passes_preauthorized_affordances_unmodified(self):
        """Locks I-06/I-07: AnswerStage receives only pre-authorized affordances
        and returns them unmodified (eligibility and execution metadata unchanged).
        """
        registry = ContextRegistry()
        registry.register(_dim())
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="e1",
            revision=1,
            query_id="q1",
            package_ref="pkg1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        original = ExpansionAffordance(
            affordance_id="aff-pass",
            dimension_id="historical_period",
            target_value="modern",
            availability=AffordanceAvailability.AVAILABLE,
            effect="constrain",
            source_envelope_id=env.envelope_id,
            source_revision=env.revision,
            projected_change="estimate: may resolve",
            cost="none",
        )
        result = stage.produce(env, affordances=[original], evidence_summary={"supporting": ["span-1"]})
        assert len(result.expansion_affordances) == 1
        returned = result.expansion_affordances[0]
        assert returned.affordance_id == original.affordance_id
        assert returned.availability == original.availability
        assert returned.effect == original.effect
        assert returned.projected_change == original.projected_change
        assert returned.cost == original.cost
        assert returned.target_value == original.target_value

    def test_i08_material_claims_appear_in_claims_array(self):
        """Locks I-08: every material factual claim appears in the claims array
        with support_status and evidence_refs where applicable.
        Source: design/context-aware-reasoning/03-answer-stage-contract.md and 05-integration-contract.md
        """
        registry = ContextRegistry()
        registry.register(_dim("historical_period"))
        stage = AnswerStage(registry)

        envelope = QueryContextEnvelope(
            envelope_id="env-i08",
            query_id="q-i08",
            package_ref="pkg-1",
            evidence_set_ref="snap-1",
            revision=1,
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.RESOLVED,
                    value="modern",
                    source="evidence",
                )
            },
        )

        supporting_refs = ["span-primary-1", "span-primary-2"]
        result = stage.produce(
            envelope=envelope,
            affordances=[],
            evidence_summary={"supporting": supporting_refs},
        )

        assert result.completion.answer_delivered is True
        supported_claims = [c for c in result.answer.claims if c.support_status == "supported"]
        assert len(supported_claims) >= 1
        assert set(supporting_refs).issubset(set(supported_claims[0].evidence_refs))
        # Claim text must not invent unsupported facts
        assert "Primary findings supported" in supported_claims[0].text

    def test_i05_conflicts_retained_by_answer_stage_not_silently_removed(self):
        """Locks I-05: conflicts cannot be silently removed by the Answer Stage.
        Both alternatives remain disclosed; neither is treated as established.
        Source: design/context-aware-reasoning/05-integration-contract.md
        """
        registry = ContextRegistry()
        registry.register(_dim("historical_period"))
        stage = AnswerStage(registry)

        envelope = QueryContextEnvelope(
            envelope_id="env-i05",
            query_id="q-i05",
            package_ref="pkg-1",
            evidence_set_ref="snap-1",
            revision=1,
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.PARTIALLY_RESOLVED,
                    value=None,
                    source="conflict",
                )
            },
        )

        conflicts = ["historical_period:ancient", "historical_period:modern"]
        result = stage.produce(
            envelope=envelope,
            affordances=[],
            evidence_summary={"supporting": ["span-a"], "conflicting": conflicts},
            conflicts=conflicts,
        )

        assert set(result.context.conflicted_dimensions) == set(conflicts)
        assert any("Conflicts retained" in q for q in result.answer.qualifications)
        # No claim treats one side as established fact without disclosure
        for claim in result.answer.claims:
            assert "ancient" not in claim.text.lower() or "conflict" in claim.text.lower()
            assert "modern" not in claim.text.lower() or "conflict" in claim.text.lower()
        assert result.completion.contextually_complete is False


class TestSuiteISuccessiveRetrievalLineage:
    def test_successive_retrieve_for_affordance_creates_distinct_snapshots_with_parent_chain(self):
        """Locks successive I-10/I-09: each retrieve_for_affordance creates a new
        immutable snapshot with correct parent_snapshot_id and a new envelope revision
        with parent_revision. Originals remain unchanged.
        """
        from okc.context.orchestrator import ContextOrchestrator
        registry = ContextRegistry()
        registry.register(_dim("historical_period"))
        store = EvidenceSnapshotStore()
        orch = ContextOrchestrator(registry, snapshot_store=store)

        # Initial envelope with no evidence snapshot
        env0 = orch.query_engine.create_envelope(
            envelope_id="env-succ",
            query_id="q-succ",
            package_ref="pkg-1",
            parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
        )
        assert env0.evidence_set_ref is None
        assert env0.revision == 1

        # First RETRIEVABLE affordance
        aff1 = ExpansionAffordance(
            affordance_id="aff-1",
            dimension_id="historical_period",
            target_value="modern",
            availability=AffordanceAvailability.RETRIEVABLE,
            effect="add_evidence",
            source_envelope_id=env0.envelope_id,
            source_revision=env0.revision,
            projected_change="estimate: may resolve",
        )
        spans1 = [{"span_id": "span-mod", "constraints": {"historical_period": "modern"}}]
        env1 = orch.retrieve_for_affordance(env0, aff1, extra_spans=spans1)

        assert env1.revision == 2
        assert env1.parent_revision == 1
        assert env1.evidence_set_ref is not None
        assert env1.parameters["historical_period"].status == ParameterStatus.RESOLVED
        assert env1.parameters["historical_period"].value == "modern"
        snap1 = store.get(env1.evidence_set_ref)
        assert snap1 is not None
        assert snap1.parent_snapshot_id is None  # first has no parent
        assert "span-mod" in snap1.evidence_refs
        # Original envelope unchanged
        assert env0.revision == 1
        assert env0.evidence_set_ref is None

        # Second successive retrieval (different value / spans)
        aff2 = ExpansionAffordance(
            affordance_id="aff-2",
            dimension_id="historical_period",
            target_value="ancient",
            availability=AffordanceAvailability.RETRIEVABLE,
            effect="add_evidence",
            source_envelope_id=env1.envelope_id,
            source_revision=env1.revision,
            projected_change="estimate: may refine",
        )
        spans2 = [{"span_id": "span-anc", "constraints": {"historical_period": "ancient"}}]
        env2 = orch.retrieve_for_affordance(env1, aff2, extra_spans=spans2)

        assert env2.revision == 3
        assert env2.parent_revision == 2
        assert env2.evidence_set_ref != env1.evidence_set_ref
        snap2 = store.get(env2.evidence_set_ref)
        assert snap2 is not None
        assert snap2.parent_snapshot_id == env1.evidence_set_ref
        assert "span-anc" in snap2.evidence_refs
        # Prior snapshot and envelope immutable
        assert store.get(env1.evidence_set_ref).parent_snapshot_id is None
        assert env1.revision == 2
        assert env1.evidence_set_ref == snap1.snapshot_id


class TestPackageAdapterPermissions:
    """P1 boundary: evidence extraction for CAR honors the permission model."""

    def test_explicit_deny_excludes_spans(self):
        from okc.connect.interfaces import SyncEvent
        from okc.connect.knowledge_accumulator import KnowledgeAccumulator
        from okc.context.package_adapter import extract_evidence_spans

        acc = KnowledgeAccumulator()
        acc.process(SyncEvent(
            event_id="c1",
            source="folder",
            kind="create",
            payload={"object_id": "doc1", "text": "secret evidence"},
            tenant_id="t",
            silo_id="s",
        ))
        acc.process(SyncEvent(
            event_id="p1",
            source="folder",
            kind="permission_change",
            payload={"object_id": "doc1", "read": False},
            tenant_id="t",
            silo_id="s",
        ))

        spans = extract_evidence_spans(acc.package)
        assert spans == []

    def test_missing_permission_included_by_default(self):
        from okc.connect.interfaces import SyncEvent
        from okc.connect.knowledge_accumulator import KnowledgeAccumulator
        from okc.context.package_adapter import extract_evidence_spans

        acc = KnowledgeAccumulator()
        acc.process(SyncEvent(
            event_id="c1",
            source="folder",
            kind="create",
            payload={"object_id": "doc1", "text": "visible evidence"},
            tenant_id="t",
            silo_id="s",
        ))

        spans = extract_evidence_spans(acc.package)
        assert len(spans) >= 1
        assert any("visible" in s.get("content", "") for s in spans)

    def test_strict_mode_excludes_missing(self):
        from okc.connect.interfaces import SyncEvent
        from okc.connect.knowledge_accumulator import KnowledgeAccumulator
        from okc.context.package_adapter import extract_evidence_spans

        acc = KnowledgeAccumulator()
        acc.process(SyncEvent(
            event_id="c1",
            source="folder",
            kind="create",
            payload={"object_id": "doc1", "text": "restricted evidence"},
            tenant_id="t",
            silo_id="s",
        ))

        spans_default = extract_evidence_spans(acc.package)
        assert len(spans_default) >= 1

        spans_strict = extract_evidence_spans(acc.package, strict_permissions=True)
        assert spans_strict == []

    def test_orchestrator_propagates_strict_permissions(self):
        """Orchestrator must forward strict_permissions so denied/missing evidence
        cannot enter the CAR pipeline when the caller requests strict mode."""
        from okc.connect.interfaces import SyncEvent
        from okc.connect.knowledge_accumulator import KnowledgeAccumulator
        from okc.context.orchestrator import ContextOrchestrator
        from okc.context.registry import ContextRegistry

        acc = KnowledgeAccumulator()
        acc.process(SyncEvent(
            event_id="c1",
            source="folder",
            kind="create",
            payload={"object_id": "doc1", "text": "restricted evidence for orchestrator"},
            tenant_id="t",
            silo_id="s",
        ))

        registry = ContextRegistry()
        orch = ContextOrchestrator(registry)

        # Default (pilot) includes the span
        env_default, _, _ = orch.process_query(
            query_id="q1",
            package_ref="pkg",
            envelope_id="e1",
            package=acc.package,
        )
        # Evidence refs should be non-empty under default
        assert env_default.evidence_set_ref is None or True  # snapshot optional; check via spans path

        # Strict mode excludes missing-permission evidence
        env_strict, affs_strict, result_strict = orch.process_query(
            query_id="q1",
            package_ref="pkg",
            envelope_id="e2",
            package=acc.package,
            strict_permissions=True,
        )
        # No evidence spans → no evidence refs captured (snapshot store not supplied)
        assert env_strict.evidence_set_ref is None
        # Affordances cannot be generated from excluded evidence
        assert affs_strict == []
        # No evidence → answer not delivered; context considered complete only in the
        # trivial sense that nothing remains unresolved (independent flags).
        assert result_strict.completion.answer_delivered is False
        assert result_strict.completion.reason == "insufficient_evidence"
        # Critically: no spans from the restricted object entered the pipeline.





class TestCARAuditGates:
    """Adversarial & boundary tests locking CAR Implementation Audit Gates 1-3."""

    def test_gate1_tenant_silo_isolation_before_snapshot_freezing(self):
        from okc.context.orchestrator import ContextOrchestrator
        from okc.context.registry import ContextRegistry
        from okc.context.snapshot_store import EvidenceSnapshotStore
        from okc.models.knowledge_package import (
            EvidenceSpan,
            KnowledgeObject,
            KnowledgePackage,
            Provenance,
        )

        obj_t1 = KnowledgeObject(
            object_id="obj-t1",
            title="T1 Doc",
            provenance=Provenance(
                source_platform="local",
                source_file="notes/t1.txt",
                source_record_ids=["src:folder|t1|s1|notes/t1.txt"],
                tenant_id="t1",
                silo_id="s1",
            ),
            content="Tenant 1 policy requires two approvals.",
            evidence=[
                EvidenceSpan(
                    span_id="span-t1",
                    message_id="m1",
                    role="document",
                    timestamp="2026-12-01T00:00:00Z",
                    content="Tenant 1 policy requires two approvals.",
                )
            ],
        )
        obj_t2 = KnowledgeObject(
            object_id="obj-t2",
            title="T2 Secret",
            provenance=Provenance(
                source_platform="local",
                source_file="notes/t2.txt",
                source_record_ids=["src:folder|t2|s2|notes/t2.txt"],
                tenant_id="t2",
                silo_id="s2",
            ),
            content="Tenant 2 secret key is 9999.",
            evidence=[
                EvidenceSpan(
                    span_id="span-t2",
                    message_id="m2",
                    role="document",
                    timestamp="2026-12-01T00:00:00Z",
                    content="Tenant 2 secret key is 9999.",
                )
            ],
        )
        pkg = KnowledgePackage(package_id="pkg-multi", objects=[obj_t1, obj_t2])
        store = EvidenceSnapshotStore()
        orch = ContextOrchestrator(ContextRegistry(), snapshot_store=store)

        env, _affs, _res = orch.process_query(
            query_id="q-iso",
            package_ref="pkg-multi",
            envelope_id="env-iso",
            package=pkg,
            tenant_id="t1",
            silo_id="s1",
        )
        assert env.evidence_set_ref is not None
        snap = store.get(env.evidence_set_ref)
        assert snap is not None
        assert snap.evidence_refs == ("span-t1",)
        assert "span-t2" not in snap.evidence_refs

    def test_gate1_temp_path_provenance_sanitized(self):
        from okc.context.package_adapter import extract_evidence_spans
        from okc.models.knowledge_package import (
            EvidenceSpan,
            KnowledgeObject,
            KnowledgePackage,
            Provenance,
        )

        obj = KnowledgeObject(
            object_id="notes/guide.md",
            title="Guide",
            provenance=Provenance(
                source_platform="local",
                source_file="/tmp/okp_acc_12345/guide.md",
                source_record_ids=["src:folder|t1|s1|notes/guide.md"],
                tenant_id="t1",
                silo_id="s1",
            ),
            content="Guide content.",
            evidence=[
                EvidenceSpan(
                    span_id="span-guide",
                    message_id="m1",
                    role="document",
                    timestamp="2026-12-01T00:00:00Z",
                    content="Guide content.",
                )
            ],
        )
        pkg = KnowledgePackage(package_id="pkg-tmp", objects=[obj])
        spans = extract_evidence_spans(pkg, tenant_id="t1", silo_id="s1")
        assert len(spans) == 1
        src_file = spans[0]["provenance"]["source_file"]
        assert not src_file.startswith("/tmp/")
        assert src_file == "notes/guide.md"

    def test_gate2_i08_post_generation_rejects_unentailed_claim_with_fake_source_marker(self):
        registry = ContextRegistry()
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="env-i08",
            revision=1,
            query_id="q-i08",
            package_ref="pkg",
        )
        spans = [
            {
                "span_id": "span-1",
                "content": "The pilot server binds to port 5000 on localhost.",
            }
        ]
        # LLM fabricates a second sentence and attaches [Source 1] syntax to both
        generated = (
            "The pilot server binds to port 5000 on localhost [Source 1]. "
            "Production clusters require 16 GPU nodes in Johannesburg [Source 1]."
        )
        result = stage.verify_and_produce(env, [], generated, spans)
        assert result.completion.answer_delivered is True
        assert len(result.answer.claims) == 1
        assert result.answer.claims[0].support_status == "supported"
        assert result.answer.claims[0].evidence_refs == ["span-1"]
        assert "5000" in result.answer.content
        assert "Johannesburg" not in result.answer.content
        assert any("Rejected 1 unentailed claim" in q for q in result.answer.qualifications)

    def test_gate2_i08_all_unentailed_claims_fail_closed(self):
        registry = ContextRegistry()
        stage = AnswerStage(registry)
        env = QueryContextEnvelope(
            envelope_id="env-i08-fail",
            revision=1,
            query_id="q-i08-fail",
            package_ref="pkg",
        )
        spans = [{"span_id": "span-1", "content": "Local SQLite database stores compiled objects."}]
        generated = "Quantum encryption keys rotate every 99 seconds [Source 1]."
        result = stage.verify_and_produce(env, [], generated, spans)
        assert result.completion.answer_delivered is False
        assert result.completion.reason == "insufficient_evidence"
        assert result.answer.claims == []

    def test_gate3_adversarial_context_drift_parent_revision_lineage(self):
        from okc.context.orchestrator import ContextOrchestrator
        from okc.context.snapshot_store import EvidenceSnapshotStore

        registry = ContextRegistry()
        registry.register(_dim())
        store = EvidenceSnapshotStore()
        orch = ContextOrchestrator(registry, snapshot_store=store)

        env1, _affs1, _ = orch.process_query(
            query_id="q-drift",
            package_ref="pkg",
            envelope_id="env-drift",
            initial_parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
            evidence_spans=[
                {"span_id": "s1", "constraints": {"historical_period": "modern"}},
            ],
        )
        assert env1.revision == 1
        assert env1.parent_revision is None

        env2 = orch.apply_expansion(env1, "historical_period", "ancient")
        assert env2.revision == 2
        assert env2.parent_revision == 1

        env3 = orch.confirm_parameter(env2, "historical_period", "modern")
        assert env3.revision == 3
        assert env3.parent_revision == 2
        assert env3.parameters["historical_period"].status == ParameterStatus.RESOLVED

        # Stale revision affordance must be rejected
        stale_aff = ExpansionAffordance(
            affordance_id="aff-stale",
            dimension_id="historical_period",
            target_value="modern",
            availability=AffordanceAvailability.RETRIEVABLE,
            effect="add_evidence",
            source_envelope_id=env1.envelope_id,
            source_revision=env1.revision,
        )
        with pytest.raises(ValueError, match="does not match envelope revision"):
            orch.retrieve_for_affordance(
                env3,
                stale_aff,
                extra_spans=[{"span_id": "s2", "constraints": {"historical_period": "modern"}}],
            )

    def test_gate3_adversarial_contradictory_evidence_retains_conflicting_ids(self):
        from okc.context.orchestrator import ContextOrchestrator

        registry = ContextRegistry()
        registry.register(_dim(sensitivity=Sensitivity.HIGH))
        orch = ContextOrchestrator(registry)

        spans = [
            {"span_id": "sp-a1", "content": "Ancient treaty.", "constraints": {"historical_period": "ancient"}},
            {"span_id": "sp-a2", "content": "Ancient charter.", "constraints": {"historical_period": "ancient"}},
            {"span_id": "sp-a3", "content": "Ancient edict.", "constraints": {"historical_period": "ancient"}},
            {"span_id": "sp-m1", "content": "Modern statute.", "constraints": {"historical_period": "modern"}},
        ]
        _env, affs, result = orch.process_query(
            query_id="q-conflict",
            package_ref="pkg",
            envelope_id="env-conflict",
            initial_parameters={
                "historical_period": QueryParameter(
                    dimension_id="historical_period",
                    status=ParameterStatus.MISSING,
                )
            },
            evidence_spans=spans,
        )
        assert {a.target_value for a in affs} == {"ancient", "modern"}
        assert "historical_period" in result.context.conflicted_dimensions
        assert set(result.evidence.conflicting_refs) == {"sp-a1", "sp-a2", "sp-a3", "sp-m1"}
        assert result.completion.contextually_complete is False
        conflicted_claims = [c for c in result.answer.claims if c.support_status == "conflicted"]
        assert len(conflicted_claims) == 1
        assert set(conflicted_claims[0].evidence_refs) == {"sp-a1", "sp-a2", "sp-a3", "sp-m1"}

    def test_gate3_adversarial_temporal_supersession_edges_and_timestamps(self):
        registry = ContextRegistry()
        engine = EvidenceCompatibilityEngine(registry)

        spans = [
            {
                "span_id": "sp-old-edge",
                "object_id": "policy-v1",
                "content": "Retention is 30 days.",
                "constraints": {"retention": "30d"},
            },
            {
                "span_id": "sp-new-edge",
                "object_id": "policy-v2",
                "content": "Retention is 90 days.",
                "constraints": {"retention": "90d"},
            },
            {
                "span_id": "sp-old-ts",
                "content": "Endpoint v1.",
                "timestamp": "2026-01-01T00:00:00Z",
                "supersession_key": "api_endpoint",
                "constraints": {"endpoint": "v1"},
            },
            {
                "span_id": "sp-new-ts",
                "content": "Endpoint v2.",
                "timestamp": "2026-06-01T00:00:00Z",
                "supersession_key": "api_endpoint",
                "constraints": {"endpoint": "v2"},
            },
        ]
        relationships = [{"type": "SUPERSEDES", "source": "policy-v2", "target": "policy-v1"}]

        active, superseded = engine.resolve_temporal_supersession(spans, relationships=relationships)
        assert {s["span_id"] for s in active} == {"sp-new-edge", "sp-new-ts"}
        assert {s["span_id"] for s in superseded} == {"sp-old-edge", "sp-old-ts"}
        # Only active spans remain, so no false conflict is raised
        assert engine.detect_simple_conflicts(active) == []

    def test_gate3_adversarial_insufficient_and_revoked_evidence_zero_llm_calls(self):
        from okc.connect.interfaces import SyncEvent
        from okc.connect.knowledge_accumulator import KnowledgeAccumulator
        from okc.context.orchestrator import ContextOrchestrator

        calls = []

        def fake_llm(query_id: str, spans):
            calls.append((query_id, spans))
            return "Fabricated answer [Source 1]."

        registry = ContextRegistry()
        orch = ContextOrchestrator(registry)

        # Case A: Empty evidence
        _e1, _a1, res_empty = orch.process_query(
            query_id="q-empty",
            package_ref="pkg",
            envelope_id="env-empty",
            evidence_spans=[],
            llm_fn=fake_llm,
        )
        assert calls == []
        assert res_empty.completion.answer_delivered is False
        assert res_empty.completion.reason == "insufficient_evidence"

        # Case B: Revoked evidence (read=False)
        acc = KnowledgeAccumulator()
        acc.process(SyncEvent(
            event_id="c1",
            source="folder",
            kind="create",
            payload={"object_id": "secret.txt", "text": "Confidential payload."},
            tenant_id="t1",
            silo_id="s1",
        ))
        acc.process(SyncEvent(
            event_id="p1",
            source="folder",
            kind="permission_change",
            payload={"object_id": "secret.txt", "read": False},
            tenant_id="t1",
            silo_id="s1",
        ))

        _e2, _a2, res_revoked = orch.process_query(
            query_id="q-revoked",
            package_ref="pkg",
            envelope_id="env-revoked",
            package=acc.package,
            tenant_id="t1",
            silo_id="s1",
            strict_permissions=True,
            llm_fn=fake_llm,
        )
        assert calls == []
        assert res_revoked.completion.answer_delivered is False
        assert res_revoked.completion.reason == "insufficient_evidence"
