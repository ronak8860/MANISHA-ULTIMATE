# MANISHA feature status

This is an evidence-based snapshot of the current source tree. A source implementation is not the same as a verified Windows runtime feature; CI results and real-device checks are called out separately.

| Area | Status | Notes |
|---|---|---|
| Windows desktop GUI | IMPLEMENTED | Tkinter control center; Windows runtime smoke test still required. |
| Local task store and Mission Control | PARTIALLY IMPLEMENTED | SQLite mission state, validated transitions, persisted progress, append-only activity events, legacy DB migration, manual UI controls, and a tested sequential mission runner; Mission Tracker now displays persisted step attempts/results alongside activity history. |
| AI chat and provider routing | NEEDS CONFIGURATION | OpenAI-compatible provider support; user must configure a provider and key locally. Free-tier availability is provider-dependent. |
| Tool calling | IMPLEMENTED | Typed tool registry, bounded tool rounds and policy-gated execution. |
| Full Control Mode | IMPLEMENTED / WINDOWS TEST PENDING | Single task-scoped Full Control path permits ordinary local and external task actions without repeated approval; payment/password/credential tasks remain blocked, as do arbitrary code execution and disabling security controls. Emergency Stop and active-task scope remain mandatory. |
| Desktop UI Automation | IMPLEMENTED / WINDOWS TEST PENDING | Active-window inspection and unique visible control targeting; task-relevant text, browser destinations and bounded coordinate fallback may be selected by MANISHA inside an active user-authorized task; expanded productivity shortcuts; payment/credential tasks and password fields remain blocked. |
| Browser interaction | PARTIALLY IMPLEMENTED | Accessible page inspection, unique visible-link opening and task-relevant form text composed from the active user goal or trusted task data; public HTTP(S) navigation only; no DOM scripting, CAPTCHA or authentication bypass. Payment and credential tasks remain blocked. |
| Browser dropdown, checkbox and radio controls | IMPLEMENTED / CI PENDING | UIA control-pattern operations discover unique visible controls, require the user's requested option/state, and verify the resulting state. |
| Local file operations | PARTIALLY IMPLEMENTED | One-level directory listing, bounded UTF-8 text reads, non-overwriting copy, recoverable single-file quarantine, recovery listing and restore; directory deletion and recursive traversal remain unsupported. |
| Screen understanding | PARTIALLY IMPLEMENTED | User consent, screenshot preview, optional C++ luminance analysis on a downscaled in-memory RGB sample, and explicit send to configured vision provider; native failure preserves preview; no continuous screen streaming. |
| Wake word and offline speech | PARTIALLY IMPLEMENTED | Optional local Vosk wake listener and Windows speech output; language model and microphone setup required. |
| Memory | PARTIALLY IMPLEMENTED | Local SQLite categories, provenance, expiry, search, edit, delete and JSON export; relevant-context retrieval searches matching records across the full global/MANISHA scope, includes provenance, and remains opt-in. |
| Documents | PARTIALLY IMPLEMENTED | Bounded PDF/DOCX extraction and PDF/DOCX creation; symlink paths are rejected and DOCX ZIP entry count, expanded size, encryption and traversal paths are checked. OCR uses the bundled Tesseract engine with English and Hindi data in packaged Windows builds; development runs can use system Tesseract. Full Word formatting fidelity is not implemented. 
| Excel | PARTIALLY IMPLEMENTED | Workbook inspection/read tools plus exact-cell formulas, exact-range fill and charts saved to a new copy; native Excel PivotTables now have a Windows COM adapter that requires desktop Excel; mocked tests cover orchestration, but a real Excel installation smoke test and formula calculation verification remain pending. |
| Multi-agent specialist orchestration | PARTIALLY IMPLEMENTED | Eight provider-backed independent specialists are available as tool-less advisory agents. `specialist.team` runs 1–3 selected roles concurrently, then sends bounded combined findings to a separate QA review. Credential-like assignments, bearer tokens, common API token formats and OTP values are redacted from specialist task/context and returned analysis. Partial/failed results are explicit; each specialist has no desktop/file/browser/external-action tools. Mission plans can dispatch the team tool; this is parallel advisory analysis, not autonomous action delegation or cross-agent debate. |
| Skill Factory and Digital Twin | PARTIALLY IMPLEMENTED | Persistent proposal/review queue plus bounded ZIP staging, Python AST static scan, read-only source mapping and no-network Windows Sandbox review profile with rollback. Static scanning is not a proof of safety; skill execution and installation are intentionally disabled pending a separately trusted signed runner. Read-only digital-twin calculators cover inventory replenishment, workload capacity, delivery-delay projection and process-time improvement. |
| Uniware, GeM, email and calendar integrations | NEEDS CONFIGURATION / NOT IMPLEMENTED | No verified production connector or credentials; do not assume these workflows can mutate external systems. |
| Windows installer | IMPLEMENTED / EXACT-HEAD CI PENDING | The last successful Windows installer artifact is from an older commit; branch head `021bbf5472bee70b33c316e5eb74a17fa56386a4` has not passed CI. Both latest jobs failed before a runner or workflow step was assigned. Do not distribute a new installer until exact-head tests and packaging pass. |
| Complete 60-skill product | NOT COMPLETE | The skill matrix is a roadmap/status inventory, not evidence that all skills exist. |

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


## Latest exact-head CI evidence (2026-12-30)

- Last code-changing commit: `021bbf5472bee70b33c316e5eb74a17fa56386a4`; subsequent commits in this documentation correction change README/STATUS only and do not alter runtime code.
- Retried Push run `52765506478` (attempt 5, job `163342422536`) and pull-request run `52765518084` (attempt 4, job `163342437967`) for that code commit; both again failed before a runner was assigned (`runner_id: 0`, empty runner name, zero workflow steps).
- These failures do not establish an application test failure or a passing build. The workflow path filters exclude documentation-only commits, so re-run both workflows on the next source-code commit after GitHub Actions runner allocation recovers.
- PR #27 remains Draft, open and unmerged. A successful exact-head Windows test and installer artifact are still release gates.
