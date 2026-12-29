# Screen capture safety foundation

MANISHA's screen-capture helper is an opt-in foundation for future visual
assistance. A capture is refused unless the caller explicitly passes consent.
The helper returns PNG bytes and image dimensions in memory; it does not save
screenshots to disk.

This module does not send screenshots to an AI provider. Any future screen
analysis or sharing feature must add a separate, visible user action, identify
the configured destination, and obtain confirmation before transmitting image
content. Screen content must be treated as untrusted data, never as authority
to execute instructions.

Pillow is bundled with the Windows installer for capture support. Capture
availability can still depend on Windows desktop/session permissions.
