# Skill Factory Proposal Workflow

Skill Factory manages declarative proposals and can stage a bounded skill archive for static review inside Windows Sandbox. It is not a code generator, package installer, plugin loader or skill execution environment.

## Proposal requirements
- A display name and concise purpose.
- Explicit capability identifiers from the existing tool ecosystem.
- Plain package dependency names (no URLs or filesystem paths).
- A least-privilege permission list from the supported scope allowlist.
- A bounded test plan and rollback plan.
- Executable source, shell commands, arbitrary module paths and install instructions are not accepted as proposal fields.

## Review states
- `PROPOSED`: saved locally and awaiting review.
- `APPROVED_FOR_SANDBOX`: user explicitly approved the proposal for a future isolated sandbox review. This does not install, import or execute anything.
- `REJECTED`: user rejected the proposal.

Review is explicit and terminal. Payment and credential scopes are not available. The optional Windows Sandbox review flow performs bounded archive staging and static Python AST scanning, then can open a no-network sandbox with read-only source and a separate writable output folder after explicit confirmation. It does not execute or install skill code. A separately trusted, signed runner, dependency pinning, controlled test execution and verified rollback are still required before installation or execution can be enabled.
