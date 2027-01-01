# MANISHA Skill Status Matrix

This matrix records honest baseline status. It is not a promise that a listed skill already works.

| # | Department | Baseline status | Initial target |
|---:|---|---|---|
| 1 | Emotional Intelligence | PARTIALLY IMPLEMENTED | Cautious text-tone adaptation; configurable |
| 2 | Human Psychology | NEEDS CONFIGURATION | Educational explanations; no diagnosis |
| 3 | Personality | PARTIALLY IMPLEMENTED | Configurable response modes |
| 4 | Natural Conversation | PARTIALLY IMPLEMENTED | Context-aware provider chat |
| 5 | Logical Intelligence | PARTIALLY IMPLEMENTED | Deterministic checks and structured outputs |
| 6 | Critical Thinking | NEEDS CONFIGURATION | Evidence and alternatives workflow |
| 7 | Advanced Reasoning | NEEDS CONFIGURATION | Planner with bounded steps |
| 8 | Decision Support | NEEDS CONFIGURATION | Trade-off and risk analysis |
| 9 | Strategic Planning | NEEDS CONFIGURATION | Goal and milestone planner |
| 10 | Short-Term Memory | PARTIALLY IMPLEMENTED | Session context and task state |
| 11 | Long-Term Memory | PARTIALLY IMPLEMENTED | Local SQLite memory with bounded, scope-aware relevant-context retrieval |
| 12 | Episodic Memory | PARTIALLY IMPLEMENTED | Categorized local records with provenance and expiry; automatic task summarization remains unimplemented |
| 13 | Semantic Memory | PARTIALLY IMPLEMENTED | User-entered facts with source/confidence and bounded retrieval |
| 14 | Knowledge Learning | NEEDS CONFIGURATION | Approved document ingestion |
| 15 | Feedback Learning | NEEDS CONFIGURATION | Feedback-to-proposal workflow |
| 16 | Voice Recognition | NEEDS CONFIGURATION | STT adapter |
| 17 | Speech Generation | PARTIALLY IMPLEMENTED | Local Windows TTS worker with voice selection, stop and interruption; installed voices required |
| 18 | Multilingual Communication | PARTIALLY IMPLEMENTED | Hindi/English/Hinglish validation |
| 19 | Speech-to-Text | PARTIALLY IMPLEMENTED | Offline Vosk wake-word and follow-up command transcription; language model and microphone setup required |
| 20 | Text-to-Speech | PARTIALLY IMPLEMENTED | Offline Windows speech output with text fallback; installed voices required |
| 21 | Internet Search | NEEDS CONFIGURATION | Search adapter |
| 22 | Web Research | NEEDS CONFIGURATION | Browser/research adapter with citations |
| 23 | Real-Time Information | NEEDS CONFIGURATION | Fresh-source connectors |
| 24 | General Knowledge | PARTIALLY IMPLEMENTED | Configured LLM provider |
| 25 | Mathematics | PARTIALLY IMPLEMENTED | Deterministic Decimal calculator with bounded AST parsing and no code execution |
| 26 | Science and Technology | NEEDS CONFIGURATION | Research-backed answers |
| 27 | Education | NEEDS CONFIGURATION | Tutor/quiz workflows |
| 28 | Python Programming | NEEDS CONFIGURATION | Sandboxed coding and tests |
| 29 | Multi-Language Programming | NEEDS CONFIGURATION | Tool-backed language support |
| 30 | Software Engineering | NEEDS CONFIGURATION | Architecture/review workflows |
| 31 | Debugging and Testing | PARTIALLY IMPLEMENTED | Pytest baseline; expand test automation |
| 32 | AI and Machine Learning | NEEDS CONFIGURATION | Model/provider adapters |
| 33 | Deep Learning | NEEDS CONFIGURATION | Optional model integrations |
| 34 | Data Science | NEEDS CONFIGURATION | pandas/visualization workflows |
| 35 | Computer Vision | NEEDS CONFIGURATION | Optional vision adapter |
| 36 | OCR and Document Recognition | PARTIALLY IMPLEMENTED | Packaged Windows Tesseract engine with English and Hindi data; real-device accuracy smoke test pending |
| 37 | Image Understanding | PARTIALLY IMPLEMENTED | One-shot user-approved PNG vision adapter; no continuous stream or autonomous actions |
| 38 | Video Understanding | NEEDS CONFIGURATION | Supported video analysis adapter |
| 39 | Audio Understanding | NEEDS CONFIGURATION | Audio transcription/analysis adapter |
| 40 | Desktop Automation | PARTIALLY IMPLEMENTED | Screen-bounded pointer movement/click/double-click/drag, visible-window listing/activation, expanded common Windows/browser shortcuts, UI Automation and scoped permissioned control; real Windows smoke test pending |
| 41 | Browser Automation | PARTIALLY IMPLEMENTED | Accessible active-browser page and controls; no Playwright adapter, authentication or CAPTCHA bypass |
| 42 | File Management | PARTIALLY IMPLEMENTED | Bounded directory listing and UTF-8 reads, safe non-overwriting copies, directory creation, plus reversible quarantine/recovery listing/restore; broad move/rename and multi-level file workflows remain limited |
| 43 | PDF and Documents | NEEDS CONFIGURATION | PDF/Word processing |
| 44 | Excel Automation | PARTIALLY IMPLEMENTED | Read ranges, exact-cell formulas, exact-range fill, charts, native PivotTable adapter, and read-only inspection/range reading/reconciliation across up to six selected workbooks; Excel desktop smoke test, formula recalculation and advanced workbook fidelity remain pending |
| 45 | Database Management | PARTIALLY IMPLEMENTED | SQLite; migrations/backup controls |
| 46 | Business Intelligence | PARTIALLY IMPLEMENTED | Read-only process-time and workload scenario calculations; live KPI connectors and report automation remain unimplemented |
| 47 | Inventory Management | PARTIALLY IMPLEMENTED | Read-only reorder-point and target-stock scenario calculator; no production stock writes or live connector |
| 48 | Warehouse Management | PARTIALLY IMPLEMENTED | Read-only staffing/capacity and process-time simulations; no shelf/bin/batch live workflow |
| 49 | Barcode and QR | NEEDS CONFIGURATION | Generate/scan adapters |
| 50 | Logistics | PARTIALLY IMPLEMENTED | Read-only delivery-delay date projection; no AWB/courier/tracking connector |
| 51 | E-commerce | NEEDS CONFIGURATION | Order/product workflows |
| 52 | Finance Assistance | NEEDS CONFIGURATION | Read/analysis only by default |
| 53 | Email Management | NEEDS CONFIGURATION | Provider connector and send approval |
| 54 | Calendar and Reminders | NEEDS CONFIGURATION | Calendar/reminder adapter |
| 55 | Smart Home and IoT | DISABLED | Only supported devices with explicit setup |
| 56 | Multi-Agent Collaboration | PARTIALLY IMPLEMENTED | Eight independent advisory LLM roles, bounded 1–3 role parallel team with separate QA review, secret redaction and mission dispatch through the shared permission gate; no cross-agent debate |
| 57 | Autonomous Workflows | PARTIALLY IMPLEMENTED | Persistent mission plans, bounded sequential dispatch, pause/retry and progress; broader autonomous planning remains limited |
| 58 | API and MCP Integrations | NEEDS CONFIGURATION | Approved connector registry |
| 59 | Cybersecurity and Privacy | PARTIALLY IMPLEMENTED | Expand threat model and security tests |
| 60 | Monitoring and Self-Improvement | PARTIALLY IMPLEMENTED | Structured telemetry and controlled proposals; Skill Factory supports declarative proposals, bounded static review and optional Windows Sandbox staging; skill execution/installation remain disabled |

## Status definitions
- IMPLEMENTED: code exists, but may not yet be verified in the target environment.
- TESTED: relevant tests passed; state the test environment and whether mocked or real.
- NEEDS CONFIGURATION: adapter or setup depends on credentials, provider, account or hardware.
- MOCKED ONLY: only a mock/test double has been exercised.
- PARTIALLY IMPLEMENTED: some real functionality exists, important requirements remain.
- BLOCKED: cannot proceed until a named dependency or decision is available.
- DISABLED: intentionally unavailable by default for safety or hardware reasons.

Update this matrix only when code and test evidence support a status change.
