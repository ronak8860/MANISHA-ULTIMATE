# Safe Desktop Application Launch

## Supported explicit chat commands
MANISHA recognizes only direct commands of the form `open Excel`, `start Notepad`, or `launch Chrome`.

Allowlisted applications:
- Microsoft Excel, Word and PowerPoint
- Notepad and Calculator
- File Explorer
- Google Chrome and Microsoft Edge

## Safety boundaries
- The application name must match the built-in allowlist.
- MANISHA resolves a known executable and starts it as a direct process argument.
- No command shell, user-supplied command line, script, or arbitrary executable is run.
- The operation is checked against the autonomy policy. Level 0 blocks it; Level 1 permits this narrow local action.
- An application must already be installed. Missing applications return a clear error.
- This feature opens applications only; it does not yet control their windows, type into them, or automate workflows.

## Verification
Unit tests cover allowlist enforcement, unknown applications, missing applications, aliases, and explicit command parsing. The Windows CI job is the packaging and regression gate; the feature is not considered fully verified until that run passes.
