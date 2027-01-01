# MANISHA ULTIMATE — Initial Build Manifest

## Goal
Deliver one coordinated Windows desktop release for Windows 11 on 8 GB RAM / Intel integrated graphics. Cloud-first and modular; local models are optional and must be benchmarked before download. This manifest is a build contract, not a claim that features already work.

## Release principles
- Keep the existing Python desktop app as the entry point unless the audit proves a safe reason to change it.
- Modular monolith first; typed interfaces for providers, tools, skills and agents.
- No secrets in source, logs, settings JSON or test fixtures. Use Windows Credential Manager/keyring.
- Default autonomy Level 1 (read-only); explicit approval for writes and external actions.
- Never run generated/downloaded code in the main process. Skill Factory requires real isolation.
- All capability statuses must be evidence-based: IMPLEMENTED, TESTED, NEEDS CONFIGURATION, MOCKED ONLY, PARTIALLY IMPLEMENTED, BLOCKED, DISABLED.
- The final installer is produced only after CI tests and Windows packaging succeed.

## Target architecture
1. Desktop shell and Control Center: dashboard, chat, voice controls, Mission Control, agent activity, skill registry/approvals, memory controls, provider/model settings, permissions, budgets, diagnostics, backups, emergency stop.
2. AI core: provider adapters, model router, context assembly, intent classification, planner, tool registry, structured outputs, retry/backoff, usage/cost accounting.
3. Mission Control: queued/planned/awaiting approval/running/blocked/failed/completed/cancelled; pause/resume/cancel/retry; time, step and budget limits; output verification.
4. Memory: working, episodic, semantic, procedural, project and preference stores; provenance, confidence, timestamps, expiry, search, export, correction and deletion; SQLite migrations/backups.
5. Skills and agents: typed schemas, narrow scopes, bounded handoffs, specialist catalog, registry lifecycle, approval gates and audit events.
6. Tool adapters: Windows applications/files, browser, Excel/Office/PDF, OCR/vision, voice, research, business operations, email/calendar, APIs/MCP.
7. Security: least privilege, allowlists, prompt-injection boundaries, secret redaction, approval checks, isolated skill build/test, dependency/license checks, audit, backup/restore and rollback.
8. Offline mode: local document search and optional compatible STT/TTS/LLM; no silent cloud upload; disclose resource needs and degraded capability.

## Coordinated implementation batches
- B0 Audit and contracts: inspect all source, CI, installer, dependencies; baseline tests; preserve current functionality; write architecture, threat model, file manifest and acceptance matrix.
- B1 Core foundation: settings/schema migrations, provider interface/router, task state machine, typed tool/skill registry, structured audit log, permissions/approval service.
- B2 Control Center: upgrade UI to show plans, progress, approvals, agent events, skill lifecycle, memory, diagnostics, budgets and emergency stop.
- B3 Desktop and files: safe application launch, file operations with preview/undo, screen/OCR adapter, browser adapter with domain allowlists and confirmation gates.
- B4 Office: explicit workbook/sheet/cell/range targeting, formula translation, formatting, charts, CSV, PDF/Word/PowerPoint; native PivotTables only where a supported engine can create and verify them.
- B5 Voice and multimodal: provider adapters for STT/TTS/streaming voice; visible mic state, mute, interrupt, language selection, text fallback, recording/retention controls.
- B6 Research and knowledge: search provider adapters, date/source metadata, citations, approved-document ingestion and retrieval.
- B7 Specialist agents and operations: planner, researcher, coding/QA, documents/Excel, warehouse/inventory/logistics/business/security/memory agents; Uniware/GeM remain NEEDS CONFIGURATION until credentials and supported APIs are supplied.
- B8 Skill Factory and Digital Twin: gap detection, proposal, code generation, real isolated sandbox, scans/tests, human approval, install/disable/rollback; simulation on copied/sample data only.
- B9 Release hardening: unit/integration/E2E/security/regression tests, Hindi/English/Hinglish cases, backup/restore, Windows installer, clean-machine smoke test, docs and release checklist.

## Acceptance gates
- No UI-only placeholder may be called a working skill.
- Each tool declares input/output schema, permission scope, timeout, side-effect class and test.
- Consequential actions require confirmation immediately before execution.
- Prompt-injected page/document/tool output cannot override system policy.
- Excel operations must prove the requested target cell/range was modified and unrelated cells were preserved.
- All tests report whether they are mocked or real-provider.
- Installer artifact must be generated from the tested commit and its checksum recorded.
- A feature is TESTED only after the relevant test passes in the supported environment.

## Current verified baseline (2026-12-29)
- Existing project: Python 3.10+, Tkinter UI, SQLite task store, OpenAI-compatible chat, keyring settings, basic openpyxl formula/fill/chart utility.
- Existing UI sections: Dashboard, AI Chat, Mission Control, Skills, Settings, Diagnostics.
- Not present in the baseline: full voice suite, live screen/desktop control, broad browser automation, complete advanced Excel/PivotTables, 60 implemented skills, independent LLM multi-agent orchestration, executable Skill Factory, broad Digital Twin, Uniware/GeM adapters, and offline LLM. Optional scanned-PDF OCR uses a separately installed Tesseract engine.
- The current installer is a foundation build, not the complete target product.

## Hardware and cost constraints
- Target 8 GB RAM and Intel integrated graphics: avoid bundling a large local LLM; cloud providers are configurable and may impose free-tier limits or change availability.
- No paid service is assumed. Any paid API, account, hardware or subscription dependency must be optional, disclosed and marked NEEDS CONFIGURATION.
