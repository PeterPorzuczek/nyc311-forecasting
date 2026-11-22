import argparse
from pathlib import Path
import subprocess
import sys
import os
import venv


def main():
    parser = argparse.ArgumentParser(description='Create the Python 3.12 application environment')
    parser.add_argument('--test', action='store_true')
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        raise SystemExit('Python 3.12 required')
    root = Path(__file__).resolve().parents[1]
    directory = root / '.venv'
    venv.EnvBuilder(with_pip=True).create(directory)
    python = directory / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    subprocess.run([str(python), '-c', 'import sys; assert sys.version_info[:2] == (3, 12)'], check=True)
    requirements = root / ('requirements-test.lock' if args.test else 'requirements.lock')
    subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(requirements)], check=True)
    subprocess.run([str(python), '-m', 'pip', 'check'], check=True)


if __name__ == '__main__':
    main()
