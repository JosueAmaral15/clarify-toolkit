# Clarify Active Tool Tab Close - 2026-12-10

## Scope

`APP-TOOL-TAB-CLOSE-01` gives the main workspace one configurable `Ctrl+W`
route. It closes the active tool through its existing lifecycle, while focus
inside a Clarify Editor document closes only the active file tab.

## Reproduction

The retained baseline produced six expected product failures and one passing
isolation case:

- no MainWindow-owned `close_tab` action existed;
- `Ctrl+W` did not close an ordinary active tool;
- a tool refusing closure was never consulted;
- Editor document focus did not reach the file-close contract;
- Editor tool-tab-bar focus did not close the Editor tool;
- shortcut customization had no live workspace action;
- a field/dialog did not close the tool, which already matched the requirement.

This baseline completed under the guard with 198.3 MiB peak tree RSS. An earlier
test-harness attempt reached the 180-second wall guard at 196.5 MiB because its
fixture invoked the full MainWindow shutdown path during teardown. The harness
was corrected to use deferred Qt deletion before the product implementation was
edited. No native crash or memory guard occurred.

## Implementation

- `MainWindow` owns the only physical `close_tab` shortcut and registers it in
  the effective `ShortcutManager` registry used by customization and F1.
- A normal tool closes through `MainWindow._close_tab()`, preserving
  `request_tab_close`, cancellation, recovery, worker cleanup and tab-state
  persistence.
- Editor document focus delegates to `EditorDock._close_current_tab()`; focus on
  the main tool tab bar closes the Editor tool instead.
- Text fields, text editors outside the Clarify Editor document, spin boxes,
  combo boxes and child dialogs do not close a tool accidentally.
- When hosted by MainWindow, the Editor File menu action remains clickable but
  delegates the physical shortcut to the central owner. A standalone Editor
  retains its scoped `Ctrl+W` action.
- `_close_tab()` now reports explicit boolean settlement for success, refusal,
  cancellation and invalid indices.

## Validation

Every GUI module ran in a separate offscreen Python process with a temporary
`HOME`, pytest timeout 20 seconds, wall limit 180 seconds, system RAM limit 85
percent and process-tree RSS limit 600 MiB.

| Module | Passed | Skipped |
| --- | ---: | ---: |
| `test_tool_tab_close_shortcut.py` | 7 | 0 |
| `test_shortcut_reference.py` | 10 | 0 |
| `test_editor_menu_shortcuts.py` | 8 | 0 |
| `test_tool_tab_chrome.py` | 4 | 0 |
| `test_tool_dock_toggle.py` | 10 | 0 |
| `test_keyboard_shortcuts.py` | 26 | 0 |
| `test_keyboard_shortcut_aliases.py` | 3 | 0 |
| `test_shortcuts_dialog.py` | 0 | 22 |
| `test_editor_recovery_lifecycle.py` | 53 | 0 |
| **Total** | **121** | **22** |

The highest passing peak tree RSS was 219.6 MiB. `git diff --check`, five AST
parses and Pylint E/F passed.

## Boundaries And Rollback

- No provider, browser, network listener or user document was used.
- No worker, recovery store or tool-specific close implementation was replaced.
- Detached tools are outside this main-workspace shortcut contract.
- Rollback is one revert of the feature commit; the prior close buttons and
  tool-specific lifecycle remain intact.
- `example.py`, `docs/short-description.txt` and `audit-gitleaks.json` remain
  untracked and byte-identical.
