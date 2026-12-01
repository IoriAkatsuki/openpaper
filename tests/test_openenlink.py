"""openenlink 定位与命令生成(假文件系统与假 node, 不触网、不运行 npm)。"""

import shlex

import pytest

from openpaper import openenlink as oe
from openpaper.config import Config


def _source(root):
    """伪造一份已安装的 openenlink 源码(src/cli.ts + 编译出的 tcpip.wasm)。"""
    (root / "src").mkdir(parents=True)
    (root / "src" / "cli.ts").write_text("// cli")
    wasm = root / oe.WASM_RELPATH
    wasm.parent.mkdir(parents=True)
    wasm.write_bytes(b"\0asm")
    return root


def _node(path, version):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho v{version}\n")
    path.chmod(0o755)
    return path


def test_parse_node_version():
    assert (26, 13, 1) == oe.parse_node_version("v26.13.1\n")
    assert (27, 0, 0) == oe.parse_node_version("v27.0.0-alpha.0.1.1")
    assert oe.parse_node_version("garbage") is None


def test_find_node_prefers_first_new_enough(tmp_path):
    old = _node(tmp_path / "a" / "node", "22.23.3")
    new = _node(tmp_path / "b" / "node", "26.13.1")
    assert str(new) == oe.find_node([str(old), str(new)])
    assert oe.find_node([str(old)]) is None
    assert oe.find_node([str(tmp_path / "missing")]) is None


def test_find_source_order(tmp_path):
    vendored = tmp_path / "vendor"
    legacy = _source(tmp_path / "legacy")
    assert legacy == oe.find_source([vendored, legacy])  # 子模块没装好时回退到旧位置
    _source(vendored)
    assert vendored == oe.find_source([vendored, legacy])
    assert oe.find_source([tmp_path / "none"]) is None


def test_source_without_built_stack_is_not_usable(tmp_path):
    root = tmp_path / "src-only"
    (root / "src").mkdir(parents=True)
    (root / "src" / "cli.ts").write_text("// cli")
    assert oe.find_source([root]) is None  # npm install 还没编译 tcpip.wasm


def test_resolve_command_uses_configured_value_first(tmp_path, monkeypatch):
    monkeypatch.setattr(oe, "find_source", lambda *a: pytest.fail("should not search"))
    cfg = Config(tunnel_command="openenlink", cache_dir=str(tmp_path / "c"))
    assert "openenlink" == oe.resolve_command(cfg)


def test_resolve_command_builds_from_detected_install(tmp_path, monkeypatch):
    src = _source(tmp_path / "oe")
    node = _node(tmp_path / "node" / "bin" / "node", "26.13.1")
    monkeypatch.setattr(oe, "source_candidates", lambda: [src])
    monkeypatch.setattr(oe, "node_candidates", lambda root: [str(node)])
    cmd = oe.resolve_command(Config(cache_dir=str(tmp_path / "c")))
    assert f"{node} --disable-warning=ExperimentalWarning {src / 'src' / 'cli.ts'}" == cmd


def test_resolve_command_reports_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(oe, "source_candidates", lambda: [tmp_path / "none"])
    with pytest.raises(oe.OpenEnlinkMissing, match="tunnel install"):
        oe.resolve_command(Config(cache_dir=str(tmp_path / "c")))
    src = _source(tmp_path / "oe")
    monkeypatch.setattr(oe, "source_candidates", lambda: [src])
    monkeypatch.setattr(oe, "node_candidates", lambda root: [])
    with pytest.raises(oe.OpenEnlinkMissing, match="Node.js 26.9"):
        oe.resolve_command(Config(cache_dir=str(tmp_path / "c")))


def test_command_quotes_paths_with_spaces(tmp_path):
    src = tmp_path / "with space"
    node = tmp_path / "node dir" / "node"
    parts = shlex.split(oe.command_for(str(node), src))
    assert [str(node), "--disable-warning=ExperimentalWarning", str(src / "src" / "cli.ts")] == parts


def test_node_download_url():
    assert ("https://nodejs.org/dist/v26.13.1/node-v26.13.1-linux-x64.tar.xz"
            == oe.node_download_url("26.13.1", "linux", "x86_64"))
    assert ("https://nodejs.org/dist/v26.13.1/node-v26.13.1-darwin-arm64.tar.xz"
            == oe.node_download_url("26.13.1", "darwin", "arm64"))
    with pytest.raises(oe.OpenEnlinkMissing):
        oe.node_download_url("26.13.1", "win32", "AMD64")
