# Third-party code provenance

MANISHA reuses and adapts small, focused Windows desktop-control components
from these upstream projects. The complete upstream license texts and notices
are retained beside this file.

## FreeFall

- Repository: https://github.com/walidboulanouar/freefall
- Source revision inspected: `fa158a33c32015ba89e0bc81e23e38678ca09824`
- License: MIT (`third_party/freefall/LICENSE`)
- Adapted source:
  - `src/freefall/act/windows.py` → `manisha/core/freefall_windows.py`
  - `src/freefall/_win32.py` → `manisha/core/freefall_win32.py`
  - `src/freefall/act/interrupt_win.py` → `manisha/core/freefall_interrupt_win.py`
  - `src/freefall/act/events.py` event record and grapheme-cluster logic → `manisha/core/freefall_compat.py`
- MANISHA-specific additions: task-session adapter, cancellation checks, only-agent-held-input cleanup, manual-input takeover monitor, and integration with the existing Emergency Stop/task lifecycle.

## OpenUltron

- Repository: https://github.com/codeWithNitish01/OpenUltron
- Source revision inspected: `881ddba9c5fd29bb017a0e80c9a455c2aa47b849`
- License: Apache-2.0 (`third_party/openultron/LICENSE`)
- Upstream NOTICE retained at `third_party/openultron/NOTICE`.
- Adapted source:
  - `src/ultron/server/desktop_control.py` raw-view UI Automation snapshot, foreground-window focus, and visible-control ordering → `manisha/core/openultron_uia.py`
  - `src/ultron/server/pc_control.py` fixed app aliases and Start Menu shortcut discovery → `manisha/core/windows_apps.py`
- MANISHA-specific additions: bounded UIA records, fail-closed password metadata, task authorization, unique-window reuse, safe app-name validation, and no shell-command execution.

These modules are integrated with MANISHA's existing mission orchestration,
tool registry, permissions, desktop controller, and task-session safety. They
are not standalone copies of either upstream application.
