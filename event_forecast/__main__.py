import argparse


def main():
    parser = argparse.ArgumentParser(description="Daily event preparation and reproducible forecast experiments")
    parser.add_argument("task", choices=["example", "export-github", "compare"])
    args, remainder = parser.parse_known_args()
    if args.task == "example":
        from event_forecast.experiment import main as task
    elif args.task == "compare":
        from event_forecast.comparison import main as task
    else:
        from event_forecast.github_export import main as task
    return task(remainder)


if __name__ == "__main__":
    raise SystemExit(main())
