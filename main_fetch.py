"""Daily NYC311 import with resumable checkpoints."""
from pipeline.cli import entry

if __name__ == "__main__":
    raise SystemExit(entry("daily"))
