# tests/ops-gateway/test_playbooks.py
# host-ops 的部署類 playbook：每份範例計畫都要能被網關收件（避免文件與收件規則脫節），首次佈署的步驟順序符合規格。
import re
import textwrap

import pytest

from conftest import BASIC_HOST_OPS, REPO_DIR
from ldops_gateway.config import load_role_config
from ldops_gateway.plans import PlanValidator
from ldops_gateway.tiers import Tier

PLAYBOOKS = REPO_DIR / ".claude" / "skills" / "host-ops" / "references"
SKILL = REPO_DIR / ".claude" / "skills" / "host-ops" / "SKILL.md"


def toml_blocks(path):
    return re.findall(r"```toml\n(.*?)```", path.read_text(encoding="utf-8"), re.DOTALL)


def example_plans():
    for path in [SKILL, *sorted(PLAYBOOKS.glob("*.md"))]:
        for index, block in enumerate(toml_blocks(path)):
            if "[[steps]]" in block:
                yield pytest.param(block, id=f"{path.stem}-{index}")


@pytest.fixture
def validator(project, tmp_path, write_config):
    """與範例相符的專案：repo 內有範例引用的檔案、repo 外有秘密檔、health 與範例一致。"""
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "production.env").write_text("SECRET_KEY=x\n")
    (project / "deploy").mkdir()
    for name in ("docker-compose.prod.yml", "nginx.conf"):
        (project / "deploy" / name).write_text("x\n")
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n')
    return PlanValidator(load_role_config(project, "host-ops"), project)


@pytest.mark.parametrize("block", list(example_plans()))
def test_example_plan_is_accepted(validator, block):
    # Act
    plan = validator.build("p-1", textwrap.dedent(block))
    # Assert：L2 都帶 diff／verify／rollback（收件已檢查），且至少一步需要核准
    assert any(step.needs_approval for step in plan.steps)


def test_first_deployment_plan_has_required_order(validator):
    # Arrange
    block = toml_blocks(PLAYBOOKS / "deploy-first.md")[0]
    # Act
    plan = validator.build("p-1", block)
    # Assert
    kinds = [(s.action, s.command[:1] or s.command) for s in plan.steps]
    assert kinds == [("exec", ["mkdir"]), ("put", []), ("env-push", []), ("exec", ["docker"])]
    assert plan.steps[-1].verify == ["curl", "-fsS", "http://127.0.0.1:8000/health"]
    assert all(s.raw.get("diff") for s in plan.steps if s.tier is Tier.L2)
