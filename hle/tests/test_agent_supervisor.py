"""The panel starts, restarts and stops the mocked agent child process."""

from __future__ import annotations

import sys
import threading
import time

from panel.agent import AgentSupervisor

TOKEN = "hle_token1234567890"

CONNECTED = (sys.executable, "-c", "import sys; sys.exit(0)")
RECONNECTING = (
    sys.executable,
    "-c",
    "import sys; print('not ready: agent is reconnecting', file=sys.stderr); sys.exit(1)",
)
SLEEPING = (sys.executable, "-c", "import time; time.sleep(5)")


class FakeProcess:
    def __init__(self) -> None:
        self._returncode = None
        self._done = threading.Event()

    def poll(self):
        return self._returncode

    def wait(self, timeout=None):
        self._done.wait(timeout)
        return self._returncode

    def terminate(self):
        self._returncode = 0
        self._done.set()

    def kill(self):
        self._returncode = -9
        self._done.set()

    def finish(self, code=0):
        self._returncode = code
        self._done.set()


def _wait_for(predicate, timeout=2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def _supervisor(
    tmp_path, procs, status_command=None, status_timeout=None
) -> AgentSupervisor:
    def fake_popen(command, **kwargs):
        process = FakeProcess()
        procs.append(process)
        return process

    options = {}
    if status_command is not None:
        options["status_command"] = status_command
    if status_timeout is not None:
        options["status_timeout"] = status_timeout

    return AgentSupervisor(
        command=("true",),
        log_path=tmp_path / "agent.log",
        popen=fake_popen,
        backoff_start=0.01,
        backoff_max=0.02,
        **options,
    )


def test_starts_when_token_is_set(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        assert len(procs) == 1
    finally:
        supervisor.stop()
    assert _wait_for(lambda: not supervisor.running)


def test_idle_without_token(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs)
    supervisor.start()
    try:
        assert not _wait_for(lambda: len(procs) > 0, timeout=0.1)
    finally:
        supervisor.stop()


def test_restarts_after_exit(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: len(procs) >= 1)
        procs[0].finish(1)
        assert _wait_for(lambda: len(procs) >= 2)
    finally:
        supervisor.stop()


def test_restarts_with_new_token_on_change(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        supervisor.set_token(TOKEN + "-rotated")
        assert _wait_for(lambda: len(procs) >= 2)
        assert supervisor.token == TOKEN + "-rotated"
    finally:
        supervisor.stop()


def test_stops_on_token_delete(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        supervisor.set_token("")
        assert _wait_for(lambda: not supervisor.running)
        count = len(procs)
        time.sleep(0.05)
        assert len(procs) == count
    finally:
        supervisor.stop()


def test_status_connected(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs, status_command=CONNECTED)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        status = supervisor.status()
        assert status["status"] == "connected"
        assert status["running"] is True
        assert "version" in status
    finally:
        supervisor.stop()


def test_status_reconnecting_strips_the_not_ready_prefix(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs, status_command=RECONNECTING)
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        status = supervisor.status()
        assert status["status"] == "reconnecting"
        assert status["running"] is True
        assert status["reason"] == "agent is reconnecting"
    finally:
        supervisor.stop()


def test_status_running_when_status_command_times_out(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(
        tmp_path, procs, status_command=SLEEPING, status_timeout=0.05
    )
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        status = supervisor.status()
        assert status["status"] == "running"
        assert status["running"] is True
        assert status["last_connected"] is None
    finally:
        supervisor.stop()


def _status_command(marker) -> tuple[str, ...]:
    return (
        sys.executable,
        "-c",
        "import pathlib, sys; sys.exit(0 if pathlib.Path(sys.argv[1]).exists() else 1)",
        str(marker),
    )


def test_status_includes_version_before_connecting(tmp_path) -> None:
    supervisor = _supervisor(tmp_path, [])

    status = supervisor.status()

    assert status["running"] is False
    assert "version" in status
    assert status["last_connected"] is None


def test_last_connected_is_set_on_the_first_connected_status(tmp_path) -> None:
    procs = []
    marker = tmp_path / "connected"
    supervisor = _supervisor(tmp_path, procs, status_command=_status_command(marker))
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        assert supervisor.status()["last_connected"] is None

        marker.write_text("1")
        connected = supervisor.status()
        assert connected["status"] == "connected"
        assert connected["last_connected"] is not None
        # Later connected polls keep the first timestamp.
        assert supervisor.status()["last_connected"] == connected["last_connected"]
    finally:
        supervisor.stop()


def test_status_parses_registration_from_the_last_log_line(tmp_path) -> None:
    procs = []
    supervisor = _supervisor(tmp_path, procs, status_command=CONNECTED)
    supervisor.log_path.write_text(
        "Agent registered: public_id=first endpoints=1\n"
        "reconnecting\n"
        "Agent registered: public_id=second endpoints=7\n"
    )
    supervisor.set_token(TOKEN)
    supervisor.start()
    try:
        assert _wait_for(lambda: supervisor.running)
        status = supervisor.status()
        assert status["public_id"] == "second"
        assert status["endpoints"] == 7
    finally:
        supervisor.stop()
