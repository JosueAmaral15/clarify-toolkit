# APP-JOB-CENTER-01 Evidence Report

Date: 2026-12-11

Branch: `COM-e1a12aab-af42-4f3b-89e4-fd3fca9f081b`

Base checkpoint: `39dc74d39f903bd6d25b9a03c63f671422bad625`

## Scope

This stage upgraded the existing bottom `ProgressManager`; it did not create a
second worker registry or change native-thread ownership. Search/Replace and
Insert remain the compatible initial consumers. File Searcher, Google Translate
and extraction retain their existing lifecycle while application shutdown now
marks registered jobs as cooperatively cancelling before `ThreadManager` waits.

## Delivered Contract

- One owner-aware job center with state, bounded progress, local start time,
  active duration and an ETA only after three increasing samples.
- Weak owner references and a return-to-owner control that selects the owning
  tool tab without retaining a closed tool.
- Cooperative pause and cancel signals; active jobs cannot be removed as if
  settled, and shutdown requests cancellation without terminating workers.
- `Run in Background` for compatible Search/Replace processing windows and the
  job row. Closing details no longer cancels work.
- At most ten terminal rows and 200 log entries per row; terminal rows release
  operation callbacks. Task labels are HTML-escaped.
- Runtime English/Portuguese labels, accessible names and palette-owned colors.

## Reproduction

Before production edits, `tests/gui/test_job_center.py` failed all five initial
contracts because `ProgressManager` had no owner, callback, clock, retention or
background-window API. The old close control also removed active progress rows,
and ETA was derived from the first sample.

## Validation

All GUI modules ran serially with temporary `HOME`, `QT_QPA_PLATFORM=offscreen`,
pytest timeout 20 seconds, system RAM limit 85%, process-tree RSS limit 600 MiB
and wall limit 180 seconds.

| Validation | Result | Peak tree RSS |
| --- | ---: | ---: |
| `tests/gui/test_job_center.py` | 6 passed | 195.9 MiB |
| Search/Replace lifecycle, panel and replace lifecycle | 42 passed | 234.2 MiB |
| Insert lifecycle and panel | 35 passed | 242.3 MiB |
| File Searcher lifecycle | 36 passed | 213.5 MiB |
| Google Translate lifecycle | 6 passed | 206.4 MiB |
| Unified extraction lifecycle | 8 passed | 204.1 MiB |

Total distinct focused tests: **133 passed**. No native crash, late-callback
failure, timeout or RSS guard abort occurred in the successful runs. Two earlier
attempts were stopped before test collection by the system-RAM guard at 85.7%
and 85.1%; neither was retried in those sessions.

Python compilation, both modified JSON catalogs, `git diff --check`, and Pylint
E/F passed. A guarded 760x360 offscreen render at
`/tmp/clarify-job-center.png` contained running, paused and completed jobs with
no clipping or overlap; peak tree RSS was 179.9 MiB.

## Limits And Rollback

- This stage does not migrate every historical worker to the center. New
  consumers should reuse `add_task` and preserve their existing settlement.
- ETA is intentionally absent for indeterminate jobs or fewer than three
  increasing samples.
- Rollback is the single feature commit on this branch; no settings or user
  documents are migrated.
