# tests/ops-gateway/test_runners.py
# 執行者：SSH 以 BatchMode、逾時、cd app_dir 與逐一引號處理送出 argv；本機執行可帶入額外環境變數。
import shlex
import stat

from ldops_gateway.runners import LocalRunner, SshRunner


def fake_ssh(tmp_path, monkeypatch, output="ok\n", exit_code=0):
    """在 PATH 放一支假的 ssh：把收到的參數逐行寫進 args.txt，再印出指定輸出。"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_file = tmp_path / "args.txt"
    script = bin_dir / "ssh"
    script.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{args_file}'\nprintf '%s' {shlex.quote(output)}\nexit {exit_code}\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    return args_file


def test_ssh_runner_uses_batch_mode_timeout_and_alias(tmp_path, monkeypatch):
    # Arrange
    args_file = fake_ssh(tmp_path, monkeypatch)
    runner = SshRunner("prod-app", "/srv/myapp")
    # Act
    result = runner.run(["docker", "compose", "ps"])
    # Assert
    args = args_file.read_text().splitlines()
    assert result.exit_code == 0
    assert result.output == "ok\n"
    assert args[:6] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "prod-app", "--"]


def test_ssh_runner_changes_into_app_dir(tmp_path, monkeypatch):
    # Arrange
    args_file = fake_ssh(tmp_path, monkeypatch)
    runner = SshRunner("prod-app", "/srv/my app")
    # Act
    runner.run(["uptime"])
    # Assert
    remote = args_file.read_text().splitlines()[-1]
    assert remote == "cd '/srv/my app' && uptime"


def test_ssh_runner_keeps_metacharacters_literal(tmp_path, monkeypatch):
    # Arrange
    args_file = fake_ssh(tmp_path, monkeypatch)
    runner = SshRunner("prod-app", "/srv/myapp")
    # Act
    runner.run(["ls", "/srv/myapp;reboot"])
    # Assert：遠端 shell 拆字後只有 ls 與單一路徑參數
    remote = args_file.read_text().splitlines()[-1]
    command_part = remote.split(" && ", 1)[1]
    assert shlex.split(command_part) == ["ls", "/srv/myapp;reboot"]


def test_ssh_runner_reports_nonzero_exit(tmp_path, monkeypatch):
    # Arrange
    fake_ssh(tmp_path, monkeypatch, output="boom\n", exit_code=3)
    # Act
    result = SshRunner("prod-app", "/srv/myapp").run(["uptime"])
    # Assert
    assert result.exit_code == 3
    assert result.output == "boom\n"


def test_local_runner_passes_extra_env(tmp_path):
    # Arrange
    runner = LocalRunner()
    # Act
    result = runner.run(["sh", "-c", 'printf "%s" "$DEMO_TOKEN_NAME"'], extra_env={"DEMO_TOKEN_NAME": "value"})
    # Assert
    assert result.exit_code == 0
    assert result.output == "value"


def test_runner_timeout_returns_124(tmp_path):
    # Arrange
    runner = LocalRunner(timeout=0.5)
    # Act
    result = runner.run(["sleep", "5"])
    # Assert
    assert result.exit_code == 124
    assert "逾時" in result.output


def test_missing_program_reported(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setenv("PATH", str(tmp_path))
    # Act
    result = SshRunner("prod-app", "/srv/myapp").run(["uptime"])
    # Assert
    assert result.exit_code == 127
    assert "ssh" in result.output


def test_ssh_runner_sends_stdin_data_without_putting_it_in_argv(tmp_path, monkeypatch):
    # Arrange：假 ssh 把 stdin 存進 stdin.txt
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stdin_file = tmp_path / "stdin.txt"
    args_file = tmp_path / "args.txt"
    script = bin_dir / "ssh"
    script.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{args_file}'\ncat > '{stdin_file}'\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    # Act
    result = SshRunner("prod-app", "/srv/myapp").run(["sh", "-c", "cat > x"], stdin_data=b"SECRET_VALUE=abc\n")
    # Assert
    assert result.exit_code == 0
    assert stdin_file.read_bytes() == b"SECRET_VALUE=abc\n"
    assert "abc" not in args_file.read_text()


def test_runner_without_stdin_data_gets_empty_stdin(tmp_path):
    # Arrange
    runner = LocalRunner()
    # Act
    result = runner.run(["sh", "-c", "cat; echo done"])
    # Assert：stdin 為空，cat 立即結束
    assert result.exit_code == 0
    assert result.output == "done\n"


def test_ssh_runner_exports_variables_read_from_host_files(tmp_path, monkeypatch):
    # Arrange
    args_file = fake_ssh(tmp_path, monkeypatch)
    runner = SshRunner("prod-app", "/srv/myapp", env_files=(("APP_IMAGE", "image.txt"), ("APP_TAG", "deploy/tag.txt")))
    # Act
    runner.run(["docker", "compose", "up", "-d", "api"])
    # Assert
    remote = args_file.read_text().splitlines()[-1]
    assert remote == (
        "cd /srv/myapp && APP_IMAGE=$(cat -- image.txt) && export APP_IMAGE"
        " && APP_TAG=$(cat -- deploy/tag.txt) && export APP_TAG && docker compose up -d api"
    )


def test_ssh_runner_quotes_variable_file_paths(tmp_path, monkeypatch):
    # Arrange
    args_file = fake_ssh(tmp_path, monkeypatch)
    runner = SshRunner("prod-app", "/srv/myapp", env_files=(("APP_IMAGE", "my image;reboot.txt"),))
    # Act
    runner.run(["docker", "compose", "ps"])
    # Assert：路徑在遠端 shell 是單一參數
    remote = args_file.read_text().splitlines()[-1]
    assert "APP_IMAGE=$(cat -- 'my image;reboot.txt')" in remote


def test_ssh_runner_variable_prefix_stops_when_file_is_missing(tmp_path):
    # Arrange：以本機 sh 執行 SshRunner 組出的遠端字串，驗證檔案不存在時後面的指令不會執行
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    marker = tmp_path / "ran"
    runner = SshRunner("prod-app", str(app_dir), env_files=(("APP_IMAGE", "image.txt"),))
    remote = runner.build(["touch", str(marker)])[-1]
    # Act
    result = LocalRunner().run(["sh", "-c", remote])
    # Assert
    assert result.exit_code != 0
    assert "image.txt" in result.output
    assert not marker.exists()


def test_ssh_runner_variable_prefix_exports_file_content(tmp_path):
    # Arrange
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "image.txt").write_text("ghcr.io/acme/api:1.2.3\n")
    runner = SshRunner("prod-app", str(app_dir), env_files=(("APP_IMAGE", "image.txt"),))
    remote = runner.build(["sh", "-c", 'printf "%s" "$APP_IMAGE"'])[-1]
    # Act
    result = LocalRunner().run(["sh", "-c", remote])
    # Assert
    assert result.exit_code == 0
    assert result.output == "ghcr.io/acme/api:1.2.3"
