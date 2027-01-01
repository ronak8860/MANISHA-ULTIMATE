# MANISHA feature status

This is an evidence-based snapshot of the current source tree. A source implementation is not the same as a verified Windows runtime feature; CI results and real-device checks are called out separately.

| Area | Status | Notes |
|---|---|---|
| Windows desktop GUI | IMPLEMENTED | Tkinter control center; Windows runtime smoke test still required. |
| Local task store and Mission Control | IMPLEMENTED / EXACT-HEAD CI VERIFIED — DEVICE INTEGRATION PENDING | SQLite mission state, validated transitions, persisted progress, append-only activity events, sequential runner, safe paginated audit, aggregate step summaries, bounded snapshots, dependency-ready specialist summaries, bounded read-only dispatch planning (default one worker), snapshot dispatch metadata, scheduler outcome diagnostics, read-only recovery classification and step-ID groups, persisted worker identity and heartbeat timestamps, owner-checked heartbeat refresh, read-only stale-worker diagnostics, and safe-boundary runner heartbeat refresh; stale status never auto-recovers or replays work. Exact-head CI verified on PR head `47fd7e74`; clean Windows 11 runtime and live desktop integration remain pending. |
| AI chat and provider routing | NEEDS CONFIGURATION | OpenAI-compatible provider support; user must configure a provider and key locally. Free-tier availability is provider-dependent. |
| Tool calling | IMPLEMENTED / HARDENED — EXACT-HEAD CI VERIFIED | Typed tool registry, strict action metadata and schema validation, finite numeric checks, JSON-only payloads, 50,000-character field cap, 256 KiB total payload cap, nesting/node/object/array bounds, strict enum typing and detached handler payload copies. Regression tests and exact-head CI completed successfully on PR head `47fd7e74`. |
| Full Control Mode | IMPLEMENTED / WINDOWS TEST PENDING | Single task-scoped Full Control path permits ordinary local and external task actions without repeated approval; payment/password/credential tasks remain blocked, as do arbitrary code execution and disabling security controls. Emergency Stop and active-task scope remain mandatory. |
| Desktop UI Automation | IMPLEMENTED / WINDOWS TEST PENDING | Active-window inspection and unique visible control targeting; task-relevant text, browser destinations and bounded coordinate fallback may be selected by MANISHA inside an active user-authorized task; expanded productivity shortcuts; payment/credential tasks and password fields remain blocked. |
| Browser interaction | PARTIALLY IMPLEMENTED | Accessible page inspection, unique visible-link opening and task-relevant form text composed from the active user goal or trusted task data; public HTTP(S) navigation only; no DOM scripting, CAPTCHA or authentication bypass. Payment and credential tasks remain blocked. |
| Browser dropdown, checkbox and radio controls | IMPLEMENTED / EXACT-HEAD CI VERIFIED — WINDOWS UIA TEST PENDING | UIA control-pattern operations discover unique visible controls, require the user's requested option/state, and verify the resulting state. |
| Local file operations | PARTIALLY IMPLEMENTED / EXACT-HEAD CI VERIFIED | One-level directory listing, bounded UTF-8 text reads, non-overwriting copy, recoverable single-file quarantine, recovery listing and restore; directory deletion and recursive traversal remain unsupported. |
| Vision AI live camera scene understanding | PARTIALLY IMPLEMENTED / EXACT-HEAD CI VERIFIED — CAMERA TEST PENDING | Explicit user-started OpenCV camera capture, 1.5–10 second throttled frame sampling (UI default 2 seconds), bounded JPEG frames, in-memory scene descriptions, temporal text context, live preview popup and Stop-on-navigation/close. Requires the optional free `vision` extra and a configured vision-capable provider. Separate optional local YOLOv8-ONNX detection and IoU tracking are implemented in `vision_tracking.py`; local OCR is implemented in `vision_ocr.py`. No recording/storage, identity recognition or sensitive-trait inference. Real-device camera/privacy and OCR accuracy tests remain pending. |
| Screen understanding | PARTIALLY IMPLEMENTED / EXACT-HEAD CI VERIFIED — WINDOWS DEVICE TEST PENDING | User consent, screenshot preview, optional C++ luminance analysis on a downscaled in-memory RGB sample, and explicit send to configured vision provider; native failure preserves preview; no continuous screen streaming. |
| Wake word and offline speech | PARTIALLY IMPLEMENTED / HARDENED — EXACT-HEAD CI VERIFIED; MICROPHONE TEST PENDING | Optional local Vosk listener and Windows speech output; wake phrase, transcript, timeout, sample-rate, callback and device inputs are bounded; start/stop lifecycle cleanup is hardened. Language model and microphone setup still required. Regression tests added; real microphone smoke test remains pending. |
| Memory | PARTIALLY IMPLEMENTED | Local SQLite categories, provenance, expiry, search, edit, delete and JSON export; multilingual relevant-context retrieval includes provenance and a bounded freshness tie-breaker while retaining expiry filtering and opt-in use. |
| Documents | PARTIALLY IMPLEMENTED | Bounded PDF/DOCX extraction and PDF/DOCX creation; symlink paths are rejected and DOCX ZIP entry count, expanded size, encryption and traversal paths are checked. OCR uses the bundled Tesseract engine with English and Hindi data in packaged Windows builds; development runs can use system Tesseract. Full Word formatting fidelity is not implemented. 
| Excel | PARTIALLY IMPLEMENTED — ADVANCED WORKFLOWS ADDED / EXACT-HEAD CI VERIFIED; REAL EXCEL TEST PENDING | Specialist playbook covers formulas, lookup/reference logic, dynamic arrays, cleaning, identifiers/dates, PivotTables/PivotCharts, Power Query, Power Pivot/DAX, VBA/Office Scripts safety and XLSX/XLSM/CSV compatibility. Runtime tools: inspect/read/reconcile up to six workbooks; batch text cleanup, report formatting and exact-cell formula writes to separate copies; static formula/error audits across up to six workbooks; generated KPI/category-sum dashboards with bar charts; single-workbook formulas, formula fill, charts and Windows Excel COM native PivotTables. Source files are preserved; completed batch outputs are rolled back if a later workbook fails. Formula recalculation, native Power Query/Power Pivot authoring, VBA execution and advanced-feature round-trip require separate verified runtimes and are not claimed. Exact-head CI passed; actual Windows Excel COM PivotTable smoke test remains pending. See `docs/EXCEL_SPECIALIST_PLAYBOOK.md`. |
| Multi-agent specialist orchestration | PARTIALLY IMPLEMENTED | Eight provider-backed independent specialists are available as tool-less advisory agents. `specialist.team` runs 1–3 selected roles concurrently, then sends bounded combined findings to a separate QA review. Credential-like assignments, bearer tokens, common API token formats and OTP values are redacted from specialist task/context and returned analysis. Partial/failed results are explicit; each specialist has no desktop/file/browser/external-action tools. Mission plans can dispatch the team tool; this is parallel advisory analysis, not autonomous action delegation or cross-agent debate. |
| Skill Factory and Digital Twin | PARTIALLY IMPLEMENTED | Persistent proposal/review queue plus bounded ZIP staging, Python AST static scan, read-only source mapping and no-network Windows Sandbox review profile with rollback. Static scanning is not a proof of safety; skill execution and installation are intentionally disabled pending a separately trusted signed runner. Read-only digital-twin calculators cover inventory replenishment, workload capacity, delivery-delay projection and process-time improvement. |
| Uniware, GeM, email and calendar integrations | NEEDS CONFIGURATION / NOT IMPLEMENTED | No verified production connector or credentials; do not assume these workflows can mutate external systems. |
| Windows installer | CI BUILD VERIFIED — CLEAN WINDOWS 11 DEVICE TEST PENDING | On PR head `47fd7e74b81b4569257fa3890a14e74b2804286c`, workflow run `53115232562` completed successfully: Python tests, C++/Rust checks, PyInstaller packaging, Inno Setup installer, SBOM/checksum generation and artifact upload all passed. Ubuntu and Windows hosted-runner probes also passed. This verifies the CI build, not a clean Windows 11 installation or real-device behavior. |
| Complete 60-skill product | NOT COMPLETE | The skill matrix is a roadmap/status inventory, not evidence that all skills exist. |

## Latest exact-head verification — 2027-01-01

- PR #27 head `47fd7e74b81b4569257fa3890a14e74b2804286c` remains Open, Draft and unmerged.
- Pull-request workflow run `53115232562` completed successfully on that exact head. Python tests, C++ native tests, Rust policy tests, native ABI verification, OCR staging, PyInstaller packaging, Inno Setup installer generation, SBOM/checksum generation and artifact upload all completed successfully; hosted-runner probes for Ubuntu and Windows also passed.
- Push workflow run `53114659869` also completed successfully, including the file-restore regression test and packaging pipeline.
- The workflow output confirms the test command and successful step, but this status snapshot does not claim a test count because the exact summary count was not separately verified.
- CI success does not replace clean Windows 11 installation, actual Excel COM PivotTable, browser/desktop UI Automation, camera/OCR accuracy or other real-device smoke tests.

## Release verification

- CI tests must pass on the exact proposed commit.
- Windows installer build must succeed on the same commit.
- A clean Windows 11 install and real-device smoke test are still required before calling the release fully verified.
- Windows Sandbox review requires a supported Windows edition with the optional Windows Sandbox feature enabled and hardware virtualization available. CI validates staging and policy, not an actual interactive sandbox launch.
- Packaged Windows builds include Tesseract with English and Hindi traineddata; development runs can use system Tesseract. OCR accuracy still needs a real-device smoke test.
- Do not mark a feature TESTED solely because a UI entry, tool schema, mock or documentation page exists.


## Action policy and packaging audit update

- Full Control now denies unknown action kinds by default; supported action kinds are explicit and covered by tests.
- Tool registration validates action metadata. Credential/payment field screening normalizes camelCase and checks nested payload objects/lists. This remains defense in depth and does not replace per-tool schema validation.
- Native image buffer byte counts are checked before a copy is made.
- Rust's supplemental classifier uses whole identifier segments rather than substring matching.
- Windows CI verifies both native DLLs and their ABI before packaging. The standalone PyInstaller spec now includes native DLLs and OCR data when available.
- `pyproject.toml` now exposes a `windows` extra for the desktop automation dependencies.
- Remaining supply-chain gap: the Tesseract Chocolatey package is version-pinned but its package artifact is not independently verified against a committed checksum/signature; Hindi traineddata is pinned to an immutable upstream commit and checked against a Git blob hash.

## Native and OCR runtime integration

- The C++ ABI now computes bounded RGB/RGBA luminance statistics over an in-memory screenshot buffer. Python invokes it only after explicit screen-capture consent; missing native DLLs preserve the Pillow-only fallback.
- The Rust policy DLL is connected as an additional deny-only classifier in ToolRegistry. A Rust denial can block an action; a Rust allow/unavailable result never grants permission or overrides Python's payment, password, credential, Emergency Stop or task-scope checks.
- Windows CI stages Tesseract plus English and Hindi traineddata into the one-file application. Packaged builds configure pytesseract to use the bundled executable/data; development installs continue to use the system PATH.
- Native image processing is analysis-only: it does not capture the screen independently, stream it, store screenshots, or control input devices. Real Windows desktop smoke testing remains a release gate.

## Latest consolidated native screen-processing batch

- Connected the C++ RGB luminance analyzer to the explicit-consent screenshot flow.
- Native analysis uses a bounded sample no larger than 1920×1080; the original PNG remains full resolution for local preview and optional provider sharing.
- Screenshot capture rejects malformed dimensions and captures larger than 64 megapixels.
- Native analysis failures are non-fatal and preserve the existing screenshot preview and explicit send-to-provider choice.
- Preview displays mean/min/max luminance and sample dimensions when the native DLL is available.
- Added Python tests for native analysis integration, safe fallback and oversized captures; expanded C++ contract tests for RGB luminance outputs and invalid output pointers.

- Specialist agent provider inputs and returned analysis now pass through a conservative secret-redaction layer before leaving the app or being returned to the main agent. This is defense in depth, not a guarantee that every possible secret format is detected.


## Latest development batch: wake-word and tool-registry hardening

- Wake-word session now validates non-empty bounded phrases, finite bounded active windows, finite clock values and transcript size. Listener configuration validates callbacks, sample rate and device selectors.
- Wake listener startup failure cleans up the audio stream; stop attempts both stream stop and close, reports safe error categories, joins the consumer thread outside the lifecycle lock to avoid callback-shutdown deadlocks, and clears queued audio. Incoming chunks are capped at 64 KiB and the 20-item queue drops the oldest chunk on overflow, bounding queued audio memory to about 1.25 MiB.
- Tool Registry now rejects malformed action metadata and unsupported schema keys, bounds schema field/enum counts and descriptions, validates enum types without bool/int coercion, rejects non-finite numbers, and accepts only bounded JSON-compatible payloads.
- Tool payload ceilings: 50,000 characters per string, 256 KiB encoded JSON, depth 8, 4,096 total values, 128 keys per nested object, 256 items per array, and 64 top-level fields. Handler input is a detached deep copy.
- Added 32 regression test functions across `tests/test_wake_word.py` and `tests/test_tool_registry.py`. These tests have been committed but have not executed on GitHub Actions because no hosted runner was assigned.
- The 50,000-character document tools remain supported; the registry limits intentionally align with the document module's existing 50,000-character content contract.

## Latest exact-head CI evidence (2026-12-30)

- Latest runtime and regression-test commit: `9f6f5c211843c48d21e8962bb0a7721dd13abce7`.
- Push run `52775770997` (job `163351790471`) and pull-request run `52775782864` (job `163351825689`) on that exact commit both failed before runner assignment (`runner_id: 0`, empty runner name, zero workflow steps).
- These results do not indicate whether the new tests or Windows packaging pass; no workflow step ran. Exact-head CI and the clean Windows install/microphone/Excel smoke tests remain pending.
- PR #27 remains Draft, open and unmerged. Do not distribute a new installer until exact-head tests and packaging pass.


## Mission stop-guard hardening — 2026-12-30

- MissionRunner now rejects a non-callable stop guard before changing mission state or initializing step history.
- Stop-guard exceptions fail closed: the mission is paused at the current step boundary rather than continuing or being marked FAILED.
- If the guard fails after a step has completed, that completed result remains persisted and the mission pauses before the next step; no completed work is replayed.
- Three regression tests cover invalid guards, guard failure before dispatch, and guard failure after a completed step.
- Source commit: `c33f2b465a303883015bbb7eb9812d4dc3cf8d05`.
- Exact-head push workflow run `52778058282` failed before runner assignment (`runner_id: 0`, empty runner name, zero steps). This is infrastructure evidence only; the new tests have not executed on GitHub Actions.
- PR #27 remains Draft, open and unmerged. No new installer is verified by this batch.


## Memory search correctness hardening — 2026-12-30

- Memory search now treats SQL LIKE metacharacters (percent, underscore and backslash) as literal user text rather than wildcard syntax.
- Search input is bounded to 1–4,000 characters, matching the memory content size ceiling.
- Added regression cases for percent, underscore, backslash and oversized search input.
- Source commit: 323c6476dc3be69d56befe4399c81a254bfdb2ff.
- Exact-head push run 52779331181 failed before runner allocation: job 163363907743 had runner_id 0, no runner name and zero workflow steps. The tests have not executed; this is not evidence of a code failure or pass.
- PR #27 remains Draft, open and unmerged. Installer/release verification remains blocked on successful exact-head CI and packaging.


## Memory retrieval input bound — 2026-12-30

- `MemoryStore.relevant_context()` now rejects non-text queries and queries longer than 4,000 characters before tokenization, preventing unbounded retrieval-input processing.
- Blank text queries continue to return an empty context.
- Added regression tests for oversized and non-string queries.
- Test and implementation commits: `7e0e274b1a56908ff085b4ccff2ff527fef65aae` and `44259247e12de3ffd7635cd7926e4786a6b87b48`.
- Exact-head Windows CI and test execution remain pending; do not treat the new regression tests as passed until the workflow runs successfully.

- Follow-up CI evidence for implementation commit `44259247e12de3ffd7635cd7926e4786a6b87b48`: push run `52786437918` (job `163388289691`) and PR run `52786451368` (job `163388336229`) both failed before runner allocation (`runner_id: 0`, empty runner name, zero steps). The tests did not execute; this is an Actions runner infrastructure failure, not a test result.


## Specialist provider boundary hardening — 2026-12-30

- Expanded pre-provider and post-provider secret scrubbing to cover AWS access-key IDs, Google API keys, Stripe live/test secret and restricted keys, and PEM private-key blocks, in addition to existing assignment, bearer, GitHub, Slack, and OTP patterns.
- Provider timeout configuration now rejects booleans, non-numeric values, non-finite floats, values below one second, and values above 120 seconds before specialist tools are registered.
- Added regression coverage for each additional secret family, provider-returned AWS key material, valid timeout forwarding, and invalid/oversized timeout values.
- Test-first commit: `d6e08a4ea6fcaa3051c68be199f43def7aa427b8`; implementation commits: `338d2f4e9f68ebf964f2231c5a08dc12d29781f0` and `831e4a8a9d72eb0e308e714308f4788569a861bc`.
- Exact-head automated test execution is pending because recent Windows Actions jobs failed before runner allocation. These new tests are not yet claimed as passed. Secret-pattern redaction is defense in depth, not a guarantee that every secret format can be detected.

- Follow-up regression coverage also verifies every new secret family is scrubbed from provider-returned text, invalid timeout settings leave the registry untouched, and the same bounded timeout reaches every team specialist and the final QA call. Test commit: `9c013aaff9df8b888dd8ed100f68f7901684ea4e`.


## AI provider boundary hardening — 2026-12-30

- Provider response bodies are now read with a strict 2,000,001-byte ceiling; oversized responses fail closed before JSON parsing.
- HTTP error bodies are no longer copied into exceptions, preventing provider payloads from exposing tokens or customer data in logs/UI. Connection errors now use a generic safe message instead of echoing exception details.
- Provider timeout is validated as a finite numeric value from 1 to 120 seconds, rejecting booleans, non-numeric values, NaN/infinity and out-of-range values before network access.
- Tool orchestration controls are validated before network access: rounds 0–8, calls per round 1–8, arguments 1–65,536 bytes, and serialized results 1–64,000 characters.
- Added regression tests for timeout edge cases, unsafe limits, bounded response reads, and private HTTP error payload suppression. Test commits: `4f19547d9969e9259a98243325cd324a79088e11`, `d677f9da6df0fadeba9bc7a1446318e014ce0391`, `452db4454139d4385e4aa0e81e5fa08196f2d030`, `a9f53f20c4976298d67b5388b766845fce8cef47`.
- Implementation commits: `31ac3b853a4d3e831f2a38214bfca0ee56f194e6`, `452db4454139d4385e4aa0e81e5fa08196f2d030`.
- Automated test execution is pending: recent GitHub Actions jobs fail with runner ID 0 and no executed steps. These tests are not yet claimed as passed.


## File-to-model secret scrubbing — 2026-12-30

- Extended FileTools.read_text_file() redaction to cover AWS access-key IDs, Google API keys, Stripe live/test secret and restricted keys, and PEM private-key blocks, complementing existing assignment, bearer, GitHub, Slack, and OTP filters.
- Added parametrized regression tests confirming these credential families are removed before file text can enter assistant context.
- Test commit: 13e375f7a28abc1c9d0ecccd9450f07928694a1e; implementation commit: 9b87a3c691f60b8c5cbfc0019fb12861f1a11e73.
- Verification remains pending while GitHub Actions jobs fail before runner allocation; no new test result is claimed.


## Memory privacy and validation hardening — 2026-12-30

- Expanded local memory secret rejection to include AWS access-key IDs, Google API keys, Stripe live/test secret and restricted keys, and multiline PEM private-key blocks.
- Memory confidence now explicitly rejects NaN and positive/negative infinity, in addition to booleans and out-of-range values.
- Memory list/search now require include_expired to be an actual boolean, preventing truthy strings or integers from silently exposing expired records.
- Added 22 parametrized/regression cases across provider-secret rejection, finite confidence validation, expiry-visibility flag typing, and update atomicity. PEM fixtures include actual multiline key blocks.
- Test commits: d3b1b4660e67b64ea27321e64ee7444deee81f0e and 83f70dacf093004c8d73a34cf0cd35bc6a291548. Implementation commits: e02f52f01e5a87a1029a974b01d23296b69d752c, ca66bbb9d71f9020aef7ec1f93e2a3bd65d2a18c, ab93572656c3cd3755a92e944eec92666e21d56e.
- Automated execution is pending because the latest GitHub Actions runner allocation issue remains unresolved. These new tests have not been reported as passing.

## Mission result storage bounds — 2026-12-31

- MissionStore now caps serialized step results at 64 KiB before opening a database transaction. This prevents direct store callers from persisting unbounded result payloads even when they bypass the MissionRunner's existing 16 KiB result sanitizer.
- Oversized results are rejected before changing the step from RUNNING, preserving the original execution state for safe handling.
- Added regression tests for rejection without state mutation and acceptance of a result at the encoded size boundary.
- Test-first commit: `954c6695608e7cac0701acdacb3fa4eaa525d5ef`; implementation commit: `61de00615fe91b55e00fa38e00aba24a69fbc801`.
- Automated execution remains pending because the latest known GitHub Actions failure occurred before runner assignment. These tests are not claimed as passed.

## Mission payload structure bounds — 2026-12-31

- Mission step inputs and stored results are validated iteratively before JSON serialization.
- Enforces a maximum nesting depth of 8, 4,096 total values, 128 keys per object, 256 items per array, 50,000 characters per string/key, finite numeric values, and string-only object keys.
- Preserves existing encoded-size ceilings: 16 KB for step inputs and 64 KB for step results.
- Circular structures and excessive nesting/container sizes fail closed before database state changes.
- Added regression coverage for deep nesting, excessive node counts, invalid object keys, oversized containers and circular input/result structures.
- Test execution and Windows packaging remain unverified until GitHub Actions runs on the exact current commit; no test pass is claimed.




## Mission plan JSON bounds — 2026-12-31

- Mission creation now applies the same iterative JSON shape validation used for persisted step inputs/results before serializing a plan.
- Plan data is limited to depth 8, 4,096 total values, 128 keys per object, 256 items per array, 50,000 characters per string/key, finite numbers and string-only object keys; encoded storage remains capped at 256 KB.
- Circular, deeply nested, oversized-structure and invalid-key plans are rejected before a mission or activity event is written.
- Ten regression tests cover depth, total values, object keys, cycles, finite numbers, string length, encoded size, unsupported containers, detached persistence and absence of partial database state. Exact-head CI execution remains pending; no test-pass claim is made until the workflow actually runs.


## Mission dependency and completion invariants — 2026-12-31

- The persistent MissionStore now independently blocks a step from starting until every declared dependency is in COMPLETED state; failed, interrupted, pending or running prerequisites cannot be bypassed by calling the store directly.
- Mission transition to COMPLETED is rejected while any persisted step is not COMPLETED. Legacy missions without persisted step rows retain their existing completion behavior.
- Added regression tests for dependency ordering, dependency failure, successful dependent execution, premature completion rejection and valid completion after all steps finish.
- Exact-head Windows CI execution remains pending because the hosted runner jobs have been failing before workflow steps are assigned. These tests are not yet reported as passing.


## Mission recovery resume guard — 2026-12-31

- A paused mission cannot resume while any persisted step remains `RUNNING`; this prevents duplicate execution after an incomplete pause.
- A paused mission cannot resume while any step remains `INTERRUPTED`; each uncertain external outcome must be reviewed and explicitly authorized for retry first.
- Recovery preserves completed step results and quarantines only steps that were still running.
- Added regression tests for unresolved interrupted steps, in-flight steps, retry authorization sequencing, and preservation of completed work.
- Exact-head Windows CI and installer verification remain pending. No test pass is claimed until the workflow actually executes.


## Mission scheduling, bounded retries and recovery — 2026-12-31

- Persistent missions now support optional timezone-aware ISO 8601 scheduled times, normalized to UTC, with a database migration for existing installations.
- Due-queue queries return only queued missions whose schedule has arrived; immediate missions are returned first. Queued missions cannot be promoted to PLANNED before their scheduled time.
- Queued missions can be rescheduled with an append-only audit event. Non-queued missions cannot be rescheduled.
- Mission Control exposes `mission.list_due` and `mission.run_due`; scheduler batches are limited to 1–20 missions and use the normal MissionRunner, specialist capability allowlists, permission context and Emergency Stop guard.
- `run_due` is a bounded scheduler tick invoked by the host/tool; a persistent background timer/service and automatic startup scheduling are not yet implemented.
- Each persisted step has a hard maximum of three execution attempts across failed and interrupted runs. Retry authorization cannot exceed this budget.
- Added regression coverage for due-time visibility, UTC normalization, invalid/naive timestamps, rescheduling rules, old-database migration, early-run prevention, bounded batch execution, Emergency Stop behavior and retry exhaustion.
- The exact-head Windows test and installer workflow must complete before these changes are considered verified. GitHub Actions runner failures with no workflow steps are not test results.


- Scheduler batch processing isolates a malformed mission as a generic `ERROR` result and continues with other due missions; detailed exception text is not returned.
- The assistant-facing due-queue tool returns mission metadata only and omits raw plan/input payloads.


## Mission dependency graph planning

- Mission plans now accept forward references and are validated as a bounded dependency graph (maximum 100 steps).
- A stable topological sort preserves original order among steps that are ready at the same time, keeping sequential execution deterministic.
- Unknown dependencies, self-dependencies, duplicate edges, malformed IDs and cycles are rejected before any step is dispatched.
- Regression coverage includes forward references, dependency-order execution, diamond graphs, stable ordering, 100-step bounds and invalid graph cases. Exact-head CI must execute these tests before the behavior is considered verified.


## Mission observability and audit pagination — 2026-12-31

- Added cursor-based mission event pagination (1–200 events per page) with stable ID cursors, chronological ordering, and a bounded extra-row check for `has_more`.
- Added aggregate step summaries for pending/running/completed/failed/interrupted states and total attempts; summaries never include step input or result payloads.
- Added bounded execution snapshots that expose mission metadata, aggregate counts and safe event metadata while omitting the saved plan, step inputs, step results and event detail text.
- Exposed read-only `mission.snapshot` and `mission.events` tools through the existing ToolRegistry permission boundary.
- Added 21 focused regression test functions covering pagination, cursor boundaries, invalid inputs, safe-field allowlists, aggregate counts, snapshot limits and read-only tool behavior.
- These changes are source/test additions only. They are not verified until exact-head CI actually executes the test suite and Windows packaging.


## Mission Control observability expansion — 2026-12-31

- Added `MissionStore.get_overview`: bounded recent mission metadata, fixed status counters, active-work count and due-queue count, with injectable timezone-aware time for deterministic callers.
- Added `mission.overview` as a read-only ToolRegistry action; the dashboard view never returns saved plans, step inputs, results or free-form mission details.
- Mission observability now includes `mission.snapshot` for safe per-mission metadata and aggregate step counts, plus `mission.events` for cursor-paginated audit metadata.
- Event pagination is bounded to 200 records per page, uses stable event-ID cursors, preserves chronological order and excludes free-form event details from the new read-only page API.
- Step summaries expose only aggregate counts and attempts across PENDING, RUNNING, COMPLETED, FAILED and INTERRUPTED states.
- Added 34 focused regression test functions in `tests/test_mission_observability.py`, including parameterized input boundaries, cursor paging, privacy allowlists, status aggregation and read-only tool registration.
- Exact-head GitHub Actions and Windows packaging must run before these additions are considered tested; no installer/release is authorized by this status entry.


## Mission coordination, scheduler diagnostics and memory ranking — 2026-12-31

- Added dependency-aware ready-step summaries. Independent PENDING steps become visible as ready only after all dependencies are COMPLETED; RUNNING and waiting step IDs are reported separately.
- Readiness metadata includes step ID, title, specialist, capability and dependency IDs only. It never includes step inputs/results and does not dispatch work or introduce unsafe parallel execution.
- Added the read-only `mission.ready_steps` ToolRegistry action and included readiness metadata in bounded execution snapshots.
- MissionScheduler now returns deterministic per-outcome counts, completed/failed totals and a safe stop reason (`stop_requested` or `stop_guard_error`). Stop-guard exceptions remain redacted and fail closed.
- Memory relevant-context ranking now uses a small age-based tie-breaker after relevance/category/confidence scoring. It accepts a timezone-aware reference time for deterministic retrieval and uses that same normalized time for expiry filtering.
- Added regression tests for dependency readiness, payload privacy, scheduler result summaries and stop-guard failure behavior, plus freshness ordering, ranking precedence and deterministic expiry visibility.
- Readiness summaries are coordination metadata only: independent specialist steps are not yet executed concurrently. Exact-head CI must run before these changes are treated as verified.



## Mission recovery safety and diagnostics — latest development batch

- Unexpected runner or persistence failures now trigger best-effort quarantine of any still-RUNNING steps and move the mission to PAUSED. Uncertain external outcomes are marked INTERRUPTED; they are never automatically replayed.
- If recovery storage itself is unavailable, the original runner error is preserved and the RUNNING marker remains for a later explicit recovery attempt.
- Completed step results remain intact when a later progress/audit write fails; resuming skips already-completed steps.
- Added read-only `mission.recovery_status` diagnostics with safe status classification, bounded counts and step IDs. It does not expose plans, inputs, results or error details.
- Regression tests cover failures before step-result persistence, failures after a completed result, recovery-storage failure, safe status classification and tool payload privacy.
- These tests are committed but have not been executed locally or by GitHub Actions in this session. Exact-head CI remains required before treating the batch as verified.



## Dependency dispatch planning and memory retrieval quality — latest batch

- Added `MissionStore.get_dispatch_plan` and read-only `mission.dispatch_plan`: returns dependency-ready step IDs, waiting/running IDs and a caller-supplied worker ceiling bounded to 1–4.
- Dispatch planning is metadata only. It never starts specialist work or enables concurrent execution. Default worker ceiling is 1; a multi-worker candidate plan is only a future coordination hint, not a runtime guarantee.
- Added exact duplicate suppression to ranked memory context. Matching content is normalized by case and whitespace; the strongest-ranked copy is retained, and distinct memories with shared terms remain separate.
- Regression coverage added for dependency-ready dispatch metadata, bounded worker settings, failed dependency handling, read-only tool registration and duplicate memory suppression.
- This remains a development-only source change. No local test execution, Windows runtime verification or release packaging is claimed; exact-head CI is still required.

- Memory retrieval also supports strict category filters and suppresses exact duplicate content after relevance/confidence/freshness ranking; the highest-ranked copy is retained. Existing global/MANISHA scope boundaries, expiry filtering and output limits remain in force.
- Mission snapshots now include the same bounded, read-only dispatch-plan metadata. A multi-worker candidate count does not mean work is dispatched concurrently.


## Memory review and controlled deletion — 2026-12-31

- Added content-free MemoryStore.get_summary() aggregates for total, active, expired, category and scope counts, with optional scope filtering and a deterministic reference time. The summary never returns memory text or provenance payloads.
- Added MemoryStore.delete_many() for explicit lists of 1–100 unique positive IDs. Unscoped deletion is all-or-nothing when any ID is missing; optional scope restriction prevents deleting matching IDs from another scope and reports only the IDs actually removed.
- Bulk deletion runs inside one SQLite transaction. Inputs are validated before database mutation; duplicate, boolean, non-positive, oversized and malformed ID collections are rejected.
- Added regression coverage for scope isolation, atomic missing-ID rejection, empty scoped matches, aggregate expiry/category/scope counts and invalid arguments. These tests are committed but have not yet executed in this session.
- This adds storage APIs only; no new autonomous deletion, scheduled purge or user-facing destructive tool was enabled. PR #27 remains Draft and unmerged.


## Atomic mission dispatch claim — 2026-12-31

- Added a SQLite BEGIN IMMEDIATE claim operation so concurrent MissionRunner instances, including instances using separate store connections, cannot both claim and dispatch the same mission.
- Claiming checks the current persisted mission state and scheduled due time inside the transaction. A future queued mission remains queued; a running or terminal mission cannot be claimed again.
- A paused mission cannot be claimed while any step remains RUNNING or INTERRUPTED. Existing explicit recovery and retry review requirements remain in force.
- MissionRunner now requires the atomic claim before dispatching any specialist work and returns a safe non-dispatch outcome when another runner wins the claim.
- Added regression tests for competing store connections and two runner instances synchronized at the claim boundary. These tests are committed but have not executed because the latest GitHub Actions job failed before runner assignment and reported no workflow steps.
- This is a durable single-mission claim foundation, not parallel step execution, distributed lease expiry, or proof against a process that is forcibly terminated mid-side-effect. Exact-head Windows CI and device verification remain release gates.


## Graceful mission cancellation — 2026-12-31

- Added a persistent cancellation-request flag with an additive SQLite migration for existing databases.
- Queued and non-running eligible missions can be cancelled immediately. A running mission records a cancellation request and completes the currently executing specialist call rather than forcibly terminating it; cancellation is finalized at a safe step boundary.
- Step-start persistence checks the mission cancellation flag inside the same SQLite write transaction, closing the race where a new step could start after a cancellation request.
- Completed step results are preserved. An interrupted in-flight step remains INTERRUPTED for review; cancellation never silently retries or erases its uncertain outcome.
- Added the guarded `mission.cancel` tool, requiring explicit positive cancellation intent and the exact mission ID. Negated or ambiguous requests are rejected. A dedicated non-reversible `cancel` permission kind requires autonomy level 2 for ordinary local execution and is recognized by Full Control only inside an active user-authorized task; Emergency Stop still denies it.
- Final completion and cancellation are resolved atomically in the mission transition transaction, so a late cancellation request cannot be overwritten by a COMPLETED status.
- If a cancellation request survives a process crash and recovery moves the mission to PAUSED with an interrupted step, repeating the explicit cancel action finalizes CANCELLED while preserving the INTERRUPTED step and its attempt count.
- Regression tests cover queued cancellation, cancellation during a running or failed step, cancellation during the final step, interrupted-step preservation, atomic step-start and final-completion races, explicit tool intent/ID validation, permission-level boundaries and legacy database migration.
- Tests are committed but have not been executed locally or by GitHub Actions in this session. The latest runner-allocation failure remains an unverified CI blocker; Windows runtime and installer checks remain pending.


## Bounded mission execution batches — 2026-12-31

- MissionRunner now accepts a strict per-invocation step budget from 1 to 100; default is 20 steps, keeping a long plan from monopolizing one run.
- At the budget boundary, the mission pauses at a safe step boundary. Completed results remain persisted and are skipped on the next explicit run; the next pending step is not started and its attempt counter is unchanged.
- Existing cancellation checks, Emergency Stop checks, dependency ordering, attempt ceilings and uncertain-outcome recovery remain in force.
- Added regression coverage for invalid limits, pause/resume without replay, exact-boundary completion and preserving the pending step's attempt count.
- These tests are committed but not executed in this session. GitHub Actions currently fails before a runner is assigned; this feature is not claimed as test-verified.
- The step budget does not forcibly terminate a specialist handler already in progress. It is enforced only between steps so external side effects are not abandoned mid-operation.


## Mission wall-clock execution budgets — 2026-12-31

- MissionRunner now applies a strict per-invocation wall-clock budget (default 60 seconds; accepted range 1–300 seconds) in addition to the existing 1–100 step budget.
- Elapsed time is measured with a monotonic clock and checked only at safe step boundaries. A specialist call already in progress is not forcibly killed; it may finish after the budget and its result is persisted before the next boundary pauses the mission.
- Budget exhaustion pauses the mission with a safe reason and budget_exhausted=max_duration_seconds; completed work is preserved and the next explicit run resumes without replay.
- Invalid booleans, strings, non-finite values and out-of-range limits are rejected before mission state changes.
- Added regression tests for elapsed-time pause, invalid values and normal completion within budget. Tests are committed but have not been executed; exact-head CI and Windows runtime checks remain release gates.


## Mission worker lifecycle and heartbeat diagnostics — 2026-12-31

- Added additive SQLite columns for worker identity, worker start time and last heartbeat time; existing mission databases are migrated without replacing mission records.
- MissionRunner now claims work with a unique per-runner worker ID and refreshes its heartbeat at safe execution boundaries, before dispatch and after a specialist returns.
- Heartbeat refresh, step start/finish/interruption, progress writes and runner status transitions require the exact active worker identity inside their SQLite write transactions. Runner-triggered crash quarantine also checks ownership atomically, preventing an older runner from modifying or pausing a newer worker's claim.
- Added bounded read-only worker diagnostics with heartbeat age and an explicit stale classification. The diagnostic API and `mission.worker_status` tool never reclaim a mission, change its status or replay work.
- Staleness is a warning signal only: a long-running specialist call may exceed the heartbeat threshold because no background heartbeat thread is started. Recovery remains an explicit action and uncertain side effects remain quarantined.
- Regression tests cover additive migration, worker identity, heartbeat ownership, stale classification, no automatic reclaim, input bounds, runner integration and read-only tool registration.
- These tests are committed but have not been executed in this session. Exact-head GitHub Actions and Windows runtime verification remain required; no test-pass claim is made.


## Browser navigation authorization hardening — 2026-12-31

- The `desktop.open_url` tool now requires the complete HTTP(S) URL to appear as a complete URL token in the original user request before navigation is attempted.
- A URL suggested by page content, generated by the model, or supplied only in a tool payload is rejected even when it is otherwise a public HTTP(S) URL.
- URL matching strips only common trailing sentence punctuation and does not accept prefix matches (for example, a requested `/help.evil` URL cannot authorize `/help`).
- Added regression tests for absent URLs, page-suggested alternate URLs and URL-prefix confusion. These tests are committed but have not been executed; exact-head CI and Windows runtime verification remain required.


## Specialist concurrency resource guard — 2026-12-31

- Independent specialist and team-review provider calls now share a process-wide semaphore capped at three simultaneous provider requests, including across multiple concurrent team invocations.
- Waiting for a provider slot is bounded by the configured provider timeout; capacity exhaustion fails that specialist call safely and is represented through the existing partial-result handling.
- Specialist agents remain advisory-only and tool-less. This limits simultaneous provider calls; it does not introduce parallel desktop actions or mission-step execution.
- Added a regression test that invokes two three-agent teams concurrently and asserts the shared provider-call ceiling. The test is committed but has not executed; exact-head CI and Windows runtime verification remain required.


## Browser destination canonicalization and specialist slot cleanup — 2026-12-31

- Public HTTP(S) browser navigation now canonicalizes internationalized hostnames and DNS root dots before checking local-only host suffixes and literal IP addresses. It rejects percent-encoded hostnames, malformed repeated root dots, embedded URL credentials, non-HTTP schemes, and non-public literal IP addresses.
- Regression coverage includes trailing-dot localhost and local domains, trailing-dot private/loopback IP literals, Unicode DNS dot normalization, embedded credentials, non-HTTP schemes, and a valid public HTTPS destination.
- Specialist provider concurrency remains capped globally at three; a new regression verifies provider capacity is released even when a provider call raises, allowing a subsequent call to proceed.
- Tests are committed but remain unexecuted because the latest GitHub Actions jobs continue failing before runner assignment. Windows runtime behavior and DNS/browser canonicalization still require real environment verification before release.

- Browser URL validation additionally rejects browser-compatible alternate numeric IPv4 spellings (decimal, octal and hexadecimal forms) that Python's strict IP parser does not recognize as literal IP addresses; regression tests cover loopback examples.


## Advanced Excel — multi-workbook reconciliation

- Excel Workspace can select up to six .xlsx / .xlsm workbooks at once.
- Added read-only batch workbook inspection, common-range reading (up to 500 cells per file), and key-based comparison for a shared worksheet, exact key header and explicitly selected comparison columns.
- Reports missing keys, duplicate keys, blank-key rows and field mismatches. Duplicate-key rows are excluded rather than silently choosing a record; same-named files receive distinct display labels.
- Batch reads are bounded to 100,000 data rows per workbook. Returned detail is bounded (up to 1,000 mismatch/missing/duplicate/blank samples and 100 record samples) with separate counts/truncation flags, preventing oversized model payloads. Source workbooks are never modified by these batch-analysis tools.
- Existing single-workbook formula, fill, chart and native PivotTable operations remain available; edits continue to target a new _MANISHA output copy.
- Regression tests cover one-to-six workbook bounds, shared-range reads, missing/duplicate/blank keys, column validation, row limits, date serialization, duplicate filenames and bounded report payloads.
- Exact-head CI has not yet executed these tests. Native PivotTable behavior still requires real Microsoft Excel desktop on Windows. Batch comparison reads stored cell values/formula expressions; it does not calculate formulas or guarantee cached formula values are fresh. Complex workbook fidelity and formula recalculation remain unverified.


## Advanced Excel specialist knowledge batch

- Expanded the Excel specialist's system instructions to cover Excel formulas (including XLOOKUP, SUMIFS, dynamic arrays, LET/LAMBDA), formula auditing, data cleaning, dates/identifiers, tables, PivotTables/PivotCharts, Power Query, Power Pivot/DAX, VBA/Office Scripts safety, file-format compatibility and six-workbook reconciliation.
- Added `docs/EXCEL_SPECIALIST_PLAYBOOK.md` as the detailed reference for workflows, examples, error diagnosis and pre-delivery quality gates.
- Added a regression test that checks the Excel specialist prompt contains core knowledge areas. This test is committed but must execute on a runner before being considered passed.
- No claim is made that Excel formulas are recalculated by openpyxl or that native pivots/macros work without the relevant installed Excel runtime.


## Excel report formatting batch

- Added `ExcelTools.format_workbook_copy` to create a separate XLSX/XLSM report copy with readable header styling, optional freeze panes, validated AutoFilter and bounded column widths.
- Registered `excel.format_report_copy` in the Excel Workspace and updated the chat instructions to inspect the sheet and use exact header rows. The tool refuses source overwrite, existing-output overwrite, invalid header rows and AutoFilter with blank/duplicate headers.
- Added unit tests for formatting, source preservation, overwrite protection, invalid headers and registry integration. These tests are committed but have not run because GitHub Actions continues to fail before runner assignment.
- This operation changes presentation only; it does not recalculate formulas, create native PivotTables or guarantee round-trip fidelity for unsupported workbook features.


## Consolidated advanced Excel execution batch

- Added literal-text cleanup that trims outer whitespace only, preserving formula expressions and identifier strings, and writes to a separate copy.
- Added bounded static formula/error audit for one workbook and up to six selected workbooks. It reports stored formulas and error cells but does not calculate formulas.
- Added rollback-aware batch workflows for report formatting, text cleanup and writing one explicit formula to one exact cell across up to six workbooks. Each output is a separate copy; source files are unchanged.
- Added KPI dashboard generation to a new `MANISHA_Dashboard` worksheet, including row counts, numeric total, category count, blank-category/non-numeric metric exceptions, category aggregation and a bar chart.
- Registered the workflows in the Excel Workspace tool registry and updated specialist guidance. Regression coverage includes six-file operations, rollback, formula audits, dashboard generation and tool registration.
- The new tests are committed but not executed because GitHub Actions has not assigned a runner. Real Microsoft Excel recalculation, native Power Query/Power Pivot authoring, VBA execution and Windows COM PivotTable smoke tests remain separate runtime gates.


## Final consolidated Excel batch notes

- `excel.batch_put_formula` writes the same formula into one exact cell across up to six selected workbooks, producing separate copies and preserving the source workbooks.
- `excel.create_dashboard` produces a new dashboard sheet with KPI totals, category counts, exception counts, grouped sums and a bar chart.
- Dashboard numeric totals include valid numeric metric values even when the category is blank; blank categories are excluded from category aggregation and reported separately.
- Formula audits are static inspection only. OpenPyXL does not calculate formulas; cached values may be stale. Native PivotTables require installed desktop Excel on Windows. Power Query/Power Pivot authoring and VBA execution are not implemented.
- All newly added Excel regression tests are committed but have not executed: the exact-head Push and PR jobs failed before runner assignment (`steps: null`). No new tests are marked passed.


## GitHub Actions runner-allocation investigation — 2026-12-31

- GitHub's public status page marked the December 30–31 Actions runner-start-delay incident Resolved and currently reports Actions Operational. This establishes that the announced platform incident was closed; it does not prove every repository/account has recovered.
- Re-ran the latest original PR workflow: run `52898159400`, attempts 1–3. Attempt 3 job `163767380716` failed in about two seconds with `runner_id: 0`, empty `runner_name`, `runner_group_id: 0`, and `steps: []`. No runner log blob was available.
- Added a temporary minimal workflow using only `echo` and `python --version` on both `ubuntu-latest` and `windows-latest`. Its PR run `52898671078` and push run `52898664284` both failed for both OS labels before any step executed. This isolates the failure from MANISHA's build/test commands.
- Added the same two-OS runner probe as a separate job in the existing Windows build workflow. PR run `52898720723` and push run `52898712441` show the Ubuntu probe, Windows probe and Windows build all failing before runner assignment, with no workflow steps.
- Workflow file `.github/workflows/windows-build.yml` is active. The repository is enabled and not archived. The runner-allocation evidence does not establish whether the remaining cause is an account/repository policy or billing restriction, runner provisioning, or another GitHub-side condition. No billing upgrade or paid service was attempted.
- The GitHub connector cannot read the check-run annotation payload or account billing/Actions usage settings. The run summary has one annotation; its exact message must be checked in the GitHub Actions UI or account settings before assigning a billing or policy root cause.
- The standalone diagnostic workflow was removed after it confirmed the same failure. The two-OS probe remains in the main workflow temporarily so the next successful run can verify runner allocation independently of the build.
- **Test status:** no Python pytest, C++ CTest, Rust Cargo tests, native ABI verification, Windows packaging or installer artifact generation ran in these failed jobs. No pass/fail result for source tests is inferred from a pre-runner failure.
- **Next unblock:** inspect the annotation on a failed job and the repository owner's Actions usage/budget/permissions; then retry once that condition is cleared. Keep PR #27 Draft, open and unmerged. Do not publish an installer before the exact-head CI and Windows smoke-test gates pass.


- Follow-up on the latest code commit `5ed6c2ca7b7bf5ba7fa6207e144dc55c3e43f1ee`: Push run `52898816148` and PR run `52898822293` both completed as failures. Each run shows `runner_id: 0`, empty `runner_name`, and `steps: []` for the Ubuntu probe, Windows probe and Windows build. Each failed check has one annotation, but its message is not exposed by the connected GitHub read tool. The run detail pages are the place to inspect that annotation.


## Excel data-quality profiler — 2026-12-31

- Added `excel.profile_workbooks`, a read-only profiler for every worksheet across up to six selected XLSX/XLSM files.
- It reports blank rows/cells, exact duplicate rows and bounded row samples, per-column unique/non-empty counts, type distributions, numeric totals/min/max, date ranges, formula counts, stored error-cell counts, outer-whitespace anomalies and leading-zero text signals.
- Each sheet is bounded to 100,000 data rows, 512 columns and 2,000,000 analyzed data cells by default; header names must be nonblank and unique. The profiler never edits source files, removes duplicates, normalizes identifiers or recalculates formulas.
- Added regression tests for multi-file profiling, data-quality metrics, formulas/errors, row/column bounds and invalid headers. Tests are committed but not yet executed because GitHub Actions hosted runners are blocked by exhausted included Actions compute usage; local execution has not yet been performed in this session.


## Excel reconciliation report export — 2026-12-31

- Added `ExcelBatchTools.create_reconciliation_report` and registered `excel.export_reconciliation_report`.
- Creates a new collision-safe XLSX beside the first selected workbook with Summary, Missing Keys, Duplicate Keys, Blank Keys, Mismatches and Matched Records sheets.
- Reuses the read-only key reconciliation semantics: blank/duplicate keys are excluded rather than guessed; detail samples are bounded; source workbooks remain unchanged; formulas are not recalculated.
- Added tests for exported report content, collision-safe naming, and invalid-column rejection. Tests are committed but not executed yet because hosted Actions compute is exhausted; no runtime pass is claimed.


## Excel workbook consolidation — 2026-12-31

- Added `ExcelBatchTools.consolidate_workbooks` and registered `excel.consolidate_workbooks`.
- Appends non-empty rows from up to six workbooks only when exact worksheet headers match; adds Source Workbook provenance and optional duplicate/blank-key audit.
- Retains duplicates, skips/counts fully blank rows, and writes a new collision-safe workbook with Consolidated Data, Summary and Duplicate Keys sheets.
- Bounds combined rows to 100,000 and analyzed data cells to 2,000,000; source files remain unchanged and formula expressions are not recalculated.
- Added regression tests for six-source append, duplicate key reporting, schema mismatch rejection and row/cell limits. Tests are committed but not executed.


- Follow-up hardening: reconciliation report strings are emitted as literal text, preventing source values that resemble formulas from executing. Consolidation preserves native date/value types and distinguishes stored formula cells from literal formula-like text. Added regression coverage for both cases. The full Excel batch test file now contains 38 test functions; none of the new cases has been executed in this session.


- Consolidation memory bound tightened to 500,000 analyzed data cells (while retaining the 100,000 combined-row and 512-column caps); the read-only profiler retains its independent 2,000,000-cell limit.


## Warehouse stock movement audit — 2026-12-31

- Added `ExcelBatchTools.audit_stock_movement` and registered the read-only `excel.audit_stock_movement` tool for up to six selected workbooks.
- Computes expected closing stock as Opening + Inward - Outward and variance as Actual Closing - Expected Closing; classifies exact matches, within-tolerance differences, shortages and surpluses.
- Flags duplicate SKUs per workbook, blank SKUs and invalid quantities. Duplicate rows are never aggregated or silently deduplicated; formula cells, text, blanks, booleans, non-finite numbers and arithmetic overflow are not coerced or recalculated. Rows with ancillary notes are retained rather than skipped.
- Reports bounded row samples plus complete per-file and overall counts; sources remain unchanged. Limits are 100,000 data rows per workbook and 1,000 returned details.
- Added seven regression tests for variance/tolerance, data-quality exceptions, six-workbook support, invalid parameters, formula/non-finite values, arithmetic overflow and rows containing ancillary notes. Tests are committed but not executed in this session; GitHub Actions runner usage remains blocked, and no runtime pass is claimed.


## Order → dispatch → delivery reconciliation — 2026-12-31

- Added a dedicated read-only reconciliation engine in `manisha/tools/fulfillment_reconciliation.py` and registered `excel.reconcile_fulfillment_flow`.
- Supports three distinct role-specific workbooks selected by index from 3–6 selected files. Matches Orders → Dispatch by Order ID and Dispatch → Delivery by AWB.
- Compares ordered, dispatched and delivered quantities with configurable non-negative tolerance; classifies pending dispatch, cancelled/failed dispatch exceptions (cancelled/canceled, void, failed, rejected), in-transit/not-delivered, delivered, delivery exceptions and data exceptions. Cancelled/failed dispatches are not counted as dispatched or delivered.
- Flags duplicate/blank keys, duplicate dispatch AWBs and invalid quantities; duplicate keys/AWBs are excluded from joins. Blank dispatch AWBs are data exceptions. Formula values are not recalculated; source files remain unchanged.
- Bounded to 100,000 rows and 512 columns per workbook, with up to 1,000 detail records. Assumes one row per order and one row per AWB; split shipments and multi-line orders require prior aggregation.
- Added ten focused reconciliation tests, one cancelled-dispatch regression test and three MIS export tests (14 total) in `tests/test_fulfillment_reconciliation.py`. Tests are committed but not executed; hosted GitHub Actions remain blocked before workflow steps by the existing account runner-usage restriction.


- Added `excel.export_fulfillment_mis_report` to create a separate collision-safe XLSX with Summary, Order Details and Data Quality sheets. Aggregate counts are complete; row-level details are bounded to 1,000 and truncation is explicit. Formula-like source identifiers are written as literal text. Added report-sheet and no-overwrite regression tests.


## Date-wise SLA, ageing, courier exceptions and RTO dashboard — 2026-12-31

- Added `manisha/tools/fulfillment_operations.py` with read-only `analyze_fulfillment_operations` and collision-safe `export_fulfillment_operations_dashboard`.
- Registered `excel.analyze_fulfillment_operations` and `excel.export_fulfillment_operations_dashboard`.
- Computes date-wise order/delivery/SLA-breach/RTO/exception counts, explicit as-of-date SLA status, ageing buckets (0–2, 3–5, 6–7, 8+), courier-wise shipment/delivery/SLA/exception/RTO metrics, duplicate/blank identifiers, invalid date cells and future order/dispatch/delivery dates and impossible date-sequence flags.
- SLA and ageing use the supplied date columns and explicit as-of date; no live carrier API or current system clock is used. Formula cells are not recalculated. The report has Summary, Daily SLA, Courier Exceptions, Aging & RTO and Shipment Details sheets, plus KPI and courier-exception bar charts.
- Source workbook remains unchanged; report output is collision-safe and formula-like text identifiers are stored literally. Full aggregate counts are independent of the 1,000-row detail sample; source scan is capped at 100,000 rows and 512 columns.
- Added 17 focused tests in `tests/test_fulfillment_operations.py`; runtime execution remains pending because GitHub Actions hosted runners are blocked before steps by the account usage restriction. No test pass is claimed.


## Courier ranking, period MIS and RTO reason analysis — 2026-12-31

- Added `manisha/tools/fulfillment_mis.py` with read-only `analyze_courier_mis` and collision-safe `export_courier_mis_report`.
- Registered `excel.analyze_courier_mis` and `excel.export_courier_mis_report` for the active Excel workspace's selected shipment workbook.
- Adds daily, ISO-weekly and monthly order-date MIS; courier shipment/delivery/RTO/exception rates and ranking; and grouped explicit RTO reasons. Blank values are surfaced as Unspecified rather than guessed.
- Invalid/future order dates are counted and excluded from period totals; formulas are not recalculated; source workbooks remain unchanged.
- Export creates seven sheets with a 1,000-row detail sample, collision-safe output naming and literal-safe source strings.
- Added eight focused regression tests covering ISO week grouping, reason grouping, courier rates/ranking, invalid/future dates, validation, formula dates, and export safety. Tests have not yet been executed; no pass is claimed.


## Exportable multi-workbook stock movement audit — 2026-12-31

- Added `manisha/tools/stock_audit_report.py` and registered `excel.export_stock_movement_audit_report`.
- The new export workflow runs the existing read-only stock movement audit across up to six selected workbooks and writes a separate three-sheet report: Summary, Workbook Summary and Stock Details.
- Summary includes 13 aggregate metrics; per-workbook counts are retained and row-level details remain bounded to the audit's existing sample limit.
- Output allocation is collision-safe; source files are unchanged; formula-like identifiers are stored as literal strings. The report warns that arithmetic variances are not proof of physical loss.
- Added three focused export tests. Tests are committed but not executed; CI allowance/restriction status remains to be checked before claiming test results.


## MANISHA VISION AI — live scene understanding

- Added an explicit-consent live camera workflow with a visible camera-on state, camera selector (indices 0–4), live preview popup and Stop control.
- Frames are downscaled to at most 1280×720, JPEG encoded, limited to 2 MiB each and sampled every 2 seconds by default (core interval range 1.5–10 seconds). The session never writes frames or video to disk.
- The OpenCV camera adapter is optional and free: install with `pip install ".[vision]"`. A compatible vision-capable provider/model must also be configured; provider availability and cost depend on the user's own provider plan. MANISHA itself does not require a paid service.
- Leaving the Vision AI page, stopping the camera, or closing MANISHA stops the capture worker. Camera access is never automatic at application startup.
- Scene instructions cover people as generic visible subjects/actions only; face identity and sensitive-trait inference are explicitly prohibited. The previous bounded scene summary is passed as temporal context, but this is not a dedicated object-tracking engine. Ambiguous objects must be marked uncertain.
- Frames are sent to the configured vision provider for analysis. MANISHA does not record or persist them, but provider-side handling is governed by that provider's privacy and retention terms.
- Added non-blocking follow-up Q&A against the latest in-memory camera frame. Added a research panel with user-entered topics and separate Web, Photos, Videos and News search actions; these open the user default browser and do not scrape, embed or verify third-party results inside MANISHA. Search topics are length-bounded and encoded into fixed HTTPS provider URLs.
- Dedicated local object detection, persistent track IDs, frame-to-frame bounding-box tracking, and embedded/verified media cards remain future work. Added focused tests for camera bounds/lifecycle, JPEG provider payload, privacy prompt and research URL validation. Tests have not been executed in this session; hosted CI remains subject to the existing Actions allowance restriction. Real camera, permission, popup, browser and provider smoke tests remain pending.


## Local Vision AI detection and tracking foundation — 2026-12-31

- Added an optional OpenCV DNN adapter for user-supplied YOLOv8 ONNX models and plain-text label files. MANISHA does not download model weights; model files are loaded locally and camera frames are never sent to a detector service.
- Added bounded model/label file checks, YOLOv8 output parsing for the documented 640×640 single-output layout, confidence filtering, class-aware non-maximum suppression, and a bounded greedy IoU tracker with stable IDs and movement labels.
- Live camera sessions can combine the local detector with configured cloud scene analysis, or run local detection without a cloud provider. The Vision AI page now lets the user select a local ONNX model and its labels file; model selection is optional.
- Local tracking IDs are session-scoped and are not biometric identity. The detector is a general object detector; it does not identify people.
- Limitations: only YOLOv8-style ONNX output with four box values plus one score per supplied class is supported; YOLOv5/objectness outputs, segmentation, pose, custom dynamic input sizes, GPU acceleration and model downloads are not supported. Detection quality and speed depend on the user's chosen model and computer.
- Added focused parser, non-maximum suppression, multi-object tracking, expiry and local-only session tests. Tests are added but have not been executed in this session; no pass is claimed. No Actions run was requested for this batch.

## Consolidated capability status and permission hardening — 2026-12-31
- **Vision AI:** cloud scene understanding plus optional user-supplied local YOLOv8 ONNX detection/tracking are implemented. The local detector supports bounded confidence filtering, non-maximum suppression and class-aware IoU track IDs. It is not a universal open-world classifier; model/label compatibility and real-camera behavior require device validation. Research actions open external search pages; verified media cards are not embedded in the popup.
- **Advanced Excel:** up to six workbook profiling, reconciliation, consolidation, formula/static audits, safe output copies, stock movement audit and dashboard/report exports are implemented. Formula recalculation, native PivotTable/Power Query authoring and VBA execution are not claimed.
- **Warehouse Intelligence:** read-only order→dispatch→delivery reconciliation, stock movement audit, SLA/ageing, courier/RTO MIS and exports are implemented. Live Uniware/GeM/courier integrations and automatic stock/order mutation are not implemented.
- **Automation:** bounded missions, specialist dispatch, browser/desktop task controls, approvals and recovery paths are implemented in stages. Long-running specialist calls are not forcibly terminated mid-call; live integrations still require configured connectors and device testing.
- **Reliability & Security:** deny-by-default tool permissions, Emergency Stop, bounded input/output, backups, secret redaction and regression suites exist. Full source/history audit and exact-head CI/device verification remain release gates.
- Permission hardening rejects malformed action fields, non-boolean approval/policy flags and unsupported fields before authorization. Regression tests were added but have not been executed in this session.
## Live Vision preview overlays — 2026-12-31
- Added bounded local detection overlays to the camera preview: boxes are clamped to image bounds and labeled with object class, track ID and confidence. Malformed detections are skipped; rendering is limited to 100 detections and does not mutate the original PIL frame.
- Local overlay tests cover rendering, source-frame immutability, coordinate clamping, malformed detection handling and invalid image input. Tests have not been executed in this session.
## Project scope update — 2026-12-31
- User has explicitly excluded Uniware and GeM integrations from MANISHA's future scope. Do not build or prioritize those integrations. Continue with Vision AI, Advanced Excel, general-purpose automation, reliability and security.
## Local live-camera OCR — 2026-12-31
- Added an explicit user-triggered OCR action for the latest in-memory camera frame. OCR runs locally with Tesseract/pytesseract; it does not send the frame or recognized text to a cloud provider.
- Supports English, Hindi or combined language packs when installed. Input is restricted to PNG/JPEG, 2 MB and 16 megapixels; returned text is capped at 4,000 characters. OCR output is labeled as untrusted visible content and is never executed as instructions.
- OCR work runs off the UI thread and stale results are discarded when the camera session stops. Tests cover image validation, payload/pixel/text limits, language validation and unavailable OCR engines; they have not been executed in this session.

## Advanced Excel range-limit hardening — 2026-12-31
- The multi-workbook range reader now validates its per-workbook cell budget as a strict integer from 1 to 500. Booleans, strings, floats, null, zero, negative and oversized values fail closed before workbook iteration.
- Added regression cases for invalid limits and the exact 500-cell boundary. Tests have been added but have not been executed; exact-head CI remains deferred until the planned allowance reset and approval.


## Vision session timeout validation — 2026-12-31
- Hardened the camera-session Stop timeout contract: values must be finite, non-negative numbers. NaN, infinities, booleans and non-numeric values are rejected before thread-join behavior can become ambiguous.
- Added regression tests for NaN, boolean, string and null timeout inputs. Tests are committed but have not been executed in this session.
- Updated the README to describe the implemented local YOLOv8 ONNX detection/tracking, preview overlays and local OCR accurately; clarified that Uniware and GeM are outside the current project scope.
