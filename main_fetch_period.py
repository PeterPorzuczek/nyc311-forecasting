"""Inclusive --start-date/--end-date NYC311 backfill."""
from pipeline.cli import entry

if __name__ == "__main__":
    raise SystemExit(entry("backfill"))
