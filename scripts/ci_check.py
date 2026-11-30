import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import xml.etree.ElementTree as ET

import psutil
from pymongo import MongoClient
from pymongo.errors import PyMongoError


ROOT = Path(__file__).resolve().parents[1]


def repository_identity(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args])
    digest = hashlib.sha256()
    files = sorted(set(git('ls-files', '--cached', '--others', '--exclude-standard', '-z').split(b'\0')) - {b''})
    for name in files:
        path = Path(root) / os.fsdecode(name)
        digest.update(name + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b'missing')
    return {'commit': git('rev-parse', 'HEAD').decode().strip(), 'dirty': bool(git('status', '--porcelain')),
            'tree_sha256': digest.hexdigest()}


def run_owned_check(name, command, cwd, env, output, timeout=600):
    token = uuid4().hex
    started = time.monotonic()
    result = {'name': name, 'command': command}
    with (Path(output) / (name + '.log')).open('w', encoding='utf-8') as stream:
        with subprocess.Popen(command, cwd=cwd, env={**env, 'EVENT_FORECAST_CI_OWNER': token},
                              stdout=stream, stderr=subprocess.STDOUT) as process:
            try:
                result['returncode'] = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                result.update(returncode=124, reason='timeout')
                family = []
                try:
                    parent = psutil.Process(process.pid)
                    family = [*parent.children(recursive=True), parent]
                except psutil.NoSuchProcess:
                    pass
                for member in psutil.process_iter():
                    try:
                        if member.environ().get('EVENT_FORECAST_CI_OWNER') == token:
                            family.append(member)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                family = list({member.pid: member for member in family}.values())
                for member in reversed(family):
                    try:
                        member.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, alive = psutil.wait_procs(family, timeout=3)
                for member in alive:
                    try:
                        member.kill()
                    except psutil.NoSuchProcess:
                        pass
                psutil.wait_procs(alive, timeout=3)
                process.wait(timeout=5)
    result['duration_seconds'] = round(time.monotonic() - started, 3)
    return result


def suite_counts(path):
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else root.findall('testsuite')
    counts = {key: sum(int(suite.get(key, 0)) for suite in suites) for key in ('tests', 'failures', 'errors', 'skipped')}
    if not counts['tests'] or any(counts[key] for key in ('failures', 'errors', 'skipped')):
        raise ValueError('Release verification requires tests without failures, errors or skips')
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description='Verify one application revision against an owned native MongoDB')
    parser.add_argument('--mongod', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    initial = repository_identity(ROOT)
    report = {'schema_version': 'application-checks-v1', 'status': 'running', **initial,
              'python': platform.python_version(), 'platform': platform.platform(), 'checks': [],
              'started_at': datetime.now(timezone.utc).isoformat(),
              'packages': sorted(f"{item.metadata['Name']}=={item.version}" for item in distributions()),
              'dependency_lock_sha256': hashlib.sha256((ROOT / 'requirements.lock').read_bytes()).hexdigest()}
    env = {key: value for key, value in os.environ.items() if not key.startswith('MONGO_')}
    env.update(REQUIRE_MONGO_TESTS='1', MONGO_TEST_DB_NAME='nyc311_test_ci_' + uuid4().hex[:16],
               MONGOD_TEST_BIN=str(args.mongod.resolve()), PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    process, client = None, None
    try:
        with tempfile.TemporaryDirectory(prefix='event_forecast_ci_') as temporary:
            data = Path(temporary) / 'data'
            data.mkdir()
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            process = subprocess.Popen([str(args.mongod.resolve()), '--dbpath', str(data), '--bind_ip', '127.0.0.1',
                                        '--port', str(port), '--logpath', str(output / 'mongod.log')],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            env['MONGO_TEST_URI'] = f'mongodb://127.0.0.1:{port}'
            client = MongoClient(env['MONGO_TEST_URI'], serverSelectionTimeoutMS=250)
            try:
                for _ in range(120):
                    if process.poll() is not None:
                        raise RuntimeError('Owned MongoDB exited before becoming ready')
                    try:
                        client.admin.command('ping')
                        options = client.admin.command('getCmdLineOpts')['parsed']
                        if Path(options['storage']['dbPath']).resolve() != data.resolve():
                            raise RuntimeError('MongoDB port is not owned by this verifier')
                        report['mongodb'] = client.server_info()['version']
                        break
                    except PyMongoError:
                        time.sleep(.25)
                else:
                    raise TimeoutError('Owned MongoDB did not become ready')
                commands = [
                    ('python-tests', [sys.executable, '-m', 'pytest', '-q', '--junitxml=' + str(output / 'junit.xml')]),
                    ('lint', [sys.executable, '-m', 'ruff', 'check', '.']),
                    ('frontend', [shutil.which('node') or 'node', '--test', *[str(p) for p in sorted((ROOT / 'tests').glob('test_*.mjs'))]]),
                    ('example', [sys.executable, '-m', 'event_forecast', 'example', '--output', str(output / 'example')]),
                ]
                for name, command in commands:
                    print('Running ' + name, flush=True)
                    report['checks'].append(run_owned_check(name, command, ROOT, env, output))
                report['tests'] = suite_counts(output / 'junit.xml')
                final = repository_identity(ROOT)
                report['final_repository'] = final
                report['status'] = 'passed' if all(row['returncode'] == 0 for row in report['checks']) and not initial['dirty'] and final == initial else 'failed'
            finally:
                client.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
    except Exception as exc:
        report.update(status='failed', reason=type(exc).__name__ + ': ' + str(exc))
    finally:
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        hashes = {path.relative_to(output).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted(output.rglob('*')) if path.is_file()}
        (output / 'SHA256SUMS.json').write_text(json.dumps(hashes, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'output': str(output)}))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
