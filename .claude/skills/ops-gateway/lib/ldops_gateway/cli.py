# .claude/skills/ops-gateway/lib/ldops_gateway/cli.py
# ldops 進入點：解析專案根目錄，依子指令（一或兩個字）分派給對應的 Command，錯誤一律印到 stderr 並回傳結束碼。
import os
import sys
from pathlib import Path

from .commands.audit_cmd import AuditCommand
from .commands.base import CommandError, GatewayContext
from .commands.doctor import DoctorCommand
from .commands.env_check import EnvCheckCommand
from .commands.read import ReadCommand
from .commands.status import StatusCommand
from .commands.unavailable import UnavailableCommand

USAGE = """用法：ldops <子指令> …
  status <host-ops|service-ops> [--check]   回報是否啟用與可用目標
  doctor                                    檢查已啟用目標需要的工具與連線
  read <主機> -- <指令…>                     執行 L0 唯讀指令（輸出已遮罩）
  env check <主機>                           比對環境變數名稱（不顯示值）
  audit [--role R] [--limit N]               查看稽核紀錄
以下子指令本版本尚未提供：plan、approve、run、put、env push、secret check"""

_PHASE_APPROVAL = "核准流程，之後的版本提供"
_PHASE_SERVICES = "外部服務操作，之後的版本提供"


def project_dir() -> Path:
    """專案根目錄：LDOPS_PROJECT_DIR（測試用）→ CLAUDE_PROJECT_DIR → 由本檔位置推回。"""
    for name in ("LDOPS_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        value = os.environ.get(name)
        if value:
            return Path(value)
    # <專案>/.claude/skills/ops-gateway/lib/ldops_gateway/cli.py
    return Path(__file__).resolve().parents[5]


def _resolve(ctx: GatewayContext, argv: list[str]):
    """回傳 (Command, 剩餘參數)；先比對兩個字的子指令。"""
    two_word = {
        ("env", "check"): lambda: EnvCheckCommand(ctx),
        ("env", "push"): lambda: UnavailableCommand(ctx, "env push", _PHASE_APPROVAL),
        ("secret", "check"): lambda: UnavailableCommand(ctx, "secret check", _PHASE_SERVICES),
        ("plan", "show"): lambda: UnavailableCommand(ctx, "plan show", _PHASE_APPROVAL),
        ("plan", "save"): lambda: UnavailableCommand(ctx, "plan save", _PHASE_APPROVAL),
    }
    one_word = {
        "status": lambda: StatusCommand(ctx),
        "doctor": lambda: DoctorCommand(ctx),
        "read": lambda: ReadCommand(ctx),
        "audit": lambda: AuditCommand(ctx),
        "approve": lambda: UnavailableCommand(ctx, "approve", _PHASE_APPROVAL),
        "run": lambda: UnavailableCommand(ctx, "run", _PHASE_APPROVAL),
        "put": lambda: UnavailableCommand(ctx, "put", _PHASE_APPROVAL),
    }
    if len(argv) >= 2 and (argv[0], argv[1]) in two_word:
        return two_word[(argv[0], argv[1])](), argv[2:]
    if argv and argv[0] in one_word:
        return one_word[argv[0]](), argv[1:]
    return None, argv


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ctx = GatewayContext(project_dir=project_dir(), stdout=sys.stdout, stderr=sys.stderr)
    command, rest = _resolve(ctx, argv)
    if command is None:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        return command.run(rest)
    except CommandError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code
