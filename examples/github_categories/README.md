# Ten repository category example

This archived export contains 4810 public issues created from May 1 through
October 31, 2026. Ten repositories and four explicit categories produce 40
series and 7360 daily rows. Thirty seven series contain at least one event.
The remaining complete empty series are retained as zeros.

Categories at extraction contain 2129 bug events, 665 enhancement events,
392 documentation events and 1624 other events. The policy applies case
insensitive exact label aliases in bug, enhancement, docs order. Other is the
fallback. Each issue belongs to exactly one category. `labels.csv` preserves
the observed label names. The manifest contains the mapping and input hashes.

Labels are the current state at extraction, not historical triage snapshots.
The example tests preparation and retrospective modeling of a two dimensional
panel. It does not establish causal availability of those labels for historical
forecasts. The label mapping and fixed model configuration were declared before
this export. The study itself followed review of the original two repository
holdout, including the suggestion to add a rolling mean baseline.

```text
python main.py example --events examples/github_categories/events.csv --coverage examples/github_categories/coverage.json --output ../github-category-results
```

Use the archived files to reproduce the experiment. A new API query can return
different counts and labels. Read the [comparison guide](../../docs/REVIEW_COMPARISONS.md)
for the candidate change, uncertainty procedure and reproduction commands.
