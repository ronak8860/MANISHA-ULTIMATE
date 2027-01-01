# Emergency-stop input cleanup

MANISHA task sessions support one-shot stop callbacks. A stop closes the
authorization scope before invoking cleanup, so later desktop actions fail
closed even if a cleanup callback raises.

The Windows desktop backend best-effort releases common keyboard modifiers,
navigation keys, and mouse buttons when its task session stops. This covers
normal task completion, explicit task closure, and the application's Emergency
Stop because all three close the same task session.

Cleanup is deliberately best-effort: Windows, UI Automation, or a device driver
may reject an individual release request. The task remains stopped regardless.
This is not a system-wide keyboard hook and cannot guarantee interruption of an
already-running third-party application call. The existing Emergency Stop
button and task authorization checks remain authoritative.

Tests cover one-shot callbacks, late callback registration, cleanup failure
isolation, input release, and denial of desktop actions after stop.
