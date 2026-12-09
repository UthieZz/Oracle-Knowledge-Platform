# Implementation Ownership — Current Evidence (reconciled 2026-12-09)

**Status:** Recorded from current main. Not a migration plan.

## Active paths

| Runtime entry | Authoritative surface | Notes |
|---------------|-----------------------|-------|
| `scripts/run_connect_worker.py`, `scripts/connect_health.py`, `scripts/connect_recover.py` | `okc/` | Connect local-folder pilot. Uses `okc.connect.*`, `okc.models.knowledge_package.KnowledgePackage` (Pydantic). |
| `python run.py server` | `okc/server/app.py` | Local API matching studio/src/services/apiService.ts endpoints. |
| `okc/connect/knowledge_accumulator.py` | `okc/` | Processor that applies SyncEvents to living KnowledgePackage. |
| `main.py` (Qt UI) | `src/` | Legacy desktop entry. Uses `src.controllers`, `src.ui`. |
| `run.py compiler` → `scripts/compile_data.py` | `src/` | Legacy compilation path. Emits a deprecation warning pointing to the okc/ local pilot surfaces. Warning text locked by tests/test_entry_point_deprecation.py. |
| Gemini importer | `src/importers/gemini_importer.py` | Functional (31 unit tests pass). Maps to `src.models`. |
| Studio (Vite) | `studio/` | React/PWA. Consumes published knowledge. |

## KnowledgePackage

- Connect path: `okc.models.knowledge_package.KnowledgePackage` (Pydantic BaseModel). Sole canonical IR for the Connect vertical slice.
- Legacy path: `src.models.knowledge_package.KnowledgePackage` (distinct class). Not used by Connect.

No automatic promotion or dual-write exists. Connectors never mutate KnowledgePackage directly; the accumulator is the processor.

## Decision

Do not merge `src/` and `okc/` without evidence of overlapping active use, a migration plan, and verification that both the Connect pilot and any remaining legacy compiler consumers continue to function. Prefer explicit ownership over speculative consolidation.

This document records current ownership boundaries. The 2026-12-09 reconciliation did not change runtime ownership; it aligned this map with the latest repository checkpoint and the 2026-12-06 Studio Knowledge Objects visibility finding.

## P2 verification companion

This file records the durable ownership decision. The expanded runtime/consumer/contract matrix and unresolved verification items are maintained in `docs/P2_RUNTIME_ENTRYPOINTS.md`; the sequenced execution plan and closure criteria are in `docs/agent/P2_EXECUTION.md`.

**Current P2 integration note (2026-12-06):** upload + compile persisted a KnowledgeObject row to local SQLite, but the Studio Knowledge Objects view returned empty results. The unresolved issue is at or beyond the Studio client-to-UI read path, not proof that the exporter failed. See `docs/agent/P2_EXECUTION.md` and `docs/AGENT_COMMIT_LOG.md`.

Ownership documentation is not equivalent to end-to-end verification. In particular, Studio route alignment does not prove authenticated tenant/silo isolation, and the local pilot verification does not prove the full ContextGateway/Firebase authorization path.
