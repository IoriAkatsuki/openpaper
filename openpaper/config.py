"""Configuration management for openpaper."""

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_BASE_DIR = Path.home() / ".openpaper"
LEGACY_BASE_DIR = Path.home() / ".vpnsci"  # 改名前(vpnsci)的数据目录


def migrate_legacy_dir(new: Path = DEFAULT_BASE_DIR, old: Path = LEGACY_BASE_DIR) -> bool:
    """只有旧目录时整体改名为新目录, 并把 config.json 里指向旧目录的路径改写; 幂等。"""
    if new.exists() or not old.is_dir():
        return False
    old.rename(new)
    cfg = new / "config.json"
    if cfg.exists():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return True
        fixed = {k: v.replace(str(old), str(new)) if isinstance(v, str) else v for k, v in data.items()}
        cfg.write_text(json.dumps(fixed, indent=2), encoding="utf-8")
    logger.info("Migrated data dir %s -> %s", old, new)
    return True


try:  # 模块级常量(如隧道状态文件)依赖新目录, 导入时即迁移
    migrate_legacy_dir()
except OSError as e:
    logger.warning("Legacy data dir migration failed: %s", e)


@dataclass
class Config:
    """OpenPaper configuration."""

    school: str = ""  # School name (use 'openpaper schools' to list, or configure via MCP)
    webvpn_base_url: str = ""  # Auto-resolved from school if empty
    ezproxy_base_url: str = ""  # EZproxy URL prefix (e.g. http://eproxy.lib.hku.hk/login?url=)
    proxy_url: str = ""  # SOCKS5 proxy for EasyConnect (e.g. socks5://127.0.0.1:1080)
    email: str = ""  # Set via 'openpaper config-cmd --email your@email.com'
    elsevier_api_key: str = ""  # Elsevier Developer Portal API key
    elsevier_inst_token: str = ""  # Optional Elsevier institutional token
    flaresolverr_url: str = "http://127.0.0.1:8191/v1"  # FlareSolverr service URL
    output_dir: str = ""
    cache_dir: str = ""
    cookie_path: str = ""
    chrome_profile_dir: str = ""
    carsi_enabled: bool = False  # Enable CARSI/Shibboleth federated auth
    carsi_idp_name: str = ""  # University name for CARSI WAYF (e.g. "中国海洋大学")
    carsi_cookie_dir: str = ""  # Per-publisher CARSI cookies
    # 学校 Shibboleth IdP entityID; 设置后对 carsi_browser.SITES 中的出版商走 CARSI+无头浏览器
    carsi_idp_entity_id: str = ""  # e.g. https://idp.njupt.edu.cn/idp/shibboleth
    carsi_profile_dir: str = ""  # CARSI 无头浏览器持久化 profile
    # 易安联隧道(openenlink connect): 启用且健康时出版商流量经此代理, 不做 WebVPN URL 转换
    tunnel_enabled: bool = False
    tunnel_proxy_url: str = "socks5h://127.0.0.1:1088"
    tunnel_command: str = ""  # 启动 openenlink 的命令前缀, 如 "node .../src/cli.ts"(shlex 切分)
    request_delay_min: float = 2.0
    request_delay_max: float = 5.0

    def __post_init__(self):
        base = DEFAULT_BASE_DIR
        if not self.output_dir:
            self.output_dir = str(base / "papers")
        if not self.cache_dir:
            self.cache_dir = str(base / "cache")
        if not self.cookie_path:
            self.cookie_path = str(base / "cookies.json")
        if not self.chrome_profile_dir:
            self.chrome_profile_dir = str(base / "chrome-profile")
        if not self.carsi_cookie_dir:
            self.carsi_cookie_dir = str(base / "carsi_cookies")
        if not self.carsi_profile_dir:
            self.carsi_profile_dir = str(base / "carsi-profile")
        # Auto-resolve webvpn_base_url / ezproxy_base_url from school if not set
        if self.school and not self.webvpn_base_url and not self.ezproxy_base_url:
            try:
                from .schools import get_school
                entry = get_school(self.school)
                if entry.school_type == "ezproxy":
                    self.ezproxy_base_url = entry.host
                else:
                    self.webvpn_base_url = entry.host
            except ValueError:
                pass  # School not found; user must set manually

    def ensure_dirs(self):
        """Create all necessary directories."""
        for d in [self.output_dir, self.cache_dir, self.chrome_profile_dir, self.carsi_cookie_dir]:
            Path(d).mkdir(parents=True, exist_ok=True)
        Path(self.cookie_path).parent.mkdir(parents=True, exist_ok=True)

    def save(self, path: Path | None = None):
        """Save config to JSON file."""
        path = path or (DEFAULT_BASE_DIR / "config.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Load config from JSON file, falling back to defaults."""
        path = path or (DEFAULT_BASE_DIR / "config.json")
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            except (json.JSONDecodeError, TypeError) as e:
                logger.warning("Failed to load config from %s: %s. Using defaults.", path, e)
        return cls()
