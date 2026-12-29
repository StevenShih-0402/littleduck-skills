# tests/ops-gateway/test_hostpaths.py
# 主機路徑工具：相對路徑以 app_dir 為基準、.. 不能跳出、~ 開頭維持原樣、deny_paths 命中判斷。
import pytest

from ldops_gateway.config import HostConfig
from ldops_gateway.hostpaths import is_denied, is_inside, resolve_host_path

HOST = HostConfig(
    name="production",
    enabled=True,
    ssh="prod-app",
    app_dir="/srv/myapp",
    deny_paths=("/srv/myapp/.env", "~/.ssh", "secrets"),
)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("image.txt", "/srv/myapp/image.txt"),
        ("./deploy/../image.txt", "/srv/myapp/image.txt"),
        ("../other/image.txt", "/srv/other/image.txt"),
        ("/etc/passwd", "/etc/passwd"),
        ("~/.ssh/id_rsa", "~/.ssh/id_rsa"),
    ],
)
def test_resolve_host_path_is_relative_to_app_dir(path, expected):
    # Act
    resolved = resolve_host_path(HOST, path)
    # Assert
    assert resolved == expected


@pytest.mark.parametrize(
    ("path", "base", "inside"),
    [
        ("/srv/myapp", "/srv/myapp", True),
        ("/srv/myapp/image.txt", "/srv/myapp", True),
        ("/srv/myapp2/image.txt", "/srv/myapp", False),
        ("/srv/other", "/srv/myapp", False),
        ("/anything", "/", True),
    ],
)
def test_is_inside_compares_path_segments(path, base, inside):
    # Act / Assert
    assert is_inside(path, base) is inside


@pytest.mark.parametrize(
    ("path", "denied"),
    [
        ("/srv/myapp/.env", True),
        ("/srv/myapp/secrets/a.txt", True),
        ("~/.ssh/config", True),
        ("/srv/myapp/.env.ldops-bak-p-20261229-120000-ab12", True),
        ("/srv/myapp/.env.ldops-bak-p-20261229-120000-ab12.absent", True),
        ("/srv/myapp/.env.ldops-tmp.4321", True),
        ("/srv/myapp/image.txt.ldops-bak-p-20261229-120000-ab12", False),
        ("/srv/myapp/.env.example", False),
        ("/srv/myapp/image.txt", False),
    ],
)
def test_is_denied_matches_deny_paths(path, denied):
    # Act / Assert
    assert is_denied(HOST, path) is denied
