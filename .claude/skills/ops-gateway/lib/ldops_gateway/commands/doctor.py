# .claude/skills/ops-gateway/lib/ldops_gateway/commands/doctor.py
# ldops doctor：只檢查已啟用角色與目標需要的條件（Python 版本、主機的 SSH／hcloud、服務的 CLI 與 token 變數、秘密目錄與 services.env 格式、權限模式、核准提示與秘密防護），一項一行。
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..config import ROLES, ConfigError, ConfigNotFound, RoleConfig, load_role_config
from ..runners import SshRunner
from ..secret_store import SecretStore, SecretStoreError
from ..services import SERVICE_PROGRAMS
from ..tiers import Tier
from .base import Command

GUARD_HOOK = "guard-secrets.sh"
PROTECTED_DENY_RULES = ("Read(~/.ssh/**)", "Read(~/.config/littleduck/secrets/**)")


class DoctorCommand(Command):
    name = "doctor"

    def run(self, args: list[str]) -> int:
        self._failed = False
        self._approval_role_enabled = False
        self._check(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}（需要 3.11 以上）")
        for role in ROLES:
            self._check_role(role)
        settings = self._load_settings()
        self._warn_bypass_permissions(settings)
        if self._approval_role_enabled:
            self._warn_missing_approve_prompt(settings)
            self._warn_missing_secret_guard(settings)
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
        self._approval_role_enabled = True
        if role == "host-ops":
            for host in config.enabled_hosts():
                self._check_host(config, host)
            self._check_secrets(
                config, [config.secrets.env_file_for(h.name) for h in config.enabled_hosts()] if config.secrets else []
            )
        else:
            for service in config.enabled_services():
                self._check_service(service)
            self._check_secrets(config, [config.secrets.services_file] if config.secrets else [])

    def _check_service(self, service) -> None:
        program = SERVICE_PROGRAMS.get(service.name)
        if program:
            path = shutil.which(program)
            version = _version(path) if path else ""
            suffix = f"（{version}）" if version else ""
            self._check(path is not None, f"{service.name}：找得到 {program}{suffix}")
        else:
            self.print(f"✓ {service.name}：使用網關內建的 API client，不需要外部 CLI")
        if service.token_env:
            token_set = bool(os.environ.get(service.token_env))
            state = "已設定" if token_set else "未設定"
            self._check(token_set, f"{service.name}：環境變數 {service.token_env} {state}")

    def _check_host(self, config: RoleConfig, host) -> None:
        has_ssh = shutil.which("ssh") is not None
        self._check(has_ssh, f"{host.name}：找得到 ssh 指令")
        if has_ssh:
            self._warn_key_without_passphrase(host)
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

    def _check_secrets(self, config: RoleConfig, files) -> None:
        """秘密目錄必須在 repo 外且存在；秘密檔（主機的 <主機>.env、服務的 services.env）權限寬於 600 時警告；
        services.env 另外檢查能否完整解析（只印名稱數量與行號，不印任何值）。"""
        secrets = config.secrets
        if secrets is None:
            usage = "env-push" if config.role == "host-ops" else "stdin_secret 與 secret check"
            self.print(f"· 未設定 [secrets]：{usage} 無法使用")
            return
        outside = not secrets.path.resolve().is_relative_to(self.ctx.project_dir.resolve())
        self._check(outside, f"秘密目錄 {secrets.path} 位於 repo 外")
        if not outside:
            return
        self._check(secrets.path.is_dir(), f"秘密目錄 {secrets.path} 存在")
        protected = Path(os.path.expanduser("~/.config/littleduck/secrets")).resolve()
        if not secrets.path.resolve().is_relative_to(protected):
            self.print(
                f"! 警告：秘密目錄 {secrets.path} 不在 ~/.config/littleduck/secrets/ 底下，"
                "kit 預設的 permissions.deny 與秘密防護 hook 保護不到它；"
                f"請搬到該目錄下，或自行把 Read({secrets.path}/**) 加進 permissions.deny"
            )
        for path in files:
            if not path.is_file():
                self.print(f"· 尚未建立 {path}")
            else:
                if path.stat().st_mode & 0o077:
                    self.print(f"! 警告：{path} 的權限寬於 600，建議 chmod 600")
                if config.role != "host-ops":
                    self._check_services_env(path)

    def _check_services_env(self, path) -> None:
        try:
            count = len(SecretStore(path).names())
        except SecretStoreError as exc:
            self._check(False, str(exc))
            return
        self._check(True, f"{path.name} 格式正確（{count} 個名稱）")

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

    def _warn_missing_secret_guard(self, settings: dict[str, dict]) -> None:
        """settings 沒有註冊秘密防護 hook（Bash 與 Read 都要有）或缺 deny 規則時警告：Agent 仍能讀金鑰、直接 ssh。"""
        covered: set[str] = set()
        deny: set[str] = set()
        for data in settings.values():
            deny.update(r for r in (data.get("permissions") or {}).get("deny") or [] if isinstance(r, str))
            for group in (data.get("hooks") or {}).get("PreToolUse") or []:
                if not isinstance(group, dict):
                    continue
                commands = [h.get("command") or "" for h in group.get("hooks") or [] if isinstance(h, dict)]
                if any(GUARD_HOOK in c for c in commands):
                    covered.update((group.get("matcher") or "").split("|"))
        missing_hook = not {"Bash", "Read"} <= covered
        missing_deny = [r for r in PROTECTED_DENY_RULES if r not in deny]
        if missing_hook or missing_deny:
            detail = f"{GUARD_HOOK} 未註冊為 Bash 與 Read 的 PreToolUse hook" if missing_hook else ""
            if missing_deny:
                detail += ("；" if detail else "") + "permissions.deny 缺少 " + "、".join(missing_deny)
            self.print(
                f"! 警告：.claude/settings.json 沒有完整的秘密防護（{detail}），"
                "Agent 能讀 ~/.ssh/ 並直接執行 ssh；請重跑 install.sh agent-team-ops 合併 kit 規則（見 docs/ops-agents.md）"
            )

    def _warn_key_without_passphrase(self, host) -> None:
        """SSH 別名解析出的金鑰檔若能以空 passphrase 讀取就警告；只看結束碼，不印任何金鑰內容。"""
        if shutil.which("ssh-keygen") is None:
            return
        for key in _identity_files(host.ssh):
            try:
                completed = subprocess.run(
                    ["ssh-keygen", "-y", "-P", "", "-f", str(key)],
                    capture_output=True,
                    timeout=10,
                    check=False,
                    stdin=subprocess.DEVNULL,
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if completed.returncode == 0:
                self.print(
                    f"! 警告：{host.name}：金鑰 {key} 沒有設定 passphrase，讀得到這個檔案就能登入主機；"
                    "建議 ssh-keygen -p 加上 passphrase，再以 ssh-add 交給 ssh-agent（見 docs/ops-agents.md 第 7 節）"
                )

    def _check(self, ok: bool, text: str) -> None:
        self.print(f"{'✓' if ok else '✗'} {text}")
        if not ok:
            self._failed = True


def _version(path: str) -> str:
    """CLI 版本的第一行（references 依版本撰寫）；取不到就回傳空字串。"""
    try:
        completed = subprocess.run(
            [path, "--version"], capture_output=True, text=True, timeout=10, check=False, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    lines = (completed.stdout or completed.stderr).strip().splitlines()
    return lines[0] if lines else ""


def _identity_files(alias: str) -> list[Path]:
    """`ssh -G <alias>` 解析出且實際存在的 identityfile。"""
    try:
        completed = subprocess.run(
            ["ssh", "-G", alias], capture_output=True, text=True, timeout=10, check=False, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    files = []
    for line in completed.stdout.splitlines():
        key, _, value = line.partition(" ")
        if key.lower() == "identityfile" and value:
            path = Path(os.path.expanduser(value.strip()))
            if path.is_file() and path not in files:
                files.append(path)
    return files
