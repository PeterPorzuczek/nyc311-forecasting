"""Evaluate completed forecasts only when a mature label version exists."""
from pipeline.cli import entry

if __name__ == "__main__":
    raise SystemExit(entry("evaluate"))
