import os
from pathlib import Path
import subprocess
import sys

import pytest


def test_ci_identity_detects_tracked_source_changes(tmp_path):
    from scripts.ci_check import repository_identity
    (tmp_path / 'source.py').write_text('value = 1\n')
    for args in (['init'], ['add', '.'], ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'fixture']):
        subprocess.run(['git', '-C', str(tmp_path), *args], check=True, capture_output=True)
    initial = repository_identity(tmp_path)
    (tmp_path / 'source.py').write_text('value = 2\n')
    final = repository_identity(tmp_path)
    assert initial['commit'] == final['commit']
    assert not initial['dirty'] and final['dirty']
    assert initial['tree_sha256'] != final['tree_sha256']


def test_ci_timeout_stops_owned_descendants(tmp_path):
    import psutil
    from scripts.ci_check import run_owned_check
    pid_file = tmp_path / 'child.pid'
    program = ('import subprocess,sys,time,pathlib\n'
               'p=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"])\n'
               f'pathlib.Path({str(pid_file)!r}).write_text(str(p.pid))\n'
               'time.sleep(60)')
    result = run_owned_check('timeout', [sys.executable, '-c', program], tmp_path, dict(os.environ),
                             tmp_path, timeout=1)
    pid = int(pid_file.read_text())
    assert result['returncode'] != 0 and result['reason'] == 'timeout'
    assert not psutil.pid_exists(pid)


@pytest.mark.parametrize('counts', [dict(tests=0), dict(tests=2, skipped=1), dict(tests=2, failures=1)])
def test_ci_rejects_empty_failed_or_skipped_suite(tmp_path, counts):
    from scripts.ci_check import suite_counts
    path = Path(tmp_path) / 'junit.xml'
    attributes = ' '.join(f'{key}="{value}"' for key, value in counts.items())
    path.write_text(f'<testsuites><testsuite {attributes}/></testsuites>')
    with pytest.raises(ValueError):
        suite_counts(path)
