# .claude/skills/ops-gateway/lib/ldops_gateway/commands/doctor.py
# ldops doctor：只檢查已啟用角色與目標需要的條件（Python 版本、CLI、環境變數名稱、SSH 連線、秘密目錄、權限模式與核准提示），一項一行。
import json
import os
import shutil
import sys

from ..config import ROLES, ConfigError, ConfigNotFound, RoleConfig, load_role_config
from ..runners import SshRunner
from ..tiers import Tier
from .base import Command


class DoctorCommand(Command):
    name = "doctor"

    def run(self, args: list[str]) -> int:
        self._failed = False
        self._host_ops_enabled = False
        self._check(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}（需要 3.11 以上）")
        for role in ROLES:
            self._check_role(role)
        settings = self._load_settings()
        self._warn_bypass_permissions(settings)
        if self._host_ops_enabled:
            self._warn_missing_approve_prompt(settings)
        return 1 if self._failed else 0

    def _check_role(self, role: str) -> None:
        try:
            config = load_role_config(self.ctx.project_dir, role)
        except ConfigNotFound:
            self.print(f"· {role}：未啟用（沒有 ops/{role}.toml），略過")
            return
        except ConfigError as exc:
            self._check(False, f"{role} 設定有誤：{exc}")
            return
        if not config.enabled:
            self.print(f"· {role}：未啟用（enabled = false），略過")
            return
        self.print(f"· {role}：已啟用（專案 {config.project}）")
        if role == "host-ops":
            self._host_ops_enabled = True
            for host in config.enabled_hosts():
                self._check_host(config, host)
            self._check_secrets(config)
        else:
            self.print("  · 外部服務的檢查會在之後的版本提供")

    def _check_host(self, config: RoleConfig, host) -> None:
        has_ssh = shutil.which("ssh") is not None
        self._check(has_ssh, f"{host.name}：找得到 ssh 指令")
        if has_ssh:
            argv = ["true"]
            result = SshRunner(host.ssh, host.app_dir, timeout=20, connect_timeout=5).run(argv)
            self.ctx.audit(
                config,
                subcommand="doctor",
                target=host.name,
                argv=argv,
                tier=Tier.L0.label,
                decision="executed",
                exit_code=result.exit_code,
                duration_ms=result.duration_ms,
                raw_output=result.output,
            )
            self._check(
                result.exit_code == 0,
                f"{host.name}：SSH 別名 {host.ssh} 能以 BatchMode 連線，且 app_dir {host.app_dir} 存在",
            )
        if host.hetzner:
            self._check(shutil.which("hcloud") is not None, f"{host.name}：找得到 hcloud 指令")
            token_set = bool(os.environ.get(host.hetzner.token_env))
            state = "已設定" if token_set else "未設定"
            self._check(token_set, f"{host.name}：環境變數 {host.hetzner.token_env} {state}")

    def _check_secrets(self, config: RoleConfig) -> None:
        """秘密目錄必須在 repo 外且存在；各主機的 <主機>.env 權限寬於 600 時警告（只看權限，不讀內容）。"""
        secrets = config.secrets
        if secrets is None:
            self.print("· 未設定 [secrets]：env-push 步驟無法使用")
            return
        outside = not secrets.path.resolve().is_relative_to(self.ctx.project_dir.resolve())
        self._check(outside, f"秘密目錄 {secrets.path} 位於 repo 外")
        if not outside:
            return
        self._check(secrets.path.is_dir(), f"秘密目錄 {secrets.path} 存在")
        for host in config.enabled_hosts():
            path = secrets.env_file_for(host.name)
            if not path.is_file():
                self.print(f"· {host.name}：尚未建立 {path}（env-push 需要）")
            elif path.stat().st_mode & 0o077:
                self.print(f"! 警告：{path} 的權限寬於 600，建議 chmod 600")

    def _load_settings(self) -> dict[str, dict]:
        settings = {}
        for name in ("settings.json", "settings.local.json"):
            path = self.ctx.project_dir / ".claude" / name
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                settings[name] = data
        return settings

    def _warn_bypass_permissions(self, settings: dict[str, dict]) -> None:
        for name, data in settings.items():
            mode = (data.get("permissions") or {}).get("defaultMode")
            if mode == "bypassPermissions":
                self.print(
                    f"! 警告：.claude/{name} 設定 defaultMode = bypassPermissions，"
                    "ldops approve 的原生權限提示不會出現；啟用維運 Agent 的專案不要使用這個模式"
                )

    def _warn_missing_approve_prompt(self, settings: dict[str, dict]) -> None:
        for data in settings.values():
            ask = (data.get("permissions") or {}).get("ask") or []
            if any(isinstance(rule, str) and "ldops" in rule and "approve" in rule for rule in ask):
                return
        self.print(
            "! 警告：.claude/settings.json 的 permissions.ask 沒有 ldops approve 規則，"
            "核准時不會跳出 Claude Code 的原生權限提示；請合併 kit 的 settings.json 範例（見 docs/ops-agents.md）"
        )

    def _check(self, ok: bool, text: str) -> None:
        self.print(f"{'✓' if ok else '✗'} {text}")
        if not ok:
            self._failed = True
