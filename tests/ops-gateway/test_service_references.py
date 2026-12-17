# tests/ops-gateway/test_service_references.py
# service-ops skill 與 references 的範例計畫：每一份都要能被網關收件（避免文件與收件規則脫節），且秘密只以 stdin_secret 引用。
import re
import textwrap

import pytest

from conftest import REPO_DIR
from ldops_gateway.config import load_role_config
from ldops_gateway.plans import PlanValidator

SKILL_DIR = REPO_DIR / ".claude" / "skills" / "service-ops"

SERVICE_OPS = """
enabled = true
project = "myapp"

[services.github]
enabled = true
repo = "acme/myapp"
packages = ["acme/myapp"]

[services.gitlab]
enabled = true
repo = "acme/group/myapp"

[services.cloudflare]
enabled = true
zone = "example.com"
token_env = "CF_TOKEN"

[services.woodpecker]
enabled = true
repo = "acme/myapp"

[services.jenkins]
enabled = true
url = "https://ci.example.com"
jobs = ["mygo-production"]
user_env = "JENKINS_USER"
token_env = "JENKINS_TOKEN"

[services.r2]
enabled = true
bucket = "site-backup"
account_id = "0123456789abcdef0123456789abcdef"
access_key_env = "R2_ACCESS_KEY_ID"
secret_key_env = "R2_SECRET_ACCESS_KEY"
"""


def example_plans():
    for path in [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]:
        blocks = re.findall(r"```toml\n(.*?)```", path.read_text(encoding="utf-8"), re.DOTALL)
        for index, block in enumerate(blocks):
            if "[[steps]]" in block:
                yield pytest.param(block, id=f"{path.stem}-{index}")


@pytest.fixture
def validator(project, tmp_path, write_config):
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "services.env").write_text("DEPLOY_KEY=x\n")
    write_config(SERVICE_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n', role="service-ops")
    return PlanValidator(load_role_config(project, "service-ops"), project)


def test_every_reference_has_an_example():
    # Arrange / Act
    ids = {param.id.split("-")[0] for param in example_plans()}
    # Assert
    assert {"SKILL", "github", "gitlab", "woodpecker", "cloudflare", "jenkins", "r2"} <= ids


@pytest.mark.parametrize("block", list(example_plans()))
def test_example_plan_is_accepted(validator, block):
    # Act
    plan = validator.build("p-1", textwrap.dedent(block))
    # Assert
    assert any(step.needs_approval for step in plan.steps)
    assert all(step.target in {"github", "gitlab", "cloudflare", "woodpecker", "jenkins", "r2"} for step in plan.steps)
