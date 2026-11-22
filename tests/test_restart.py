"""Owns a separate mongod with its own dbPath/port. Never controls a service."""
import os
import shutil
import socket
import subprocess
import time

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError


@pytest.mark.integration
@pytest.mark.restart
def test_native_mongod_restart_persists_own_dbpath(tmp_path):
    binary = os.getenv("MONGOD_TEST_BIN") or shutil.which("mongod")
    if not binary:
        if os.getenv("REQUIRE_MONGO_TESTS") == "1":
            pytest.fail("CI restart test requires MONGOD_TEST_BIN or mongod on PATH")
        pytest.skip("No separate native mongod binary configured")
    data = tmp_path / "owned_mongod_data"
    data.mkdir()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    uri = f"mongodb://127.0.0.1:{port}"
    args = [binary, "--dbpath", str(data), "--port", str(port), "--bind_ip", "127.0.0.1",
            "--logpath", str(tmp_path / "mongod.log"), "--logappend"]
    owned = None

    def start():
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        client = MongoClient(uri, serverSelectionTimeoutMS=300, connectTimeoutMS=300)
        for _ in range(100):
            if process.poll() is not None:
                pytest.fail("Separate mongod failed to start; inspect fixture log")
            try:
                client.admin.command("ping")
                options = client.admin.command("getCmdLineOpts")["parsed"]
                from pathlib import Path
                if Path(options["storage"]["dbPath"]).resolve() != data.resolve():
                    client.close()
                    process.terminate()
                    process.wait(10)
                    pytest.fail("Port belongs to another Mongo instance; refusing any write or shutdown")
                return process, client
            except PyMongoError:
                time.sleep(0.1)
        process.terminate()
        process.wait(10)
        pytest.fail("Separate mongod did not become ready")

    def stop(process, client):
        # Only the owned port from this fixture, never the application's 27017.
        try:
            client.admin.command("shutdown", force=True)
        except PyMongoError:
            pass
        client.close()
        process.wait(20)

    try:
        owned, client = start()
        client.nyc311_test_restart_owned.records.insert_one({"_id": "persistent", "count": 7})
        stop(owned, client)
        owned = None
        owned, client = start()
        assert client.nyc311_test_restart_owned.records.find_one({"_id": "persistent"})["count"] == 7
        stop(owned, client)
        owned = None
    finally:
        if owned and owned.poll() is None:
            owned.terminate()
            owned.wait(20)
