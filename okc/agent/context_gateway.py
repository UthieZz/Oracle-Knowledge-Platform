from __future__ import annotations
from typing import Any, Callable, Dict, List, Optional, Sequence
from okc.models.knowledge_package import KnowledgeObject
from .interfaces import ContextPolicy, KnowledgeRetriever
from .models import AgentContextPackage, AgentContextRequest, ContextItem


class ContextAccessError(PermissionError):
    """Raised when context cannot safely cross the OKP/agent boundary."""


class AllowAllContextPolicy:
    """Development policy only. Production must enforce real authorization."""
    def filter(self, request: AgentContextRequest, objects: Sequence[KnowledgeObject]) -> Sequence[KnowledgeObject]:
        return objects


class StrictContextPolicy:
    """Enforces tenant/silo isolation and complete provenance before crossing the agent boundary."""

    def __init__(self, require_provenance: bool = True) -> None:
        self.require_provenance = require_provenance

    def filter(
        self, request: AgentContextRequest, objects: Sequence[KnowledgeObject]
    ) -> Sequence[KnowledgeObject]:
        if not request.tenant_id or not request.silo_id:
            raise ContextAccessError("tenant_id and silo_id are required.")
        allowed: list[KnowledgeObject] = []
        for obj in objects:
            prov = obj.provenance
            if prov.tenant_id != request.tenant_id or prov.silo_id != request.silo_id:
                raise ContextAccessError("KnowledgeObject crossed a tenant/silo boundary.")
            if self.require_provenance and (
                not prov.source_platform or not prov.source_record_ids
            ):
                continue
            allowed.append(obj)
        return allowed


class ContextGateway:
    """Build a governed, model-facing context package from OKP knowledge."""
    def __init__(
        self,
        retriever: KnowledgeRetriever,
        policy: ContextPolicy | None = None,
        strict: bool = False,
    ) -> None:
        self.retriever = retriever
        if policy is not None:
            self.policy = policy
        elif strict:
            self.policy = StrictContextPolicy()
        else:
            self.policy = AllowAllContextPolicy()

    def build(self, request: AgentContextRequest) -> AgentContextPackage:
        objects = list(self.retriever.retrieve(request))
        allowed = list(self.policy.filter(request, objects))
        items: list[ContextItem] = []

        for obj in allowed[: request.max_context_items]:
            if obj.provenance.tenant_id != request.tenant_id or obj.provenance.silo_id != request.silo_id:
                raise ContextAccessError("KnowledgeObject crossed a tenant/silo boundary.")

            provenance = obj.provenance.model_dump() if request.include_provenance else {}
            items.append(
                ContextItem(
                    object_id=obj.object_id,
                    title=obj.title,
                    content=obj.content,
                    provenance=provenance,
                    evidence_ids=[span.span_id for span in obj.evidence],
                )
            )

        complete = all(bool(item.provenance) for item in items) if request.include_provenance else False
        return AgentContextPackage(
            request_id=request.request_id,
            tenant_id=request.tenant_id,
            silo_id=request.silo_id,
            agent_id=request.agent_id,
            task=request.task,
            items=items,
            provenance_complete=complete,
        )

    def reason(
        self,
        request: AgentContextRequest,
        orchestrator: Any = None,
        llm_fn: Optional[Callable[[str, List[Dict[str, Any]]], str]] = None,
        initial_parameters: Optional[Dict[str, Any]] = None,
    ):
        """Route governed ContextGateway retrieval through the CAR ContextOrchestrator."""
        from okc.context.orchestrator import ContextOrchestrator
        from okc.context.registry import ContextRegistry

        pkg = self.build(request)
        orch = orchestrator or ContextOrchestrator(ContextRegistry())

        spans: List[Dict[str, Any]] = []
        for item in pkg.items:
            prov = dict(item.provenance or {})
            prov.setdefault("tenant_id", pkg.tenant_id)
            prov.setdefault("silo_id", pkg.silo_id)
            if item.evidence_ids:
                for eid in item.evidence_ids:
                    spans.append(
                        {
                            "span_id": eid,
                            "object_id": item.object_id,
                            "content": item.content,
                            "provenance": prov,
                            "constraints": {},
                        }
                    )
            elif item.content:
                spans.append(
                    {
                        "span_id": f"{item.object_id}:content",
                        "object_id": item.object_id,
                        "content": item.content,
                        "provenance": prov,
                        "constraints": {},
                    }
                )

        envelope, affordances, result = orch.process_query(
            query_id=request.task,
            package_ref=f"{request.tenant_id}:{request.silo_id}",
            envelope_id=f"env-{request.request_id}",
            initial_parameters=initial_parameters,
            evidence_spans=spans,
            tenant_id=request.tenant_id,
            silo_id=request.silo_id,
            llm_fn=llm_fn,
        )
        return pkg, envelope, affordances, result
