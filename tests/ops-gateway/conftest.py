# tests/ops-gateway/conftest.py
# ops-gateway 測試的共用 fixture：把網關的 lib/ 加進匯入路徑，並提供暫存專案與設定檔產生器。
import sys
import textwrap
from pathlib import Path

import pytest

REPO_DIR = Path(__file__).resolve().parents[2]
GATEWAY_DIR = REPO_DIR / ".claude" / "skills" / "ops-gateway"
sys.path.insert(0, str(GATEWAY_DIR / "lib"))

BASIC_HOST_OPS = """
enabled = true
project = "myapp"

[hosts.production]
enabled = true
ssh = "prod-app"
app_dir = "/srv/myapp"
compose_file = "docker-compose.prod.yml"
env_file = "/srv/myapp/.env"
env_template = "deploy/.env.example"
health = ["curl -fsS http://127.0.0.1:8000/health"]
read_paths = ["/srv/myapp", "/var/log/myapp"]
deny_paths = ["/srv/myapp/.env", "/etc/shadow", "~/.ssh"]

[hosts.production.hetzner]
server = "myapp-prod"
token_env = "HCLOUD_TOKEN"
snapshot_before_l2 = false

[hosts.staging]
enabled = false
ssh = "staging-app"
app_dir = "/srv/myapp"
"""


@pytest.fixture
def project(tmp_path):
    """暫存專案根目錄（含 ops/）。"""
    root = tmp_path / "proj"
    (root / "ops").mkdir(parents=True)
    return root


@pytest.fixture
def write_config(project):
    """寫入 ops/<role>.toml；回傳檔案路徑。"""

    def _write(content, role="host-ops"):
        path = project / "ops" / f"{role}.toml"
        path.write_text(textwrap.dedent(content), encoding="utf-8")
        return path

    return _write
