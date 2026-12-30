# MANISHA feature status

This is an evidence-based snapshot of the current source tree. A source implementation is not the same as a verified Windows runtime feature; CI results and real-device checks are called out separately.

| Area | Status | Notes |
|---|---|---|
| Windows desktop GUI | IMPLEMENTED | Tkinter control center; Windows runtime smoke test still required. |
| Local task store and Mission Control | PARTIALLY IMPLEMENTED | SQLite mission state, validated transitions, persisted progress, append-only activity events, legacy DB migration, manual UI controls, and a tested sequential mission runner; Mission Tracker now displays persisted step attempts/results alongside activity history. |
| AI chat and provider routing | NEEDS CONFIGURATION | OpenAI-compatible provider support; user must configure a provider and key locally. Free-tier availability is provider-dependent. |
| Tool calling | IMPLEMENTED | Typed tool registry, bounded tool rounds and policy-gated execution. |
| Full Control Mode | PARTIALLY IMPLEMENTED | Task-scoped autonomy for ordinary local and external actions without repeat approval; payment and credential tasks remain blocked, as do arbitrary code execution and disabling security controls. Emergency Stop remains active. |
| Desktop UI Automation | IMPLEMENTED / WINDOWS TEST PENDING | Active-window inspection and unique visible action-control targeting; safe keys/scrolling can be chosen within a user-authorized task, payment/credential tasks remain blocked, and password fields are protected. |
| Browser interaction | PARTIALLY IMPLEMENTED | Accessible page inspection, unique visible-link opening, exact-user-text field fill and visible user-requested form/message actions; no DOM scripting, CAPTCHA or authentication bypass. Payment and credential tasks remain blocked. |
| Browser dropdown, checkbox and radio controls | IMPLEMENTED / CI PENDING | UIA control-pattern operations discover unique visible controls, require the user's requested option/state, and verify the resulting state. |
| Local file operations | PARTIALLY IMPLEMENTED | One-level directory listing, bounded UTF-8 text reads, non-overwriting copy, recoverable single-file quarantine, recovery listing and restore; directory deletion and recursive traversal remain unsupported. |
| Screen understanding | PARTIALLY IMPLEMENTED | User consent, screenshot preview and explicit send to configured vision provider; no continuous screen streaming. |
| Wake word and offline speech | PARTIALLY IMPLEMENTED | Optional local Vosk wake listener and Windows speech output; language model and microphone setup required. |
| Memory | PARTIALLY IMPLEMENTED | Local SQLite categories, provenance, expiry, search, edit, delete and JSON export; relevant-context retrieval searches matching records across the full global/MANISHA scope, includes provenance, and remains opt-in. |
| Documents | PARTIALLY IMPLEMENTED | Bounded PDF/DOCX extraction and PDF/DOCX creation; symlink paths are rejected and DOCX ZIP entry count, expanded size, encryption and traversal paths are checked. OCR still requires a separately installed Tesseract engine and language data; full Word formatting fidelity is not implemented. 
| Excel | PARTIALLY IMPLEMENTED | Workbook inspection/read tools plus exact-cell formulas, exact-range fill and charts saved to a new copy; native Excel PivotTables now have a Windows COM adapter that requires desktop Excel; mocked tests cover orchestration, but a real Excel installation smoke test and formula calculation verification remain pending. |
| Multi-agent specialist orchestration | PARTIALLY IMPLEMENTED | Trusted-code specialist registry with capability allowlists, bounded JSON step inputs, credential-redacted outputs and sequential mission dispatch; no autonomous LLM delegation or built-in provider-backed agents yet. |
| Skill Factory and Digital Twin | PARTIALLY IMPLEMENTED | Persistent metadata-only skill proposal/review queue; no code execution or installation. Read-only digital-twin calculators now cover inventory replenishment, workload capacity, delivery-delay projection and process-time improvement. Real OS-isolated skill sandbox, broader calibrated operational model and live-system connectors remain unimplemented. |
| Uniware, GeM, email and calendar integrations | NEEDS CONFIGURATION / NOT IMPLEMENTED | No verified production connector or credentials; do not assume these workflows can mutate external systems. |
| Windows installer | IMPLEMENTED / CI VERIFIED | Windows Actions build and installer artifact succeeded for the last verified commit; every new release commit must pass again. |
| Complete 60-skill product | NOT COMPLETE | The skill matrix is a roadmap/status inventory, not evidence that all skills exist. |

## Release verification

- CI tests must pass on the exact proposed commit.
- Windows installer build must succeed on the same commit.
- A clean Windows 11 install and real-device smoke test are still required before calling the release fully verified.
- Do not mark a feature TESTED solely because a UI entry, tool schema, mock or documentation page exists.
