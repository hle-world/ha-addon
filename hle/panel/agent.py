"""Supervise the ``hle agent run`` child process.

The panel is the add-on's main process: it starts the agent when a token is
available, restarts it with exponential backoff if it exits, and stops it when
the token is cleared.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Sequence

from . import config
from . import logs

DEFAULT_COMMAND: tuple[str, ...] = ("hle", "agent", "run")
DEFAULT_STATUS_COMMAND: tuple[str, ...] = ("hle", "agent", "status", "--ready")

_STOP_WAIT = 5.0
_STATUS_TIMEOUT = 10.0
_REGISTRATION_LOG_LINES = 2000
_REGISTRATION_RE = re.compile(
    r"Agent registered: public_id=(?P<public_id>\S+) endpoints=(?P<endpoints>\d+)"
)
_NOT_READY_PREFIX = "not ready: "


def client_version() -> str | None:
    """The installed ``hle-client`` version, or None when it is not installed."""
    try:
        return metadata.version("hle-client")
    except metadata.PackageNotFoundError:
        return None


class AgentSupervisor:
    """Run and supervise ``hle agent run`` in a background thread."""

    def __init__(
        self,
        *,
        command: Sequence[str] = DEFAULT_COMMAND,
        status_command: Sequence[str] = DEFAULT_STATUS_COMMAND,
        log_path: Path,
        max_log_bytes: int = 5 * 1024 * 1024,
        log_keep: int = 2,
        backoff_start: float = 1.0,
        backoff_max: float = 60.0,
        status_timeout: float = _STATUS_TIMEOUT,
        popen: Callable[..., Any] = subprocess.Popen,
    ) -> None:
        self.command = tuple(command)
        self.status_command = tuple(status_command)
        self.log_path = Path(log_path)
        self.max_log_bytes = max_log_bytes
        self.log_keep = log_keep
        self.backoff_start = backoff_start
        self.backoff_max = backoff_max
        self.status_timeout = status_timeout
        self._popen = popen
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: Any = None
        self._token = ""
        self._restart_now = False
        self._spawns = 0
        self._connected = False
        self._last_connected: str | None = None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopped.clear()
            self._thread = threading.Thread(
                target=self._loop, name="hle-agent-supervisor", daemon=True
            )
            self._thread.start()

    def stop(self, timeout: float = _STOP_WAIT) -> None:
        with self._lock:
            self._stopped.set()
            self._restart_now = False
            process = self._process
            thread = self._thread
        self._wake.set()
        if process is not None and process.poll() is None:
            self._terminate(process)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        with self._lock:
            self._thread = None

    def restart(self) -> None:
        """Stop the current agent so the supervisor starts a fresh one."""
        with self._lock:
            process = self._process
            running = process is not None and process.poll() is None
            if running:
                self._restart_now = True
        if running:
            self._terminate(process)
        self._wake.set()

    def set_token(self, token: str) -> None:
        """Update the token; restart the agent when it changed."""
        token = token or ""
        with self._lock:
            changed = token != self._token
            self._token = token
            process = self._process
            running = process is not None and process.poll() is None
            if changed and running:
                self._restart_now = True
        if changed and running:
            self._terminate(process)
        self._wake.set()

    # -- state -------------------------------------------------------------

    @property
    def running(self) -> bool:
        with self._lock:
            process = self._process
            return process is not None and process.poll() is None

    @property
    def spawns(self) -> int:
        with self._lock:
            return self._spawns

    @property
    def token(self) -> str:
        with self._lock:
            return self._token

    def status(self) -> dict:
        """Return the agent's status, from `hle agent status --ready`."""
        version = client_version()
        if not self.running:
            with self._lock:
                last_connected = self._last_connected
            return {
                "status": "stopped",
                "running": False,
                "version": version,
                "last_connected": last_connected,
            }
        data = self._read_status()
        data.update(self._read_registration())
        data["running"] = True
        data["version"] = version
        with self._lock:
            data["last_connected"] = self._last_connected
        return data

    # -- internals ---------------------------------------------------------

    def _loop(self) -> None:
        delay = self.backoff_start
        while not self._stopped.is_set():
            token = self.token
            if not token:
                delay = self.backoff_start
                self._wait(0.5)
                continue
            process = self._spawn(token)
            if self._stopped.is_set():
                if process.poll() is None:
                    self._terminate(process)
                break
            try:
                process.wait()
            except Exception:
                pass
            with self._lock:
                if self._process is process:
                    self._process = None
                self._connected = False
            if self._stopped.is_set():
                break
            with self._lock:
                restart_now = self._restart_now
                self._restart_now = False
            if restart_now or not self.token:
                delay = self.backoff_start
                continue
            self._wait(delay)
            delay = min(delay * 2, self.backoff_max)

    def _spawn(self, token: str) -> Any:
        with self._lock:
            logs.rotate(self.log_path, self.max_log_bytes, self.log_keep)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            env["HLE_AGENT_TOKEN"] = token
            env["HLE_AGENT_STATS_SOCKET"] = str(config.STATS_SOCKET)
            handle = open(self.log_path, "ab")
            self._spawns += 1
        try:
            process = self._popen(
                list(self.command),
                stdout=handle,
                stderr=subprocess.STDOUT,
                env=env,
            )
        finally:
            handle.close()
        with self._lock:
            self._process = process
            stale = self._token != token
            if stale:
                self._restart_now = True
        if stale:
            self._terminate(process)
        return process

    def _terminate(self, process: Any) -> None:
        try:
            process.terminate()
        except Exception:
            return
        try:
            process.wait(timeout=_STOP_WAIT)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except Exception:
                pass
        except Exception:
            pass

    def _wait(self, timeout: float) -> None:
        self._wake.wait(timeout)
        self._wake.clear()

    def _read_status(self) -> dict:
        try:
            completed = subprocess.run(
                list(self.status_command),
                capture_output=True,
                text=True,
                timeout=self.status_timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            self._note_connection(False)
            return {"status": "running"}
        if completed.returncode == 0:
            self._note_connection(True)
            return {"status": "connected"}
        self._note_connection(False)
        reason = completed.stderr.strip()
        if reason.startswith(_NOT_READY_PREFIX):
            reason = reason[len(_NOT_READY_PREFIX) :].strip()
        return {"status": "reconnecting", "reason": reason}

    def _note_connection(self, connected: bool) -> None:
        """Record the first time we see ``connected`` after a broken state."""
        with self._lock:
            if connected and not self._connected:
                self._last_connected = datetime.now(timezone.utc).isoformat()
            self._connected = connected

    def _read_registration(self) -> dict:
        """Return ``public_id`` and ``endpoints`` from the last registration line."""
        for line in reversed(logs.tail(self.log_path, _REGISTRATION_LOG_LINES)):
            match = _REGISTRATION_RE.search(line)
            if match:
                return {
                    "public_id": match.group("public_id"),
                    "endpoints": int(match.group("endpoints")),
                }
        return {}
