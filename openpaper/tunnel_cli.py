"""`openpaper tunnel install|up|down|status|run` 子命令。"""

import json

import typer

from . import openenlink, tunnel_service
from .config import Config

tunnel_app = typer.Typer(help="易安联隧道(openenlink)管理: 学校 IP + 本地 TLS 指纹直连出版商。",
                         no_args_is_help=True)


def _config_with_command() -> Config:
    """config.json 没写 tunnel_command 时, 自动用子模块/已安装的 openenlink。"""
    config = Config.load()
    try:
        config.tunnel_command = openenlink.resolve_command(config)
    except openenlink.OpenEnlinkMissing as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    return config


@tunnel_app.command("install")
def install():
    """安装 openenlink: 取子模块源码(或克隆 fork)、准备 Node.js 26.9+、编译 TCP/IP 栈。"""
    config = Config.load()
    try:
        command = openenlink.install(config, log=typer.echo)
    except (openenlink.OpenEnlinkMissing, OSError) as e:
        typer.echo(f"安装失败: {e}", err=True)
        raise typer.Exit(1) from e
    except Exception as e:  # subprocess.CalledProcessError / TimeoutExpired
        typer.echo(f"安装失败: {type(e).__name__}: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(f"openenlink 已就绪: {command}")
    if config.tunnel_command and config.tunnel_command != command:
        typer.echo("注意: config.json 里的 tunnel_command 优先; 想用刚安装的版本, 把它删掉即可。")
    if not config.tunnel_enabled:
        typer.echo("隧道尚未启用: 在 config.json 设置 \"tunnel_enabled\": true 后运行 `openpaper tunnel up`。")


@tunnel_app.command("up")
def up():
    """后台启动隧道监管进程(有 systemd 用户单元时交给 systemd)。"""
    _config_with_command()
    typer.echo(tunnel_service.start())


@tunnel_app.command("down")
def down():
    """停止隧道监管进程及 openenlink 子进程。"""
    typer.echo(tunnel_service.stop())


@tunnel_app.command("status")
def status():
    """显示监管状态并经代理做一次健康探测。"""
    info = tunnel_service.status(Config.load())
    typer.echo(json.dumps(info, ensure_ascii=False, indent=2))
    if not info["healthy"]:
        raise typer.Exit(3)


@tunnel_app.command("run")
def run():
    """前台运行监管循环(供 systemd / tunnel up 调用)。"""
    raise typer.Exit(tunnel_service.run_forever(_config_with_command()))
