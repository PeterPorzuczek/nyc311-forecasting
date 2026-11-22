"""Hard time budget using owned native CPU worker processes, on Linux/Windows."""
import multiprocessing as mp
import os
import pickle
import tempfile
from pathlib import Path

from pipeline.common import ModelingError


def _worker(connection, output, function, args, threads):
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = str(threads)
    from threadpoolctl import threadpool_limits
    try:
        with threadpool_limits(limits=threads):
            result = function(*args)
        Path(output).write_bytes(pickle.dumps(result, protocol=5))
        connection.send({"status": "ok"})
    except Exception as exc:
        connection.send({"status": "error", "error": type(exc).__name__ + ": " + str(exc)[:1000]})
    finally:
        connection.close()


def bounded(function, args, config):
    ctx = mp.get_context("spawn")
    receive, send = ctx.Pipe(duplex=False)
    fd, output = tempfile.mkstemp(prefix="nyc311-worker-", suffix=".pickle")
    os.close(fd)
    process = ctx.Process(target=_worker, args=(send, output, function, args, config.cpu_threads))
    try:
        process.start()
        send.close()
        process.join(config.candidate_timeout_seconds)
        if process.is_alive():
            process.terminate()
            process.join(10)
            raise ModelingError("candidate_time_budget_exceeded")
        if not receive.poll():
            raise ModelingError("candidate_worker_failed")
        message = receive.recv()
        if message["status"] != "ok":
            raise ModelingError(message["error"])
        return pickle.loads(Path(output).read_bytes())
    finally:
        receive.close()
        Path(output).unlink(missing_ok=True)


def fit_model(name, panel, config):
    from models.validation import make_model
    return make_model(name, config).fit(panel)
