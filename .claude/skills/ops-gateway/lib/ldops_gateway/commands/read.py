# .claude/skills/ops-gateway/lib/ldops_gateway/commands/read.py
# ldops read <主機> -- <argv…>：只執行分級為 L0 的指令；主機指令經 SSH，hcloud server describe 在本機執行，輸出遮罩後才回傳。
import os

from ..config import HostConfig, RoleConfig
from ..runners import LocalRunner, RunResult, SshRunner
from ..tiers import Tier, TierClassifier, with_compose_file
from .base import Command, CommandError

ROLE = "host-ops"
SUBCOMMAND = "read"


class ReadCommand(Command):
    name = SUBCOMMAND

    def run(self, args: list[str]) -> int:
        if len(args) < 3 or args[1] != "--":
            raise CommandError("用法：ldops read <主機> -- <指令與參數…>", code=2)
        target, argv = args[0], args[2:]
        config = self.ctx.load_enabled(ROLE)
        host = self.require_host(config, target, SUBCOMMAND, argv)
        classification = TierClassifier(host, config.extra_l2).classify(argv)
        if classification.tier is not Tier.L0:
            self._refuse(config, target, argv, classification.tier.label, classification.reason)
        if argv[0] == "hcloud":
            result, executed = self._run_hcloud(config, host, argv)
        else:
            executed = with_compose_file(argv, host.compose_file)
            result = SshRunner(host.ssh, host.app_dir).run(executed)
        self.ctx.stdout.write(self.ctx.masker.mask(result.output))
        self.ctx.audit(
            config,
            subcommand=SUBCOMMAND,
            target=target,
            argv=executed,
            tier=Tier.L0.label,
            decision="executed",
            exit_code=result.exit_code,
            duration_ms=result.duration_ms,
            raw_output=result.output,
        )
        return result.exit_code

    def _run_hcloud(self, config: RoleConfig, host: HostConfig, argv: list[str]) -> tuple[RunResult, list[str]]:
        hetzner = host.hetzner
        token = os.environ.get(hetzner.token_env, "")
        if not token:
            self._refuse(config, host.name, argv, Tier.L0.label, f"環境變數 {hetzner.token_env} 未設定", tiered=False)
        executed = ["hcloud", "server", "describe", hetzner.server]
        return LocalRunner().run(executed, extra_env={"HCLOUD_TOKEN": token}), executed

    def _refuse(self, config: RoleConfig, target: str, argv: list[str], tier: str, reason: str, tiered=True):
        self.ctx.audit(
            config, subcommand=SUBCOMMAND, target=target, argv=argv, tier=tier, decision="refused", reason=reason
        )
        if not tiered:
            raise CommandError(f"已拒絕：{reason}")
        if tier == Tier.FORBIDDEN.label:
            raise CommandError(f"已拒絕：分級為禁止（{reason}）。網關一律不執行，需要時請 user 手動操作。")
        raise CommandError(
            f"已拒絕：分級 {tier}（{reason}）。read 只執行 L0；L1／L2 請寫進計畫，"
            "由主對話 ldops plan save、經 user 核准後再以 ldops run 執行，不要換寫法重試。"
        )
