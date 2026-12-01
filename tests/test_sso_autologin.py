"""统一认证自动登录: 钥匙环读写与表单填写(不触网, 不真正调用钥匙环)。"""

import subprocess
import sys

import pytest

from openpaper import sso_autologin
from openpaper.sso_autologin import fill_cas_form, load_credentials, save_credentials


def test_no_secret_tool_returns_none(monkeypatch):
    monkeypatch.setattr(sso_autologin.shutil, "which", lambda name: None)
    assert None is load_credentials("南京邮电大学")


def test_empty_school_returns_none():
    assert None is load_credentials("")


def _fake_run(store):
    def run(cmd, input=None, capture_output=True, text=True, timeout=0):
        attrs = dict(zip(cmd[2::2], cmd[3::2])) if cmd[1] == "lookup" else {}
        if cmd[1] == "store":
            kind = cmd[cmd.index("kind") + 1]
            store[kind] = input
            return subprocess.CompletedProcess(cmd, 0, "", "")
        value = store.get(attrs.get("kind"))
        return subprocess.CompletedProcess(cmd, 0 if value else 1, value or "", "")
    return run


def test_save_then_load_roundtrip(monkeypatch):
    store = {}
    monkeypatch.setattr(sso_autologin.shutil, "which", lambda name: "/bin/secret-tool")
    monkeypatch.setattr(sso_autologin.subprocess, "run", _fake_run(store))
    assert True is save_credentials("南京邮电大学", "student01", "pw")
    assert ("student01", "pw") == load_credentials("南京邮电大学")


def test_missing_password_returns_none(monkeypatch):
    monkeypatch.setattr(sso_autologin.shutil, "which", lambda name: "/bin/secret-tool")
    monkeypatch.setattr(sso_autologin.subprocess, "run", _fake_run({"username": "u"}))
    assert None is load_credentials("南京邮电大学")


class _Loc:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    @property
    def first(self):
        return self

    def count(self):
        return 1 if "password" in self.sel and self.page.has_form else 0

    def fill(self, v):
        self.page.filled.append(v)

    def click(self):
        self.page.clicked = True


class _Page:
    def __init__(self, has_form):
        self.has_form, self.filled, self.clicked = has_form, [], False

    def locator(self, sel):
        return _Loc(self, sel)


def test_fill_cas_form_submits():
    page = _Page(True)
    assert True is fill_cas_form(page, "u", "p")
    assert (["u", "p"], True) == (page.filled, page.clicked)


def test_fill_cas_form_without_form_does_nothing():
    page = _Page(False)
    assert False is fill_cas_form(page, "u", "p")
    assert ([], False) == (page.filled, page.clicked)


def test_load_credentials_falls_back_to_legacy_service_and_migrates(monkeypatch):
    from openpaper import sso_autologin as sa
    store = {("vpnsci", "username"): "student01", ("vpnsci", "password"): "pw"}
    saved = []

    def fake(args, stdin=None):
        if args[0] == "store":
            saved.append((args[3], args[7], stdin))
            return ""
        return store.get((args[2], args[6]))

    monkeypatch.setattr(sa, "_secret_cmd", fake)
    assert ("student01", "pw") == sa.load_credentials("南京邮电大学")
    assert [("openpaper", "username", "student01"), ("openpaper", "password", "pw")] == saved


class _FakeKeyring:
    def __init__(self, initial=None, raise_on_set=False, raise_on_get=False):
        self.store = dict(initial or {})
        self.raise_on_set = raise_on_set
        self.raise_on_get = raise_on_get

    def set_password(self, service, key, value):
        if self.raise_on_set:
            raise RuntimeError("backend locked")
        self.store[(service, key)] = value

    def get_password(self, service, key):
        if self.raise_on_get:
            raise RuntimeError("backend unavailable")
        return self.store.get((service, key))


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_keyring_save_then_load_roundtrip(monkeypatch, platform):
    monkeypatch.setattr(sso_autologin.sys, "platform", platform)
    fake_kr = _FakeKeyring()
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)

    assert True is save_credentials("南京邮电大学", "student01", "pw")
    assert fake_kr.store == {
        ("openpaper:南京邮电大学", "username"): "student01",
        ("openpaper:南京邮电大学", "password"): "pw",
    }
    assert ("student01", "pw") == load_credentials("南京邮电大学")


def test_keyring_legacy_migration(monkeypatch):
    monkeypatch.setattr(sso_autologin.sys, "platform", "darwin")
    fake_kr = _FakeKeyring({
        ("vpnsci:南京邮电大学", "username"): "student01",
        ("vpnsci:南京邮电大学", "password"): "pw",
    })
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)

    assert ("student01", "pw") == load_credentials("南京邮电大学")
    assert fake_kr.store[("openpaper:南京邮电大学", "username")] == "student01"
    assert fake_kr.store[("openpaper:南京邮电大学", "password")] == "pw"


def test_keyring_errors_return_false_or_none(monkeypatch):
    monkeypatch.setattr(sso_autologin.sys, "platform", "win32")
    fake_kr = _FakeKeyring(raise_on_set=True, raise_on_get=True)
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)

    assert False is save_credentials("南京邮电大学", "student01", "pw")
    assert None is load_credentials("南京邮电大学")


def test_keyring_missing_module_returns_false_or_none(monkeypatch):
    monkeypatch.setattr(sso_autologin.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "keyring", None)

    assert False is save_credentials("南京邮电大学", "student01", "pw")
    assert None is load_credentials("南京邮电大学")


def test_linux_falls_back_to_keyring_when_no_secret_tool(monkeypatch):
    monkeypatch.setattr(sso_autologin.sys, "platform", "linux")
    monkeypatch.setattr(sso_autologin.shutil, "which", lambda name: None)
    fake_kr = _FakeKeyring()
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)

    assert True is save_credentials("南京邮电大学", "student01", "pw")
    assert ("student01", "pw") == load_credentials("南京邮电大学")
