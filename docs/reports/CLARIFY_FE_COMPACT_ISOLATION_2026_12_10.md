# Clarify File Searcher Compact Isolation - 2026-12-10

## Scope

`FE-COMPACT-ISOLATION-01` prevents hidden Advanced controls from changing a
Compact operation while preserving those values for a later return to Advanced.
The work is limited to `FileExplorerDock` operation snapshots, cache identity,
result synchronization and focused regressions.

## Reproduction

Four new offscreen regressions failed before the fix:

- changing hidden conditions changed the Compact target signature;
- an Advanced extension filter removed `.md` results in Compact Tree view;
- the same filter removed `.md` results in Compact Table view;
- Tree-to-Table synchronization reapplied the hidden extension filter.

The guarded baseline completed with four expected failures and 212.0 MiB peak
tree RSS. No native crash or guard abort occurred.

## Implementation

- A single mode-specific settings snapshot now supplies filters, conditions,
  condition logic, file type and presentation defaults to each operation.
- Compact uses `Any`, no user Advanced conditions or filters, long/human display
  defaults and the three existing default directory exclusions:
  `node_modules`, `.git` and `__pycache__`.
- Advanced continues to use the current widgets. Hidden values remain available
  to presets and are restored unchanged when Advanced is selected again.
- Cache identity includes the workspace mode and only effective values. Mode
  changes invalidate the previous universe; hidden Advanced changes do not
  invalidate a Compact universe.
- Table synchronization observes the same effective state and cannot reapply a
  hidden Advanced filter after a Compact search.
- Switching modes during a paused operation does not mutate its worker or plan;
  any completed universe whose original signature no longer matches is rejected.

## Validation

All Qt modules ran offscreen and serially with a temporary `HOME`, pytest timeout
20 seconds, wall limit 180 seconds, system RAM limit 85 percent and process-tree
RSS limit 600 MiB. Each GUI module ran in a separate Python process.

| Module | Passed |
| --- | ---: |
| `test_shared_file_workspace.py` | 35 |
| `test_file_explorer_presentation.py` | 43 |
| `test_file_explorer_target_scope.py` | 69 |
| `test_file_explorer_enriched_conditions.py` | 67 |
| `test_file_explorer_incremental_search.py` | 8 |
| `test_file_explorer_multi_query.py` | 70 |
| `test_file_explorer_cross_line.py` | 48 |
| `test_file_explorer_lifecycle.py` | 36 |
| `test_file_explorer_advanced_size_filters.py` | 7 |
| `test_file_explorer_top_options_and_globs.py` | 4 |
| **Total** | **387** |

The highest passing peak tree RSS was 217.2 MiB. `git diff --check`, two AST
parses and Pylint E/F passed. The test Pylint run disables only PySide/shiboken
dynamic-member diagnostics already inherent to those bindings.

## Preserved Boundaries

- No provider, browser, network listener or user document was used.
- No worker termination or lifecycle shortcut was introduced.
- The separate 10/12 requirements intake and the untracked `example.py`,
  `docs/short-description.txt` and `audit-gitleaks.json` were preserved.
