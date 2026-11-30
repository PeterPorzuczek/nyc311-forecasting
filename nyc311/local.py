import argparse
import subprocess
import sys

from nyc311.core.common import ROOT


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run backfill, transform, prediction and evaluation')
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--config', default='config/local_six_months.json')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args(argv)
    shared = ['--config', args.config, '--run-id', args.run_id]
    if args.resume:
        shared.append('--resume')
    commands = [
        ['seed', *shared, '--start-date', args.start_date, '--end-date', args.end_date],
        ['prepare', *shared, '--input-manifest', args.run_id + ':ingestion'],
        ['predict', *shared, '--input-manifest', args.run_id + ':dataset', '--training-policy', 'auto'],
        ['evaluate', '--config', args.config, '--forecast-run-id', args.run_id],
    ]
    for command in commands:
        result = subprocess.run([sys.executable, str(ROOT / 'main.py'), *command], cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
