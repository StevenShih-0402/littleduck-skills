# .claude/skills/ops-gateway/lib/ldops_gateway/commands/audit_cmd.py
# ldops audit [--role <角色>] [--limit N] [--run <plan-id>]：印出稽核紀錄（JSONL），最新的在最後；--run 只列某份計畫的紀錄。
import argparse
import json

from ..config import ROLES
from .base import Command, CommandError


class AuditCommand(Command):
    name = "audit"

    def run(self, args: list[str]) -> int:
        parser = argparse.ArgumentParser(prog="ldops audit", add_help=False, exit_on_error=False)
        parser.add_argument("--role", default="host-ops", choices=ROLES)
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--run", default=None)
        try:
            options = parser.parse_args(args)
        except (argparse.ArgumentError, SystemExit) as exc:
            raise CommandError("用法：ldops audit [--role <角色>] [--limit N] [--run <id>]", code=2) from exc
        config = self.ctx.load_enabled(options.role)
        records = [r for r in self.ctx.audit_log(config).read() if r.get("role") == options.role]
        if options.run:
            records = [r for r in records if r.get("plan_id") == options.run]
        for record in records[-options.limit :]:
            self.print(json.dumps(record, ensure_ascii=False))
        if not records:
            self.print("（沒有紀錄）")
        return 0
