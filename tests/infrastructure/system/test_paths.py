"""验证各平台的用户目录选择。"""

from wordkeep.infrastructure.system import profile_directory


def test_profile_locations_follow_desktop_conventions(monkeypatch, tmp_path):
    import sys
    from pathlib import Path

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert profile_directory() == tmp_path / "Wordkeep"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert profile_directory() == tmp_path / "Wordkeep"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert profile_directory() == Path.home() / "Library/Application Support/Wordkeep"
