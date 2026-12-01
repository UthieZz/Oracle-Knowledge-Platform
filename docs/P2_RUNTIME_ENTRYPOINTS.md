# P2 Runtime Entry Points & Ownership Matrix

**Last inspected:** 2026-12-01  
**Source of truth:** Current `main` source. This is an evidence map, not a migration plan. Unknown or unverified behavior is labelled rather than inferred.

## Runtime map

| Entry point / surface | Owner | Runtime | Role and contract | Status / evidence |
|---|---|---|---|---|
| `python run.py server` | `okc/server/app.py` | Native Python process; Flask | Local API: upload, compile, pipeline status, health. | Active local pilot entry. `run.py`, `okc/server/app.py`, README. |
| `python run.py studio` | `studio/` | Node/Vite development process + browser | Starts the separate React/PWA frontend; server is a separate process. | Active UI entry. README and `run.py`. |
| `python scripts/run_connect_worker.py` | `okc/connect/` | Native Python worker | Polls configured source, stages events, durable queue and package processing. | Active Connect worker. README, ownership record and tests. |
| `python scripts/connect_health.py` | `okc/connect/` | Native Python CLI | Reports Connect health and recovery hints. | Active operator CLI. README/roadmap. |
| `python scripts/connect_recover.py` | `okc/connect/` | Native Python CLI | Lists/resets failed Connect events. | Active operator CLI. README/roadmap. |
| `python scripts/verify_local_pilot.py` | `okc/` | Native Python one-shot process | Verifies local folder → accumulator → KnowledgePackage → SQLite export → lexical search, including restart/update/delete convergence. | Active verification command; roadmap/log record exit 0 on 2026-11-27. |
| `python run.py compiler` | `scripts/compile_data.py` and `src/` | Native Python | Legacy compilation path. | Legacy-active/deprecated; warning regression in `tests/test_entry_point_deprecation.py`. |
| `main.py` | `src/controllers`, `src/ui` | Python desktop/Qt | Legacy desktop UI. | Legacy-active; ownership record. |
| Gemini importer | `src/importers/gemini_importer.py` | Native Python | Legacy importer maps into `src.models`. | Functional legacy surface per ownership record; migration not approved. |
| Studio ImportPage | `studio/src` | Browser | User-facing import workflow. | Active consumer; inspect current page and auth wiring during P2. |
| Studio API client | `studio/src/services/apiService.ts` | Browser | Calls `POST /api/import/upload`, `POST /api/compile`, `GET /api/pipeline/status`; sends tenant/silo fields. | Active import/compile client; contract counterpart is `okc/server/app.py`. Client-supplied scope is not authorization proof. |
| Studio knowledge client | `studio/src/services/knowledgeStore.ts`, `studio/src/services/localApiStore.ts` | Browser | Defaults to local mode; calls `GET /api/dashboard`, `GET /api/knowledge-objects`, `POST /api/search`, and `GET /api/health`; Firestore alternative selected by `VITE_OKP_DATA_MODE=firestore`. | Active. The three local read routes are now registered in `okc/server/app.py` and have seven HTTP client tests; see ADR-0001 and the P2 checkpoint. Local mode is not authenticated multi-tenant access. |
| Local OKC API | `okc/server/app.py` | Native Python / Flask | Receives upload, starts compile thread, reports job state, exports SQLite and indexes HybridRAG in pipeline; exposes health, dashboard, knowledge-objects list, and lexical search. | Active local API. Read routes registered and HTTP-tested (2026-12-01). No evidence of authenticated multi-tenant authorization. |
| Legacy Studio API | `src/studio/api_server.py` | Native Python / Flask | Legacy dashboard, upload, compile, search/chat endpoints backed by `src.services`. | Legacy-active; no active code consumers found outside historical docs (2026-12-01 scan). Not interchangeable with the OKC API. |
| Connect connector | `okc/connect/local_folder_connector.py` | Native Python | Emits create/update/delete SyncEvents with source and scope metadata. | Active; tests in `tests/test_local_folder_connector.py`. |
| Durable queue | `okc/connect/sync_engine.py` | Native Python + SQLite | Enqueues/deduplicates events and processes queue through callback. | Active; Connect test suites. |
| Package accumulator | `okc/connect/knowledge_accumulator.py` | Native Python | Applies SyncEvents to persisted living KnowledgePackage. | Active; Connect test suites. |
| Canonical package model | `okc/models/knowledge_package.py` | Python / Pydantic | Canonical IR for Connect vertical slice. | Active canonical model; ownership record. |
| Legacy package model | `src/models/knowledge_package.py` | Python | Distinct model used by legacy compiler/importers. | Legacy model; not used by Connect. Do not merge without migration evidence. |
| Export/persistence adapters | `okc/exporters/sqlite_exporter.py` (and related registered plugins) | Native Python | Publish package to supported stores. Local pilot exports through `SQLiteExporter`; `SQLiteKnowledgeReader` provides scoped SQL reads. | Active; export and reader queries are tested, but the current P2 e2e test does not connect the SQLite reader to the ContextGateway retrieval path. |
| Retrieval / ContextGateway | `okc/agent/retrievers.py` (KnowledgePackageRetriever) + `okc/agent/context_gateway.py` (ContextGateway) | Native Python | Downstream evidence boundary. `KnowledgePackageRetriever` consumes an in-memory canonical `KnowledgePackage`; `ContextGateway` returns scoped ContextItems with evidence_ids and provenance. | Active; package-to-gateway retrieval and cross-scope filtering are tested. No SQLiteReader-to-retriever adapter or persisted-DB-to-gateway chain is evidenced by the current P2 test. |
| AuthGate / Firebase rules | `studio/src/components/AuthGate.tsx`, `studio/src/services/AuthService.ts`, `studio/firestore.rules` | Browser + Firebase | AuthGate is mounted in `App.tsx`. Local data mode skips Firebase auth and authorises immediately. Non-local mode requires Firebase user + custom claims (`okp_access` / `okp_silos`). Rules enforce tenant/silo path reads only; writes denied to browser clients. | Code present and mounted. Local pilot path is intentionally unauthenticated. Rules unit test added (studio/tests/firestore.rules.test.mjs). Emulator execution blocked by environment (JDK 21 required by firebase-tools; agent has OpenJDK 17). Deployed behavior still unverified. |

## Known contracts and boundaries

### Studio local SQLite data boundary

The binding decision is `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md`. `KnowledgeStore` defaults to `LocalApiStore`; `VITE_OKP_DATA_MODE=firestore` selects `FirestoreService`. `SQLiteKnowledgeReader` already performs parameterized tenant/silo-scoped reads. The three read routes expected by `LocalApiStore` are now registered in `okc/server/app.py` and locked by `tests/test_p2_studio_read_routes.py` (7 passed, 2026-12-01). Do not infer authenticated multi-tenant authorization from these local filters.

Local mode intentionally bypasses Firebase AuthGate and uses local tenant/silo configuration. This is single-user/local-pilot behavior, not authenticated business multi-tenancy. The Firestore mode's Firebase claims/rules remain separately subject to emulator/deployed verification.


### Studio ↔ local API

The current Studio service sends:
- upload: `file`, `tenant_id`, `silo_id`;
- compile: `job_id`, `tenant_id`, `silo_id`;
- status: `job_id` query parameter.

The local server exposes the matching routes. Contract locked by `tests/test_p2_studio_api_contract.py` (8 passed):

- Upload returns `{job_id, status, message}` only. The TypeScript `IngestResponse` interface currently declares additional fields (`file_path`, `tenant_id`, `silo_id`) that the server does **not** return. Scope is stored on the job record and used by the compile pipeline; it is not echoed in the upload response.
- Status returns `{job_id, status, progress, message}` (plus optional `strict_permissions`), matching the client `PipelineStatus` interface.
- Compile returns `{job_id, status}` and rejects missing/unknown job_id.
- Client-supplied tenant/silo is accepted and stored; omitted values fall back to env or hard defaults (`tenant_default` / `silo_default`). This remains local-pilot behavior, not authenticated isolation.

A latent crash in the upload path (`_set_job` called with duplicate `job_id` argument) was fixed so the endpoint is executable. This is route-level + response-shape alignment only. It does not prove authorization, trusted scope derivation, or parity with the legacy `src/studio/api_server.py`.

### Connect → canonical package

The tested local-folder path is:

```text
LocalFolderConnector
  → SyncEvent
  → SyncEngine (SQLite queue)
  → KnowledgeAccumulator
  → okc.models.knowledge_package.KnowledgePackage
```

Tests already cover source create/update/delete, tenant/silo metadata on events/package provenance, restart convergence and durable queue behavior. The standalone verification script extends this into SQLite export and lexical search. Do not duplicate existing tests without identifying a missing assertion.

### Canonical and legacy model boundary

- Canonical Connect IR: `okc.models.knowledge_package.KnowledgePackage`.
- Legacy model: `src.models.knowledge_package.KnowledgePackage`.
- No automatic promotion or dual-write is documented.
- `src/` and `okc/` remain separate owners for different active consumers.

## Explicit unknowns for P2

1. ~~Full list of current importers, exporters, retrievers and ContextGateway implementations~~ **Resolved (code inventory):** okc importers = `json_importer`, `text_importer`; okc exporters = `sqlite_exporter`; src importers = `chatgpt`, `gemini`, `grok`. Retriever = `okc.agent.retrievers.KnowledgePackageRetriever`; gateway = `okc.agent.context_gateway.ContextGateway`. The package-to-gateway and SQLite reader paths are tested separately; the full persisted-DB-to-gateway path remains unproven.
2. **PARTIALLY VERIFIED:** EvidenceSpan IDs reach ContextGateway items from the in-memory package. The test asserts only that the EvidenceSpan timestamp is non-empty; `LocalFolderConnector` places file mtime in `SyncEvent.cursor`, while `KnowledgeAccumulator` does not pass it to `PlainTextImporter`, which stamps `EvidenceSpan.timestamp` at import time. Source-mtime continuity and timestamp survival through SQLite retrieval remain unproven.
3. Whether the local server's request scope is trusted, authenticated, and isolated; current code accepts request scope values and falls back to defaults. **Still open:** local pilot is intentionally client-supplied scope + defaults.
4. ~~Studio AuthGate existence~~ **Resolved in code:** AuthGate is mounted; local mode bypasses auth; non-local uses claims. **Still open:** emulator/deployed Firebase rule verification and backend enforcement of the same claims.
5. ~~Whether any Pyodide/browser-Python execution surface exists in current configuration.~~ **Resolved (2026-12-01 scan):** no Pyodide references in code, config, or build files.
6. ~~Whether the legacy API server has active consumers beyond historical UI paths.~~ **Resolved (2026-12-01 scan):** no active code consumers found outside historical docs.

## Inspection protocol

For each unknown, search all imports, route registrations, CLI references, build configuration, tests and runtime wiring. Record exact file paths and tests. Use "unknown" until evidence resolves it. Update this matrix in the same change that alters ownership or a runtime contract.
