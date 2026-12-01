"""定位与安装 openenlink(易安联隧道客户端, 以 git 子模块 vendor/openenlink 随仓库分发)。

openenlink 是 Node.js 程序(AGPL-3.0), 只作为独立子进程调用, 代码不并入本包。
运行它需要 Node.js 26.9+ 和 `npm install` 编译出的 TCP/IP 栈(tcpip.wasm)。
"""

import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from .config import DEFAULT_BASE_DIR, Config

MIN_NODE = (26, 9, 0)
NODE_VERSION = "26.13.1"  # install 时下载的版本(仅当找不到够新的 Node 时)
NODE_FLAGS = "--disable-warning=ExperimentalWarning"
WASM_RELPATH = Path("vendor/tcpip.js/packages/tcpip/tcpip.wasm")
CLI_RELPATH = Path("src/cli.ts")
REPO_ROOT = Path(__file__).resolve().parent.parent
VENDORED = REPO_ROOT / "vendor" / "openenlink"
CLONED = DEFAULT_BASE_DIR / "openenlink"  # pip 安装时没有 vendor/, 克隆到这里
LEGACY = Path.home() / "openenlink-src"
REPO_URL = "https://github.com/IoriAkatsuki/openenlink.git"
BRANCH = "njupt"  # 含 connect 子命令与 DNS 失败缓存, 合入上游前用这个分支
NODE_HOME = DEFAULT_BASE_DIR / "node"
VERSION_TIMEOUT_S = 10
NPM_TIMEOUT_S = 1800  # 首次会下载 wasi-sdk 并编译 lwIP
DOWNLOAD_TIMEOUT_S = 300


class OpenEnlinkMissing(RuntimeError):
    """找不到可用的 openenlink 或 Node.js; 消息里写明下一步怎么做。"""


def parse_node_version(text: str) -> tuple[int, int, int] | None:
    m = re.match(r"\s*v?(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None


def _node_version(node: str) -> tuple[int, int, int] | None:
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True,
                             timeout=VERSION_TIMEOUT_S).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_node_version(out)


def find_node(candidates: list[str]) -> str | None:
    """第一个版本 >= 26.9 的 node。"""
    for node in candidates:
        version = _node_version(node)
        if version and version >= MIN_NODE:
            return node
    return None


def node_candidates(source: Path) -> list[str]:
    """openenlink 自己下载的 node(.cache/node-dl) → install 下载的 → PATH 上的。"""
    exe = "node.exe" if sys.platform == "win32" else "bin/node"
    found = sorted((source / ".cache" / "node-dl").glob(f"node-v*/{exe}"), reverse=True)
    found += sorted(NODE_HOME.glob(f"node-v*/{exe}"), reverse=True)
    system = shutil.which("node")
    return [str(p) for p in found] + ([system] if system else [])


def is_installed(root: Path) -> bool:
    return (root / CLI_RELPATH).is_file() and (root / WASM_RELPATH).is_file()


def source_candidates() -> list[Path]:
    return [VENDORED, CLONED, LEGACY]


def find_source(candidates: list[Path]) -> Path | None:
    return next((root for root in candidates if is_installed(root)), None)


def command_for(node: str, source: Path) -> str:
    return shlex.join([node, NODE_FLAGS, str(source / CLI_RELPATH)])


def resolve_command(config: Config) -> str:
    """配置了 tunnel_command 就用它; 否则自动定位源码与 Node。"""
    if config.tunnel_command:
        return config.tunnel_command
    source = find_source(source_candidates())
    if source is None:
        raise OpenEnlinkMissing("未找到 openenlink: 运行 `openpaper tunnel install` 安装")
    node = find_node(node_candidates(source))
    if node is None:
        raise OpenEnlinkMissing("openenlink 需要 Node.js 26.9+: 运行 `openpaper tunnel install` 下载")
    return command_for(node, source)


def node_download_url(version: str, system: str, machine: str) -> str:
    os_name = {"linux": "linux", "darwin": "darwin"}.get(system.lower())
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine.lower())
    if not os_name or not arch:
        raise OpenEnlinkMissing(f"不支持自动下载 Node.js 到 {system}/{machine}, 请手动安装 Node.js 26.9+")
    return f"https://nodejs.org/dist/v{version}/node-v{version}-{os_name}-{arch}.tar.xz"


def _run(cmd: list[str], cwd: Path | None = None, env: dict | None = None, timeout: int = NPM_TIMEOUT_S) -> None:
    subprocess.run(cmd, cwd=cwd, env=env, check=True, timeout=timeout)


def fetch_source(log=print) -> Path:
    """git 仓库里用子模块; pip 安装的包没有 vendor/, 克隆 fork 到 ~/.openpaper/openenlink。"""
    if (REPO_ROOT / ".gitmodules").is_file():
        log("初始化子模块 vendor/openenlink …")
        _run(["git", "submodule", "update", "--init", "--recursive", "vendor/openenlink"], cwd=REPO_ROOT)
        return VENDORED
    if not (CLONED / ".git").exists():
        log(f"克隆 {REPO_URL}（{BRANCH} 分支）…")
        CLONED.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--recursive", "--branch", BRANCH, REPO_URL, str(CLONED)])
    return CLONED


def download_node(log=print) -> str:
    """下载官方 Node.js 到 ~/.openpaper/node, 返回 node 路径。"""
    url = node_download_url(NODE_VERSION, platform.system(), platform.machine())
    target = NODE_HOME / Path(url).name.removesuffix(".tar.xz")
    node = target / "bin" / "node"
    if node.is_file():
        return str(node)
    log(f"下载 Node.js {NODE_VERSION} …")
    NODE_HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=NODE_HOME) as tmp:
        archive = Path(tmp) / "node.tar.xz"
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as resp, open(archive, "wb") as out:
            shutil.copyfileobj(resp, out)
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")
        os.replace(Path(tmp) / target.name, target)
    return str(node)


def install(config: Config, log=print) -> str:
    """取源码 → 找或下载 Node 26.9+ → npm install(编译 TCP/IP 栈), 返回启动命令。"""
    if not shutil.which("git"):
        raise OpenEnlinkMissing("需要 git")
    source = fetch_source(log)
    node = find_node(node_candidates(source)) or download_node(log)
    npm = Path(node).with_name("npm")
    env = {**os.environ, "PATH": f"{Path(node).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    log("npm install（首次会下载 wasi-sdk 并编译 TCP/IP 栈, 需几分钟）…")
    _run([str(npm), "install", "--omit=dev", "--no-audit", "--no-fund"], cwd=source, env=env)
    if not is_installed(source):
        raise OpenEnlinkMissing(f"npm install 后仍缺 {WASM_RELPATH}, 见上方输出")
    return command_for(node, source)
