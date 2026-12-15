import io
import urllib.error

from rivals_pick import updater

REL = {"target_commitish": "abc1234def", "assets": [
    {"name": "RivalsDPSPick.exe", "browser_download_url": "https://example/RivalsDPSPick.exe"}]}


NO_TXT = lambda url: (_ for _ in ()).throw(OSError("no version.txt"))


def test_update_available_when_sha_differs():
    info = updater.check("0000000", get_json=lambda url: REL, get_text=NO_TXT)
    assert info.available and info.url.endswith(".exe") and info.sha == "abc1234"


def test_up_to_date_when_sha_matches():
    assert not updater.check("abc1234", get_json=lambda url: REL, get_text=NO_TXT).available


def test_private_repo_gives_clear_message():
    def boom(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO())
    info = updater.check("abc1234", get_json=boom, get_text=NO_TXT)
    assert not info.available and "private" in info.message


def test_swap_script_waits_moves_and_restarts(tmp_path):
    bat = updater.swap_script([4242, 77], tmp_path / "new.exe", tmp_path / "RivalsDPSPick.exe", tmp_path / "u.log")
    assert 'PID eq 4242' in bat and 'PID eq 77' in bat
    assert "move /y" in bat and 'start ""' in bat and "geq 30" in bat and bat.endswith("\r\n")


def test_clean_env_drops_pyinstaller_vars(monkeypatch):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:/tmp/_MEI123")
    monkeypatch.setenv("_MEIPASS2", "x")
    env = updater.clean_env()
    assert "_PYI_APPLICATION_HOME_DIR" not in env and "_MEIPASS2" not in env
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_swap_script_runs_on_windows(tmp_path):
    """End-to-end on the Windows CI runner: wait, replace the file, start it."""
    import subprocess
    import sys
    import time

    import pytest
    if not sys.platform.startswith("win"):
        pytest.skip("Windows only")
    marker = tmp_path / "started.txt"
    new = tmp_path / "new.cmd"
    new.write_text(f'@echo started > "{marker}"\r\n')
    target = tmp_path / "app.cmd"
    target.write_text("@echo old\r\n")
    dead = subprocess.Popen(["cmd", "/c", "exit"]); dead.wait()
    bat = tmp_path / "u.bat"
    bat.write_text(updater.swap_script([dead.pid], new, target, tmp_path / "u.log"), encoding="ascii")
    subprocess.run(["cmd", "/c", str(bat)], timeout=60, env=updater.clean_env())
    for _ in range(50):
        if marker.exists():
            break
        time.sleep(0.2)
    assert marker.exists(), (tmp_path / "u.log").read_text()
    assert not new.exists() and "started" in target.read_text()


def test_version_file_used_first_without_api():
    def no_api(url):
        raise AssertionError("API should not be called")
    info = updater.check("0000000", get_json=no_api, get_text=lambda url: "abc1234def\n")
    assert info.available and info.url == updater.EXE_URL and info.sha == "abc1234"
    assert not updater.check("abc1234", get_json=no_api, get_text=lambda url: "abc1234").available


def test_rate_limit_message():
    def limited(url):
        raise urllib.error.HTTPError(url, 403, "rate limited", {}, io.BytesIO())
    info = updater.check("abc1234", get_json=limited, get_text=NO_TXT)
    assert "limiting" in info.message
