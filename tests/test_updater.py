import io
import urllib.error

from rivals_pick import updater

REL = {"target_commitish": "abc1234def", "assets": [
    {"name": "RivalsDPSPick.exe", "browser_download_url": "https://example/RivalsDPSPick.exe"}]}


def test_update_available_when_sha_differs():
    info = updater.check("0000000", get_json=lambda url: REL)
    assert info.available and info.url.endswith(".exe") and info.sha == "abc1234"


def test_up_to_date_when_sha_matches():
    assert not updater.check("abc1234", get_json=lambda url: REL).available


def test_private_repo_gives_clear_message():
    def boom(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO())
    info = updater.check("abc1234", get_json=boom)
    assert not info.available and "private" in info.message


def test_swap_script_waits_moves_and_restarts(tmp_path):
    bat = updater.swap_script(4242, tmp_path / "new.exe", tmp_path / "RivalsDPSPick.exe")
    assert 'PID eq 4242' in bat and "move /y" in bat and 'start ""' in bat and bat.endswith("\r\n")
