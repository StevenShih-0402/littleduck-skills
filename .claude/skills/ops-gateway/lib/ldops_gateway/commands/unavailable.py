# .claude/skills/ops-gateway/lib/ldops_gateway/commands/unavailable.py
# 之後版本才提供的子指令（外部服務的 secret check）：先佔住名稱，明確回報尚未提供，避免被誤當成可用。
from .base import Command, CommandError


class UnavailableCommand(Command):
    def __init__(self, ctx, name: str, phase: str):
        super().__init__(ctx)
        self.name = name
        self._phase = phase

    def run(self, args: list[str]) -> int:
        raise CommandError(f"ldops {self.name}：本版本尚未提供（{self._phase}）", code=2)
