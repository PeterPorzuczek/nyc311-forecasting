# A real event dataset outside municipal services

This archive contains 3205 public GitHub issue creation events from python/cpython
and pandas-dev/pandas between 1 May and 31 October 2026. Pull requests are excluded.
Only event identity, creation time, repository and a constant issue category are
retained. It contains no issue text, usernames or comments.

The 184 UTC dates form 368 daily rows across two repository groups. US holiday
indicators are disabled. The target is the number of distinct public issues
created on each date, as visible in the search index when exported. This is a
retrospective export. Deleted or transferred issues and later indexing changes
can make a later export differ.

## Reproduce the archived experiment

Install the locked application environment. From the repository root:

```sh
python -m event_forecast example --events examples/github_issues_v1/events.csv --coverage examples/github_issues_v1/coverage.json --output ../github-results
```

The command does not need MongoDB, Jenkins, an API token or a network connection.
The output directory must be new. The report records input hashes and all fixed
parameters. The experiment uses two 14 day validation folds followed by a 14 day
holdout. Target days use observations through target minus three days. This is a
chosen availability scenario, not a measured GitHub publication delay. CatBoost
uses MAE with a seasonal offset, 100 trees, depth 4 and one CPU thread. These
settings were fixed before this comparison. There was no parameter search.

| Candidate | Validation MAE | Holdout MAE | Holdout WAPE |
| --- | ---: | ---: | ---: |
| Last matching weekday | 6.1964 | 7.7857 | 66.06% |
| Mean of four matching weekdays | 4.9464 | 7.1071 | 60.30% |
| CatBoost with seasonal offset | 5.1250 | 6.7500 | 57.27% |

Validation spans 20 September to 17 October. Holdout spans 18 to 31 October.
MAE gives equal weight to each repository and date. Selection chose weekday_mean4
and was saved before holdout evaluation. Its later error is higher than CatBoost,
but holdout results do not retroactively alter the decision. Errors are substantial.
This demonstrates a reproducible procedure and its limits, not operational utility
or forecast superiority. It is not a test of the NYC geographic viewer.

## Source checks and terms

fetch_manifest.json records each API query, expected and received counts, count
rechecks, extraction times and SHA256 hashes. The exporter only writes coverage
after every partition succeeds. complete_dates therefore describes verified
extraction scope. It is not inferred from nonempty CSV dates and is not a claim
that the upstream source will never change. The API has a 1000 result search cap.
The exporter subdivides larger intervals and reconciles child and parent counts.

To create a new export, follow docs/ADAPTING_DATA.md. GH_TOKEN or GITHUB_TOKEN is
optional. Do not commit credentials. The code is MIT licensed. GitHub API access
and externally sourced facts retain their source terms. This archive redistributes
minimal public event metadata, not repository source code or issue prose.

Sources: [GitHub search API](https://docs.github.com/en/rest/search/search),
[CPython issues](https://github.com/python/cpython/issues),
[pandas issues](https://github.com/pandas-dev/pandas/issues).
