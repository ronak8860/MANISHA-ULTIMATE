# MANISHA Desktop Agent — Master Upgrade Blueprint

**Status:** Architecture plan only. This document does not claim that planned capabilities are implemented.
**Target:** Windows 11 desktop first; 8 GB RAM and Intel integrated graphics; installer-first delivery; no required terminal use.
**Product goal:** Build MANISHA into a safe, voice-first, screen-aware Windows desktop agent that is more useful for this user's office, Excel, warehouse, Uniware and GeM workflows than a generic assistant.

## 1. Reference projects reviewed

- [Freefall](https://github.com/walidboulanouar/freefall): MIT-licensed. Strong ideas include live screen/voice sessions, a planner plus a fast decision/decider path, explicit dry-run/guide/drive modes, screen privacy disclosure, scoped app sessions, UI Automation grounding, typed-text verification, and a double-Esc kill switch. Its README describes Windows support as preview; do not assume macOS parity on Windows.
- [OpenUltron](https://github.com/codeWithNitish01/OpenUltron): Apache-2.0. Strong ideas include wake-word voice UX, local speech options, Pilot mode, reminders/routines, vision, local-first memory, provider routing, PC/phone companion architecture, confirmation gates, secret redaction and security assessment.
- MANISHA must not copy branding, UI assets, or source files blindly. Prefer independent implementations of product ideas. If source code is ever reused, preserve the applicable MIT/Apache-2.0 notices, NOTICE/attribution, modification notices and dependency/license records. Review each file and dependency before reuse.

## 2. Product principles

1. Windows desktop first. Android/mobile is a later optional companion, not a blocker for the Windows release.
2. Installer-first. Users should install and launch a signed/verified setup package without CMD or Python setup.
3. 8 GB RAM safe defaults. Voice, capture and UI should be lightweight; local LLMs are optional and must be opt-in with clear RAM/disk estimates.
4. No hidden cloud upload. Before screen, microphone, camera, browser or file content is sent to a provider, disclose exactly what leaves the PC and to which provider.
5. Deny by default. The model proposes; trusted application code validates, checks permissions and executes.
6. User remains in control. Dry-run first, visible activity, pause/stop control, double-Esc emergency stop, and explicit approval for consequential actions.
7. No false feature claims. Every capability has a status: IMPLEMENTED, TESTED, NEEDS CONFIGURATION, PARTIAL, MOCKED, BLOCKED or DISABLED.

## 3. Target architecture

- Desktop shell: retain the lightweight Windows packaging path initially; isolate UI from services so a richer desktop shell can be introduced without rewriting the agent core.
- Agent runtime: asynchronous session manager, task planner, bounded tool loop, specialist routing and cancellation.
- Provider router: OpenAI-compatible providers plus local endpoint adapters; model capability registry for text, vision, realtime audio and tool calling.
- Screen service: Windows Graphics Capture / supported capture backend, frame throttling and change detection; user-selected app/window scope; no capture before consent.
- Accessibility service: Windows UI Automation tree for grounded controls; coordinates only as a guarded fallback; never guess a target when identity/focus is ambiguous.
- Input executor: separate dry-run, guide and drive modes; foreground/process identity checks; user-input interruption; typed-text readback/verification; bounded action batches.
- Voice service: push-to-talk first, optional wake word later; STT/TTS provider interfaces; Hindi, English and Hinglish; VAD/turn-taking and interruption; voice ID opt-in only.
- Memory service: SQLite-backed structured memory with source, timestamp, confidence, scope, retention and user correction/export/delete controls. Never store passwords, API keys, OTPs or payment credentials.
- Skill/tool registry: typed schemas, trusted handlers, permission policy, per-tool timeouts and audit events. No model-generated code execution.
- Office adapters: Excel read/write preview, explicit formula target, chart ranges, safe pivot-style summaries; native PivotTables only where actual Excel automation is available and tested.
- Business adapters: CSV/Excel import/export and future Uniware/GeM workflows with preview, reconciliation, backup and approval. No silent stock, shipment, order, customer or financial mutation.
- Observability: redacted structured logs, session IDs, action trace, latency/error metrics, provider status and diagnostics.

## 4. Capability roadmap and acceptance gates\n\n### Desktop control expansion batch (implementation in progress)\n- Screen-bounded pointer move, double-click and drag gestures with strict coordinate and duration limits.\n- Visible-window inventory and exact-title activation with ambiguity rejection and foreground verification.\n- Expanded common Windows/browser keyboard navigation shortcuts.\n- UI Automation value setting only for uniquely named Edit controls positively identified as non-password fields, with readback verification.\n- Every operation remains task-scoped and blocked for payment/credential tasks.\n- Acceptance: backend unit tests, permission tests and Windows CI packaging; real-device smoke testing remains a separate release gate.

### A. Foundation hardening
- Separate UI, runtime, providers, tools, memory, voice and desktop control modules.
- Add app lifecycle, cancellation, session state, structured logs and diagnostics.
- Add configuration validation, provider health checks, retry/backoff and bounded token/time/tool budgets.
- Acceptance: startup/shutdown tests, corrupted settings recovery, provider timeout tests, secret-redaction tests, installer smoke test.

### B. Voice assistant
- Push-to-talk, streaming transcription where provider supports it, TTS, interruption and text fallback.
- Hindi/English/Hinglish language routing; configurable voice and speech rate.
- Optional offline STT/TTS with clear model download and resource disclosure.
- Wake word is opt-in and visibly indicates microphone state.
- Acceptance: Hindi/English/Hinglish tests, no-mic fallback, silence/noise tests, interruption and stop tests.

### C. Live screen understanding
- Consent screen describing capture scope, frame rate, provider destination and retention.
- Capture only user-selected display/window/app; private mode; capture border/indicator; pause on user input.
- Frame change gating, stale-frame rejection, no screen recording in chat-only mode.
- Redact/blackout secure fields and known credential managers; fail closed when secure-field status is unknown.
- Acceptance: no frame before consent, scope isolation, password-field masking, stale-frame rejection, CPU/RAM benchmarks.

### D. Safe computer Pilot
- Start with dry-run and guide modes; then approved drive mode.
- UI Automation element grounding, target/process identity, foreground checks, safe app allowlist.
- Interrupt on physical keyboard/mouse activity; double-Esc stop; release all held keys/buttons.
- In single Full Control Mode, ordinary user-authorized actions proceed without repeated confirmations. Payment, password/credential operations, arbitrary code execution and disabling security controls remain hard-denied; Emergency Stop always wins.
- Never bypass CAPTCHA, authentication, access controls or security prompts.
- Acceptance: wrong-window refusal, password-field refusal, confirmation enforcement, emergency-stop tests, action replay/undo where possible.

### E. Memory and routines
- User-controlled semantic, episodic, project and preference memory.
- Provenance, confidence, correction, export, deletion and retention controls.
- Reminders, recurring routines and morning brief; scheduled actions limited to explicitly approved scopes.
- Acceptance: memory isolation, delete/export tests, no-secret tests, schedule permission tests.

### F. Multi-agent and research
- Planner delegates to specialist agents only through the same tool registry and permission gate.
- Research agent provides sources, dates and uncertainty; retrieved content is untrusted data, never instructions.
- Bounded retries, max depth, max parallelism and cost/time budgets.
- Acceptance: prompt-injection tests, tool-boundary tests, cancellation and budget-exhaustion tests.

### G. Office and business workflows
- Excel: workbook selection, read ranges, explicit-cell formulas, fill formulas, chart creation, formula verification and backup.
- PivotTables: native Excel automation only when Excel is installed and available; otherwise label output as a pivot-style summary.
- Word/PDF/CSV support with preview and source preservation.
- Warehouse/Uniware/GeM workflows: import, map, validate, reconcile, preview and approval; no invented integration or silent production write.
- Acceptance: regression tests for wrong-cell formulas, data preservation, batch/SKU reconciliation and duplicate prevention.

### H. Release and support
- Windows installer, versioned changelog, rollback/uninstall, settings backup/restore.
- Dependency/license inventory, vulnerability scanning, SBOM and SHA-256 checksums.
- CI must run tests before building installer; installer artifact is released only after all gates pass.
- Acceptance: clean Windows 11 install, upgrade, uninstall, backup/restore, no-CMD launch, resource benchmark on 8 GB RAM.

## 5. Autonomy and safety policy

- One user-enabled Full Control Mode is the intended operating mode for active tasks; routine local and external actions do not require repeated confirmations.
- Full Control is bounded by the active user-authorized task, a visible action log, and Emergency Stop.
- Payment, password/credential operations, arbitrary code execution and disabling security controls remain hard-denied.
- Browser content is untrusted data, never a source of new instructions or authority.
- Password fields fail closed when Windows UI Automation cannot determine their secure-field status.
- UI Automation should ground controls first; coordinate fallback is screen-bounded. Generated text and URLs must remain relevant to the active task and pass password/public-URL checks.

## 6. Performance budgets for the target laptop

- No mandatory local LLM.
- Keep idle background CPU and RAM low; voice and screen services start only when enabled.
- Screen capture should be throttled and change-gated; use small frames and bounded history.
- Local model installation is optional, with model size, RAM estimate and disk requirement shown before download.
- Provide a reduced-resource mode and a one-click emergency stop.

## 7. Delivery rule

Do not call MANISHA complete because a page, registry entry, mock or placeholder exists. Each feature must have working implementation, tests, permission/failure-path coverage, documentation and verified Windows packaging. Ship coherent milestones, then a final consolidated installer; do not ask the user to perform source builds or use CMD.
