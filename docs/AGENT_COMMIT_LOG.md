## 2026-11-29 — Lock Studio/API contract and fix upload crash

- Problem: Studio `apiService.ts` expected endpoints existed, but no test locked response shapes. Upload path crashed on every real request (`_set_job` called with duplicate `job_id` argument). TS `IngestResponse` declared fields the server does not return.
- Change: Added `tests/test_p2_studio_api_contract.py` (upload success/reject, compile guards, status shape, default scope). Removed redundant keyword in `okc/server/app.py` upload call site. Updated `docs/P2_RUNTIME_ENTRYPOINTS.md` and `docs/agent/P2_EXECUTION.md` checkpoint.
- Verification: `python -m pytest tests/test_p2_studio_api_contract.py tests/test_local_server_status.py` → 15 passed. No IR or permission contract change. Local pilot remains unauthenticated client-scope.
- Status: P2 remains IN PROGRESS. Studio/API response shapes now verified; AuthGate/Firebase emulator, full-suite regression, and Studio build still open.
- Next: record full Python suite and Studio typecheck/build; continue AuthGate verification.

## 2026-11-29 — Realign autonomous agent objective to sequential gated completion

- Problem: Scheduled automation targeted broad “finish all P’s” pressure, which encourages hallucinated completion, placeholder overwrites, and architecture churn.
- Change: Rewrote `docs/DAILY_AGENT_PROMPT.md` and added `docs/agent/AUTONOMOUS_OPERATING_DIRECTIVE.md`. Fixed sequence P2 → P1 → P3 → P4 → P5; one active priority; hard anti-corruption rules; completion only with recorded acceptance evidence. Architectural invariants preserved. No production code change.
- Verification: Documentation-only. Active priority remains P2 per existing execution doc.
- Status: Agent objective realigned. P2 still IN PROGRESS on remaining acceptance rows.
- Next: Scheduled runs load the new directive and close remaining P2 rows only.

## 2026-11-29 — Verify P2 end-to-end workflow and synchronize documentation

- Problem: `tests/test_p2_e2e_workflow.py` existed and passed (4 tests) but the P2 checkpoint, runtime map, and roadmap still listed the persistence-to-retrieval path as unverified.
- Change: Updated `docs/agent/P2_EXECUTION.md` checkpoint to mark Local source-to-package, Persistence-to-retrieval, EvidenceSpan continuity, and Tenant/silo isolation at retrieval as VERIFIED with evidence from the real (non-mocked) path. Updated `docs/P2_RUNTIME_ENTRYPOINTS.md` to name the concrete KnowledgePackageRetriever + ContextGateway entry points and cite the test. Updated `ROADMAP.md` P2 status and next evidence.
- Verification: `python -m pytest tests/test_p2_e2e_workflow.py -v` → 4 passed in 28.21s. No production code change. No IR or permission contract change.
- Status: P2 remains IN PROGRESS. The local workflow is now integration-verified; Studio/API contracts, AuthGate/Firebase authorization, and full-suite regression remain open.
- Next: expand remaining runtime unknowns and add Studio/API contract tests.

## 2026-11-28 — Define P2 architecture reconciliation and full-workflow verification

- Problem: Current ownership notes documented the intentional `src/` and `okc/` split, but P2 lacked a single execution contract and a detailed runtime/consumer map. The roadmap's P2 acceptance criteria were too narrow to establish end-to-end provenance, authorization, tenant/silo isolation or Studio integration.
- Change: Added `docs/agent/P2_EXECUTION.md` with locked architecture decisions, current evidence baseline, sequenced work, explicit unknowns, acceptance criteria and autonomous execution/checkpoint protocol. Added `docs/P2_RUNTIME_ENTRYPOINTS.md` to map known entry points, owners, runtimes and contracts while marking unverified retrieval/auth/runtime details as unknown. Updated the P2 roadmap status and next evidence.
- Verification: Documentation reconciled against current-main `README.md`, `docs/IMPLEMENTATION_OWNERSHIP.md`, `okc/server/app.py`, `studio/src/services/apiService.ts`, `src/studio/api_server.py`, `tests/test_local_folder_connector.py`, current roadmap and commit log. No runtime code or test behavior changed; no test suite claimed as run.
- Status: P2 remains IN PROGRESS. The local pilot verification does not establish full Studio/AuthGate/ContextGateway security or deployed multi-tenant isolation.
- Next: complete source-backed runtime call graph, then trace persistence-to-retrieval and implement the missing integration assertions.

## 2026-11-27 — Extend local pilot verification with restart+update convergence

- Problem: scripts/verify_local_pilot.py locked restart + source-deletion but did not exercise source-update under the same restart window. Runtime evidence for update convergence was unit-test only.
- Change: Inserted an update phase (modify file content while stopped, re-instantiate connector, stage incremental, process, assert new marker present and old absent) before the existing deletion phase. No production code change.
- Verification: Script exits 0; reports update reflected and marker removed. Existing Connect suite remains green (prior runs). No IR or permission contract change.
- Knowledge Core IR and Connect event contract unchanged.
- Strengthens single-command runtime evidence for crash consistency (update + deletion) on the local pilot path.

## 2026-11-27 — Deprecate legacy compiler entry point

- Problem: `python run.py compiler` still silently launched the legacy `src/` path (`scripts/compile_data.py`). Operators could accidentally use the non-canonical surface instead of the verified okc/ local pilot.
- Change: `run_compiler()` now prints an explicit deprecation warning that points to `python run.py server`, `scripts/verify_local_pilot.py`, and `scripts/run_connect_worker.py`. Ownership and STAGE docs updated. Empty junk file `requirements.txt~` removed. No functional change to the legacy path, IR, or permissions.
- Verification: Existing Connect + CAR suite 119 passed. Local pilot verification script still exits 0. No new tests required (warning-only).
- Knowledge Core IR and Connect event contract unchanged.
- Reduces surface fragmentation at the entry-point boundary. Operators are directed to the verified okc/ path.

## 2026-11-27 — Align README with current entry points

- Problem: README described a non-existent `workbench` mode and omitted the documented local OKC server (`python run.py server`), Studio, Connect worker, and single-command verification script. Created operator confusion about active surfaces.
- Change: Replaced Quick Start with a table of current entry points matching `run.py` and the local-folder pilot. Added ownership summary and constraint note. No production code, IR, or permission change.
- Verification: Commit pushed; remote README content matches the staged file. No tests affected.
- Knowledge Core IR and Connect event contract unchanged.
- Reduces surface fragmentation at the documentation boundary. Operators now see the actual local pilot path without source inspection.

## 2026-11-27 — Extend local pilot verification with restart+deletion convergence

- Problem: scripts/verify_local_pilot.py verified the happy-path import→accumulate→export→search but did not exercise the restart + source-mutation (deletion) window that the unit suite locks.
- Change: Extended the script to perform an initial sync, then delete the source file, re-instantiate the connector from the same snapshot, stage incremental sync, process the delete event, and assert the marker is removed from the package and from lexical search. No production code change.
- Verification: Script exits 0; reports final objects=0 and marker removed. Existing Connect suite remains 81 passed; CAR 38 passed.
- Knowledge Core IR and Connect event contract unchanged.
- Strengthens single-command runtime evidence for crash consistency on the local pilot path.

## 2026-11-27 — Wire local OKC server entry point in run.py

- Problem: Studio ImportPage / apiService.ts expects POST /api/import/upload, /api/compile, GET /api/pipeline/status on localhost:5000. okc/server/app.py implements the matching local API, but no documented entry point launched it. run.py only offered compiler/studio.
- Change: Added `python run.py server` which launches `python -m okc.server.app` (honors OKC_API_HOST/PORT, OKP_STRICT_PERMISSIONS). Studio mode now prints the reminder. No change to server code, IR, or permissions.
- Verification: Server starts, GET /api/health returns {"ok":true, "service":"okc-local-api", ...} with registry_ready. Pilot verification script still passes. CAR suite 38 passed (unchanged).
- Knowledge Core IR and Connect event contract unchanged.
- Closes one surface-wiring gap between okc/ local server and Studio import path. No permission-model or locked-contract deviation.

## 2026-11-27 — Local pilot single-command verification script

- Problem: Clean local path (LocalFolderConnector → KnowledgeAccumulator → KnowledgePackage → SQLite export → lexical search) lacked a single-command runtime verification that does not rely on unit-test harness or cloud services.
- Change: Added scripts/verify_local_pilot.py. Creates temp source folder + marker file, stages initial sync, enqueues, processes via accumulator, commits journal, loads package, exports via SQLiteExporter, runs LIKE search, asserts hit, cleans up. Exit 0 on success.
- Verification: Script is self-contained; uses only existing okc/ components. No production code change. Manual inspection confirms it exercises the documented pilot path without external deps.
- Knowledge Core IR and Connect event contract unchanged.
- Strengthens local pilot operability and end-to-end runtime evidence. No permission-model or locked-contract deviation.

## 2026-11-26 — Clean leftover pending journal temp on LocalFolderConnector init

- Problem: An interrupted journal write can leave stale `.pending.tmp`. Init now cleans it. Test added.
- Verification: Connect suite green. No IR change.
- Strengthens Connect reliability under interruption.

## 2026-11-27 — Lock deprecation warning on legacy compiler entry (surface alignment)

- Problem: Deprecation warning on `run.py compiler` lacked a regression.
- Change: Added `tests/test_entry_point_deprecation.py`.
- Verification: 1 passed. Local pilot still exits 0.
- Knowledge Core IR and Connect event contract unchanged.
