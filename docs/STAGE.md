# OKP Stage — 2026-12-01

**Basis:** Current `main`, reconciled 2026-12-01 after the Studio local read-route implementation. `knowledgeStore` defaults to the local API and preserves Firestore as an explicit alternative. `okc/server/app.py` now registers `/api/dashboard`, `/api/knowledge-objects`, and `/api/search` using `SQLiteKnowledgeReader`; `tests/test_p2_studio_read_routes.py` contains seven Flask client tests, and the implementation commit records 19 passing tests across the read-route, P2 workflow, and API-contract suites. This verifies the local read contract only. AuthGate still bypasses Firebase in local mode, and the local API trusts caller-supplied tenant/silo scope; this is single-user/local-pilot behavior, not authenticated multi-tenant security. ImportPage accepts `.json,.txt,.md`. See ADR-0001 and P2 execution.

## Knowledge Core
- Canonical KnowledgePackage (okc/models) is the sole IR.
- Provenance, source IDs, tenant/silo preserved.
- Permission model: pilot default keeps missing visible; explicit deny enforced; strict mode available via OKP_STRICT_PERMISSIONS.
- Delivery boundaries honor explicit deny; strict mode excludes missing when source identity present.

## OKP Connect local-folder pilot
- LocalFolderConnector + persistent snapshot, SQLite SyncEngine, KnowledgeAccumulator implemented and targeted-tested.
- Health CLI and recovery CLI present.
- Operator guide and Docker packaging example exist.
- scripts/verify_local_pilot.py provides single-command runtime verification of the clean local path (import → accumulate → export → search) plus restart+update+deletion convergence.

## Local OKC server (okc/server/app.py)
- Upload/compile path honors OKP_STRICT_PERMISSIONS for HybridRAG index and SQLite export.
- Read path: SQLiteKnowledgeReader serves dashboard, knowledge-objects, search (tenant/silo scoped).
- /api/health reports readiness details including upload-directory writability, database-parent writability, and whether the configured SQLite file exists.
- Entry point wired: `python run.py server` launches the server expected by studio (default 127.0.0.1:5000). Studio Vite remains separate (`python run.py studio`).
- Studio: KnowledgeStore routes Dashboard / KO browser / Search / Chat retrieval to local API by default; FirestoreService preserved for VITE_OKP_DATA_MODE=firestore.

## Dual surfaces
- Connect owns okc/ + Pydantic KnowledgePackage.
- src/ remains for legacy compiler/UI and Gemini importer.
- `python run.py compiler` now emits a deprecation warning directing operators to the okc/ surfaces (server, verify_local_pilot, connect worker). No functional change to the legacy path.
- No merge without further evidence. See docs/IMPLEMENTATION_OWNERSHIP.md.

## Context-Aware Reasoning (locked design)
- Deterministic suite green. 38 passed. No deviation from locked contracts.

## Next
P0 Connect reliability is improved but not fully closed: malformed JSON/top-level-incomplete pending journals are quarantined and stale `.pending.tmp` files are cleaned, but the current code does not validate the structure of a syntactically valid journal's `events` list before replay. Missing events can be treated as an empty batch and followed by snapshot promotion; malformed event entries can raise during replay and leave the journal blocking subsequent polls. Keep this as an escalation-only reliability finding; do not patch it as housekeeping.

P2 remains active. The Studio local read routes are implemented and have recorded HTTP-test evidence, but Firebase rules emulator execution remains blocked by the JDK 21 environment requirement. Also close the malformed-search-input test gap and clarify source-timestamp semantics and the SQLite-to-ContextGateway retrieval boundary before claiming full P2 acceptance. Do not treat local route tests as authorization or B2B readiness.

**Not claimed:** production-grade multi-tenant authorization, full fail-closed default, B2B readiness, or runtime-verified Studio/Firestore deployment.
