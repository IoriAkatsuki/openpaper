"""隧道监管: 退避、命令行、重启与 token 失效处理(假进程, 不触网)。"""

import importlib
import io
import signal
import subprocess
import sys
import threading
import types

import pytest

from openpaper import tunnel_manager as tm
from openpaper import tunnel_service as ts
from openpaper.config import Config
from openpaper.tunnel import TunnelError, TunnelRules

FAKE_TOKEN = "00000000-1111-2222-3333-444444444444"
RULES = TunnelRules(host="gw.example", port=8443, user="B1", dns="10.10.240.10", token=FAKE_TOKEN)
CONFIG = Config(tunnel_enabled=True, tunnel_command="node /x/cli.ts")


@pytest.mark.parametrize("prev,lived,expected", [
    (0, 0, tm.MIN_BACKOFF_S), (tm.MIN_BACKOFF_S, 1, 2 * tm.MIN_BACKOFF_S),
    (tm.MAX_BACKOFF_S, 1, tm.MAX_BACKOFF_S), (tm.MAX_BACKOFF_S, tm.STABLE_S, tm.QUICK_RESTART_S),
    (tm.QUICK_RESTART_S, 1, tm.MIN_BACKOFF_S)])
def test_next_delay(prev, lived, expected):
    assert expected == tm.next_delay(prev, lived)


def test_build_command_has_no_token():
    cmd = tm.build_command(CONFIG, RULES)
    assert ["node", "/x/cli.ts", "connect", "--gateway", "gw.example:8443", "--user", "B1"] == cmd[:7]
    assert ["--dns", "10.10.240.10"] == cmd[-2:]
    assert "1088" == cmd[cmd.index("--port") + 1]
    assert all(FAKE_TOKEN not in part for part in cmd)


def test_build_command_requires_tunnel_command():
    with pytest.raises(TunnelError):
        tm.build_command(Config(), RULES)


def test_listen_port():
    assert 1088 == tm.listen_port("")
    assert 2000 == tm.listen_port("socks5h://127.0.0.1:2000")


class _Proc:
    """可控的假子进程: exit_after 次 poll 后退出, 输出 lines。"""

    def __init__(self, lines=(), exit_after=None):
        self.stdout = iter(lines)
        self._polls, self._exit_after, self.code = 0, exit_after, None

    def poll(self):
        self._polls += 1
        if self.code is None and self._exit_after is not None and self._polls > self._exit_after:
            self.code = 1
        return self.code

    def terminate(self):
        self.code = -15

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


@pytest.fixture(autouse=True)
def fast_timers(monkeypatch, request):
    if request.node.name.startswith("test_next_delay"):
        return  # 退避表用真实常量校验
    for name, value in [("START_POLL_S", 0.001), ("HEALTH_INTERVAL_S", 0.001),
                        ("MIN_BACKOFF_S", 0.001), ("MAX_BACKOFF_S", 0.002),
                        ("QUICK_RESTART_S", 0.001), ("START_TIMEOUT_S", 0.05)]:
        monkeypatch.setattr(tm, name, value)
    monkeypatch.setattr(tm.time, "sleep", lambda s: None)


def _run(procs, probe, rules_source=None, cycles=2):
    """跑到第 cycles 次取规则时停止; 返回 (取规则时的 force 列表, spawn 收到的 token 列表)。"""
    forces, tokens, states = [], [], []
    sup = None

    def source(force):
        forces.append(force)
        if len(forces) > cycles:
            sup.stop()
            raise TunnelError("stop")
        return rules_source(force) if rules_source else RULES

    def spawn(cmd, token):
        tokens.append(token)
        return procs.pop(0)

    sup = tm.Supervisor(CONFIG, source, tm.Deps(spawn=spawn, probe=probe, on_state=states.append))
    t = threading.Thread(target=sup.run)
    t.start()
    t.join(timeout=10)
    assert not t.is_alive()
    return forces, tokens, states


def test_dead_process_is_restarted_with_fresh_rules():
    forces, tokens, states = _run([_Proc(exit_after=3), _Proc(exit_after=3)], probe=lambda p: True)
    assert [False, False, False] == forces
    assert [FAKE_TOKEN, FAKE_TOKEN] == tokens
    assert "up" in [s["state"] for s in states]
    assert "stopped" == states[-1]["state"]


def test_rejected_token_forces_relogin():
    lines = ["Gateway rejected authentication: 0001\n"]
    forces, _, states = _run([_Proc(lines, exit_after=0), _Proc(exit_after=0)], probe=lambda p: False)
    assert [False, True, False] == forces
    assert "rejected" == [s for s in states if s["state"] == "backoff"][0]["detail"]


def test_unhealthy_tunnel_is_restarted():
    calls = []

    def probe(p):
        calls.append(p)
        return len(calls) == 1  # 启动时健康, 之后一直失败

    _, _, states = _run([_Proc()], probe=probe, cycles=1)
    assert "unhealthy" == [s for s in states if s["state"] == "backoff"][0]["detail"]


def test_unhealthy_process_gets_terminated():
    proc = _Proc()
    probes = iter([True, False, False, False])
    _run([proc], probe=lambda p: next(probes, False), cycles=1)
    assert -15 == proc.code


def test_start_failure_backs_off_without_spawning():
    def bad(force):
        raise TunnelError("portal down")
    forces, tokens, _ = _run([], probe=lambda p: True, rules_source=bad)
    assert [] == tokens
    assert 3 == len(forces)


def test_start_timeout_when_never_healthy():
    proc = _Proc()
    _, _, states = _run([proc], probe=lambda p: False, cycles=1)
    assert "start_timeout" == [s for s in states if s["state"] == "backoff"][0]["detail"]
    assert -15 == proc.code


def test_build_command_windows_paths(monkeypatch):
    monkeypatch.setattr(tm.sys, "platform", "win32")
    cfg = Config(tunnel_enabled=True, tunnel_command=r"C:\tools\openenlink\openenlink.exe")
    cmd = tm.build_command(cfg, RULES)
    assert cmd[0] == r"C:\tools\openenlink\openenlink.exe"
    assert cmd[1] == "connect"


@pytest.mark.parametrize("platform,expect_preexec", [
    ("linux", True),
    ("darwin", False),
    ("win32", False),
])
def test_spawn_child_preexec_fn_by_platform(monkeypatch, platform, expect_preexec):
    captured = {}

    class _DummyProc:
        def __init__(self):
            self.stdin = io.StringIO()

    def fake_popen(cmd, **kwargs):
        captured.update(kwargs)
        return _DummyProc()

    monkeypatch.setattr(tm.sys, "platform", platform)
    monkeypatch.setattr(tm.subprocess, "Popen", fake_popen)
    tm.spawn_child(["openenlink", "connect"], FAKE_TOKEN)
    if expect_preexec:
        assert captured.get("preexec_fn") is tm._die_with_parent
    else:
        assert "preexec_fn" not in captured


def test_tunnel_service_importable_without_fcntl(monkeypatch):
    monkeypatch.setitem(sys.modules, "fcntl", None)
    reloaded = importlib.reload(ts)
    assert hasattr(reloaded, "_try_lock")
    monkeypatch.undo()
    importlib.reload(ts)


def test_tunnel_service_try_lock_win32(monkeypatch, tmp_path):
    lock_file = tmp_path / "tunnel.lock"
    calls = []
    fake_msvcrt = types.SimpleNamespace(
        LK_NBLCK=1,
        LK_UNLCK=2,
        locking=lambda fd, mode, nbytes: calls.append((fd, mode, nbytes)),
    )
    monkeypatch.setattr(ts, "LOCK_FILE", lock_file)
    monkeypatch.setattr(ts.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "msvcrt", fake_msvcrt)

    fh = ts._try_lock()
    assert fh is not None
    assert lock_file.stat().st_size >= 1
    assert calls[0][1:] == (1, 1)

    ts._unlock(fh)
    assert calls[1][1:] == (2, 1)

    def raise_locked(fd, mode, nbytes):
        raise OSError("already locked")

    fake_msvcrt.locking = raise_locked
    assert ts._try_lock() is None
    assert ts.is_running() is True


def test_tunnel_service_try_lock_posix(monkeypatch, tmp_path):
    lock_file = tmp_path / "tunnel.lock"
    monkeypatch.setattr(ts, "LOCK_FILE", lock_file)
    monkeypatch.setattr(ts.sys, "platform", "linux")

    fh = ts._try_lock()
    assert fh is not None
    assert ts._try_lock() is None
    ts._unlock(fh)
    assert ts.is_running() is False


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_tunnel_service_start_detached_flags(monkeypatch, platform):
    captured = {}

    def fake_popen(cmd, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(ts.sys, "platform", platform)
    monkeypatch.setattr(ts, "is_running", lambda: False)
    monkeypatch.setattr(ts, "_use_systemd", lambda: False)
    monkeypatch.setattr(ts.subprocess, "Popen", fake_popen)

    assert ts.start() == "started (detached)"
    if platform == "win32":
        expected_flags = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        )
        assert captured.get("creationflags") == expected_flags
        assert "start_new_session" not in captured
    else:
        assert captured.get("start_new_session") is True
        assert "creationflags" not in captured


def test_tunnel_service_stop_win32_taskkill_and_fallback(monkeypatch):
    runs = []
    kills = []
    running_seq = iter([True, False])

    monkeypatch.setattr(ts.sys, "platform", "win32")
    monkeypatch.setattr(ts, "_use_systemd", lambda: False)
    monkeypatch.setattr(ts, "read_state", lambda: {"pid": 4321})
    monkeypatch.setattr(ts, "is_running", lambda: next(running_seq, False))
    monkeypatch.setattr(
        ts.subprocess,
        "run",
        lambda cmd, **kwargs: (runs.append(cmd), types.SimpleNamespace(returncode=0))[1],
    )
    monkeypatch.setattr(ts.os, "kill", lambda pid, sig: kills.append((pid, sig)))

    assert ts.stop() == "stopped"
    assert runs == [["taskkill", "/PID", "4321", "/T", "/F"]]
    assert kills == []

    # Fallback to os.kill when taskkill fails, and handle ProcessLookupError gracefully
    running_seq2 = iter([True, False])
    monkeypatch.setattr(ts, "is_running", lambda: next(running_seq2, False))
    monkeypatch.setattr(
        ts.subprocess,
        "run",
        lambda cmd, **kwargs: types.SimpleNamespace(returncode=1),
    )

    def raise_not_found(pid, sig):
        kills.append((pid, sig))
        raise ProcessLookupError

    monkeypatch.setattr(ts.os, "kill", raise_not_found)
    assert ts.stop() == "stopped"
    assert kills == [(4321, signal.SIGTERM)]


def test_tunnel_service_stop_posix_handles_process_lookup_error(monkeypatch):
    running_seq = iter([True, False])
    monkeypatch.setattr(ts.sys, "platform", "linux")
    monkeypatch.setattr(ts, "_use_systemd", lambda: False)
    monkeypatch.setattr(ts, "read_state", lambda: {"pid": 9999})
    monkeypatch.setattr(ts, "is_running", lambda: next(running_seq, False))

    def raise_not_found(pid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(ts.os, "kill", raise_not_found)
    assert ts.stop() == "stopped"
