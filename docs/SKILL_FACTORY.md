# Skill Factory Proposal Workflow

Skill Factory currently manages declarative proposals only. It is not a code generator, package installer, plugin loader or sandbox.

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

Review is explicit and terminal. Payment and credential scopes are not available. No sandbox is claimed to exist yet; the real OS-isolated execution environment, security scanning, dependency pinning, test execution and rollback must be implemented and verified before any future installation feature is enabled.
