import argparse
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description='Run backfill, transform, prediction and evaluation')
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--config', default='config/local_six_months.json')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    python = root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    shared = ['--config', args.config, '--run-id', args.run_id]
    if args.resume:
        shared.append('--resume')
    commands = [
        ['main_fetch_period.py', *shared, '--start-date', args.start_date, '--end-date', args.end_date],
        ['main_transform.py', *shared, '--input-manifest', args.run_id + ':ingestion'],
        ['main_prediction.py', *shared, '--input-manifest', args.run_id + ':dataset', '--training-policy', 'auto'],
        ['main_evaluate.py', '--config', args.config, '--forecast-run-id', args.run_id],
    ]
    for command in commands:
        subprocess.run([str(python), *command], cwd=root, check=True)


if __name__ == '__main__':
    main()
