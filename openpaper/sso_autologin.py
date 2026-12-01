"""学校统一认证(CAS)无头自动登录。

账号密码存于系统钥匙环(Linux 优先 secret-tool/libsecret 并回退 keyring,
Windows 凭据管理器与 macOS 钥匙串使用 keyring), 不写入任何明文文件或日志。
WebVPN 会话/统一认证票据过期时自动填表登录, 免去人工; 每次登录流程只尝试一次,
失败(密码错误/出现验证码)即回报 needs_login, 避免反复尝试导致账号被锁。
"""

import logging
import shutil
import subprocess
import sys

logger = logging.getLogger(__name__)

SECRET_TOOL = "secret-tool"
SERVICE = "openpaper"
LEGACY_SERVICE = "vpnsci"  # 改名前保存的账号, 读不到新条目时回退并迁移
SECRET_TOOL_TIMEOUT_S = 15
USERNAME_SELECTOR = "input[name=username]:visible, input[type=text]:visible"
PASSWORD_SELECTOR = "input[type=password]:visible"
SUBMIT_SELECTOR = "button:has-text('登录'):visible, input[type=submit]:visible, button[type=submit]:visible"


def _secret_cmd(args: list[str], stdin: str | None = None) -> str | None:
    if not shutil.which(SECRET_TOOL):
        return None
    try:
        r = subprocess.run([SECRET_TOOL, *args], input=stdin, capture_output=True,
                           text=True, timeout=SECRET_TOOL_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.warning("secret-tool failed: %s", type(e).__name__)
        return None
    return r.stdout if r.returncode == 0 else None


def _attrs(school: str, kind: str, service: str = SERVICE) -> list[str]:
    return ["service", service, "school", school, "kind", kind]


def _secret_save(school: str, username: str, password: str) -> bool:
    for kind, value in (("username", username), ("password", password)):
        out = _secret_cmd(["store", f"--label=openpaper {school} {kind}", *_attrs(school, kind)], stdin=value)
        if out is None:
            return False
    return True


def _secret_load(school: str) -> tuple[str, str] | None:
    creds = _lookup(school, SERVICE)
    if creds is None:
        creds = _lookup(school, LEGACY_SERVICE)
        if creds is not None:
            _secret_save(school, *creds)  # 迁移到新 service 名, 旧条目保留
    return creds


def _import_keyring():
    try:
        import keyring
        return keyring
    except ImportError:
        logger.warning("keyring package is not installed")
        return None


def _keyring_service(school: str, service: str = SERVICE) -> str:
    return f"{service}:{school}"


def _keyring_save(school: str, username: str, password: str) -> bool:
    kr = _import_keyring()
    if kr is None:
        return False
    svc = _keyring_service(school, SERVICE)
    try:
        kr.set_password(svc, "username", username)
        kr.set_password(svc, "password", password)
    except Exception as e:
        logger.warning("keyring save failed: %s", type(e).__name__)
        return False
    return True


def _keyring_lookup(school: str, service: str) -> tuple[str, str] | None:
    kr = _import_keyring()
    if kr is None:
        return None
    svc = _keyring_service(school, service)
    try:
        user = kr.get_password(svc, "username")
        pw = kr.get_password(svc, "password")
    except Exception as e:
        logger.warning("keyring lookup failed: %s", type(e).__name__)
        return None
    if not user or not pw:
        return None
    return user, pw


def _keyring_load(school: str) -> tuple[str, str] | None:
    creds = _keyring_lookup(school, SERVICE)
    if creds is None:
        creds = _keyring_lookup(school, LEGACY_SERVICE)
        if creds is not None:
            _keyring_save(school, *creds)  # 迁移到新 service 名, 旧条目保留
    return creds


def save_credentials(school: str, username: str, password: str) -> bool:
    """存入钥匙环; 成功返回 True。"""
    if not school:
        return False
    if sys.platform.startswith("linux"):
        if _secret_save(school, username, password):
            return True
        if not shutil.which(SECRET_TOOL):
            return _keyring_save(school, username, password)
        return False
    return _keyring_save(school, username, password)


def load_credentials(school: str) -> tuple[str, str] | None:
    """从钥匙环读取 (username, password); 未保存或钥匙环不可用时返回 None。"""
    if not school:
        return None
    if sys.platform.startswith("linux"):
        creds = _secret_load(school)
        if creds is not None:
            return creds
        if not shutil.which(SECRET_TOOL):
            return _keyring_load(school)
        return None
    return _keyring_load(school)


def _lookup(school: str, service: str) -> tuple[str, str] | None:
    user = _secret_cmd(["lookup", *_attrs(school, "username", service)])
    pw = _secret_cmd(["lookup", *_attrs(school, "password", service)])
    if not user or not pw:
        return None
    return user.rstrip("\n"), pw.rstrip("\n")


def has_password_form(page) -> bool:
    try:
        return page.locator(PASSWORD_SELECTOR).count() > 0
    except Exception:
        return False


def fill_cas_form(page, username: str, password: str) -> bool:
    """填写当前页的统一认证表单并提交; 页面上没有表单时返回 False。"""
    if not has_password_form(page):
        return False
    try:
        page.locator(USERNAME_SELECTOR).first.fill(username)
        page.locator(PASSWORD_SELECTOR).first.fill(password)
        page.locator(SUBMIT_SELECTOR).first.click()
    except Exception as e:
        logger.warning("CAS auto-login form fill failed: %s", type(e).__name__)
        return False
    logger.info("Submitted CAS login form for stored user")
    return True
