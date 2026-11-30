import pytest

from nyc311.core import atomic


def test_transient_windows_lock_preserves_original_until_atomic_replace(tmp_path, monkeypatch):
    source, target = tmp_path / 'new.tmp', tmp_path / 'report.json'
    source.write_text('new')
    target.write_text('old')
    real_replace = atomic.os.replace
    attempts = []
    def replace(a, b):
        attempts.append(1)
        assert target.read_text() == 'old'
        if len(attempts) < 3:
            error = PermissionError('shared handle')
            error.winerror = 32
            raise error
        real_replace(a, b)
    monkeypatch.setattr(atomic.os, 'replace', replace)
    monkeypatch.setattr(atomic.time, 'sleep', lambda delay: None)
    atomic.replace_file(source, target)
    assert target.read_text() == 'new'
    assert len(attempts) == 3


def test_persistent_access_error_is_not_hidden(monkeypatch):
    calls = []
    def denied(*args):
        calls.append(1)
        error = PermissionError('denied')
        error.winerror = 5
        raise error
    monkeypatch.setattr(atomic.os, 'replace', denied)
    monkeypatch.setattr(atomic.time, 'sleep', lambda delay: None)
    with pytest.raises(PermissionError):
        atomic.replace_file('source', 'target')
    assert len(calls) == 6
