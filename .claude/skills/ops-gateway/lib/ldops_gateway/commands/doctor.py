# .claude/skills/ops-gateway/lib/ldops_gateway/commands/doctor.py
# ldops doctor：只檢查已啟用角色與目標需要的條件（Python 版本、CLI、環境變數名稱、SSH 連線、權限模式），一項一行。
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
        self._check(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}（需要 3.11 以上）")
        for role in ROLES:
            self._check_role(role)
        self._warn_bypass_permissions()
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
            for host in config.enabled_hosts():
                self._check_host(config, host)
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

    def _warn_bypass_permissions(self) -> None:
        for name in ("settings.json", "settings.local.json"):
            path = self.ctx.project_dir / ".claude" / name
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            mode = (data.get("permissions") or {}).get("defaultMode") if isinstance(data, dict) else None
            if mode == "bypassPermissions":
                self.print(
                    f"! 警告：.claude/{name} 設定 defaultMode = bypassPermissions，"
                    "之後的維運核准提示不會出現；啟用維運 Agent 的專案不要使用這個模式"
                )

    def _check(self, ok: bool, text: str) -> None:
        self.print(f"{'✓' if ok else '✗'} {text}")
        if not ok:
            self._failed = True
