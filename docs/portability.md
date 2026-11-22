# Portable execution — November 23, 2026

Environment setup and local pipeline execution use Python:
`scripts/bootstrap.py` and `scripts/run_local.py`. The same code handles virtual
environment paths on POSIX and Windows. The repository contains no PowerShell scripts.
The README shows POSIX commands and explains how to invoke Python on Windows.

Source comments and docstrings were removed, including those in tests. Comparing
ASTs with the preceding commit, excluding docstrings, confirmed that calculations
and pipeline rules were unchanged. CLI descriptions are ordinary strings instead
of `__doc__`. Import-related entrypoint lint exceptions moved to `pyproject.toml`.

The complete suite with local MongoDB passed: **72 tests**, no skips, 141.65 seconds.
The first attempt used an excessively long test database name; the invocation
parameter was corrected and the tests rerun. Ruff passed. The application database
was not cleared.

Models were not retuned and selection decisions were not changed. Historical
experiment protocols retain their original file hashes. Removing comments changes
source bytes; reproducing that experiment requires its historical code revision,
not overwriting recorded checksums.

Portable deployment and ops tests live in the separate
[operations repository](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
