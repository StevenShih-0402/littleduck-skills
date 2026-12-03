# .claude/skills/ops-gateway/lib/ldops_gateway/config.py
# 讀取並驗證專案 ops/<角色>.toml；設定只放「去哪裡、能做什麼」，任何不合規的欄位都讓整份設定失效（fail closed）。
import ipaddress
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROLES = ("host-ops", "service-ops")

_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# ssh 只接受 ~/.ssh/config 的 Host 別名：不含 @、/、空白，不以 - 開頭（避免被當成 ssh 選項）
_SSH_ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ConfigError(Exception):
    """設定檔有誤；訊息需點名出錯的欄位。"""


class ConfigNotFound(ConfigError):
    """設定檔不存在，代表該角色未啟用。"""


@dataclass(frozen=True)
class HetznerConfig:
    server: str
    token_env: str
    snapshot_before_l2: bool = False


@dataclass(frozen=True)
class SecretsConfig:
    """秘密值的來源；本版本只支援 repo 外的目錄（source = "dir"），每台主機一份 <path>/<主機>.env。"""

    source: str
    path: Path

    def env_file_for(self, host: str) -> Path:
        return self.path / f"{host}.env"


@dataclass(frozen=True)
class HostConfig:
    name: str
    enabled: bool
    ssh: str = ""
    app_dir: str = ""
    compose_file: str = ""
    env_file: str = ""
    env_template: str = ""
    health: tuple[str, ...] = ()
    read_paths: tuple[str, ...] = ()
    deny_paths: tuple[str, ...] = ()
    hetzner: HetznerConfig | None = None


@dataclass(frozen=True)
class RoleConfig:
    role: str
    enabled: bool
    project: str
    path: Path
    hosts: tuple[HostConfig, ...] = ()
    services: dict[str, bool] = field(default_factory=dict)
    extra_l2: tuple[str, ...] = ()
    approval_ttl_minutes: int = 30
    secrets: SecretsConfig | None = None

    def enabled_hosts(self) -> list[HostConfig]:
        return [h for h in self.hosts if h.enabled]

    def get_host(self, name: str) -> HostConfig | None:
        return next((h for h in self.hosts if h.name == name), None)

    def target_states(self) -> dict[str, bool]:
        """角色底下每個目標（主機或服務）是否啟用。"""
        if self.role == "host-ops":
            return {h.name: h.enabled for h in self.hosts}
        return dict(self.services)


def config_path(project_dir: Path, role: str) -> Path:
    return Path(project_dir) / "ops" / f"{role}.toml"


def load_role_config(project_dir: Path, role: str) -> RoleConfig:
    """載入角色設定；檔案不存在丟 ConfigNotFound，內容有誤丟 ConfigError。"""
    if role not in ROLES:
        raise ConfigError(f"未知角色「{role}」，應為 {'、'.join(ROLES)}")
    path = config_path(project_dir, role)
    if not path.is_file():
        raise ConfigNotFound(f"找不到 {path.relative_to(project_dir)}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path.name} 不是合法的 TOML：{exc}") from exc
    return _RoleConfigParser(role, path, data).parse()


class _RoleConfigParser:
    """把 TOML 字典轉成 RoleConfig，並逐欄驗證。"""

    def __init__(self, role: str, path: Path, data: dict):
        self._role = role
        self._path = path
        self._data = data

    def parse(self) -> RoleConfig:
        enabled = self._bool(self._data, "enabled", "enabled")
        project = self._data.get("project", "")
        if not isinstance(project, str) or not _PROJECT_RE.match(project):
            raise ConfigError("project 必須是小寫英數與連字號（例：myapp）")
        policy = self._data.get("policy", {})
        extra_l2 = self._str_list(policy, "extra_l2", "policy.extra_l2")
        ttl = self._data.get("approval_ttl_minutes", 30)
        if not isinstance(ttl, int) or ttl <= 0:
            raise ConfigError("approval_ttl_minutes 必須是正整數")
        hosts = tuple(self._parse_host(name, raw) for name, raw in self._table(self._data, "hosts", "hosts").items())
        services = {
            name: self._bool(raw, "enabled", f"services.{name}.enabled")
            for name, raw in self._table(self._data, "services", "services").items()
        }
        return RoleConfig(
            role=self._role,
            enabled=enabled,
            project=project,
            path=self._path,
            hosts=hosts,
            services=services,
            extra_l2=tuple(extra_l2),
            approval_ttl_minutes=ttl,
            secrets=self._parse_secrets(self._data.get("secrets")),
        )

    def _parse_secrets(self, raw) -> SecretsConfig | None:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise ConfigError("secrets 必須是表格")
        source = self._str(raw, "source", "secrets.source")
        if source != "dir":
            raise ConfigError('secrets.source 只支援 "dir"（repo 外的目錄）')
        path = self._str(raw, "path", "secrets.path")
        if not path:
            raise ConfigError("secrets.path 必填（repo 外的目錄）")
        return SecretsConfig(source=source, path=Path(os.path.expanduser(path)))

    def _parse_host(self, name: str, raw) -> HostConfig:
        key = f"hosts.{name}"
        if not isinstance(raw, dict):
            raise ConfigError(f"{key} 必須是表格")
        enabled = self._bool(raw, "enabled", f"{key}.enabled")
        if not enabled:
            # 停用的主機不驗證其餘欄位，也不會被使用
            return HostConfig(name=name, enabled=False)
        ssh = raw.get("ssh")
        if not isinstance(ssh, str) or not ssh:
            raise ConfigError(f"{key}.ssh 必填（~/.ssh/config 的 Host 別名）")
        if not _SSH_ALIAS_RE.match(ssh) or _is_ip(ssh):
            raise ConfigError(f"{key}.ssh 只能寫 ~/.ssh/config 的 Host 別名，不能寫帳號、IP 或路徑：{ssh}")
        app_dir = raw.get("app_dir")
        if not isinstance(app_dir, str) or not app_dir.startswith("/"):
            raise ConfigError(f"{key}.app_dir 必填，且必須是絕對路徑")
        return HostConfig(
            name=name,
            enabled=True,
            ssh=ssh,
            app_dir=app_dir.rstrip("/") or "/",
            compose_file=self._str(raw, "compose_file", f"{key}.compose_file"),
            env_file=self._str(raw, "env_file", f"{key}.env_file"),
            env_template=self._str(raw, "env_template", f"{key}.env_template"),
            health=tuple(self._str_list(raw, "health", f"{key}.health")),
            read_paths=tuple(self._str_list(raw, "read_paths", f"{key}.read_paths")),
            deny_paths=tuple(self._str_list(raw, "deny_paths", f"{key}.deny_paths")),
            hetzner=self._parse_hetzner(raw.get("hetzner"), f"{key}.hetzner"),
        )

    def _parse_hetzner(self, raw, key: str) -> HetznerConfig | None:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise ConfigError(f"{key} 必須是表格")
        server = self._str(raw, "server", f"{key}.server")
        token_env = self._str(raw, "token_env", f"{key}.token_env")
        if not server or not token_env:
            raise ConfigError(f"{key} 需要 server 與 token_env")
        if not re.match(r"^[A-Z_][A-Z0-9_]*$", token_env):
            raise ConfigError(f"{key}.token_env 只能寫環境變數名稱")
        snapshot = raw.get("snapshot_before_l2", False)
        if not isinstance(snapshot, bool):
            raise ConfigError(f"{key}.snapshot_before_l2 必須是 true 或 false")
        return HetznerConfig(server=server, token_env=token_env, snapshot_before_l2=snapshot)

    @staticmethod
    def _bool(raw: dict, name: str, key: str) -> bool:
        value = raw.get(name, False)
        if not isinstance(value, bool):
            raise ConfigError(f"{key} 必須是 true 或 false")
        return value

    @staticmethod
    def _str(raw: dict, name: str, key: str) -> str:
        value = raw.get(name, "")
        if not isinstance(value, str):
            raise ConfigError(f"{key} 必須是字串")
        return value

    @staticmethod
    def _str_list(raw: dict, name: str, key: str) -> list[str]:
        value = raw.get(name, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{key} 必須是字串陣列")
        return value

    @staticmethod
    def _table(raw: dict, name: str, key: str) -> dict:
        value = raw.get(name, {})
        if not isinstance(value, dict):
            raise ConfigError(f"{key} 必須是表格")
        return value


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True
