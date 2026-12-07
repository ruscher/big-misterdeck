import os
import pathlib

import pytest

pytest.importorskip("tomlkit")

from bigmisterdeck import config  # noqa: E402
from bigmisterdeck.gui import catalog  # noqa: E402
from bigmisterdeck.gui.configfile import ConfigFile  # noqa: E402

USER = """# my deck
[buttons.6]  # browser
action = "volume_up"
"""


def edited(tmp_path, text=USER):
    path = tmp_path / "config.toml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    file = ConfigFile(str(path))
    file.load()
    return file, path


def test_edit_keeps_comments_and_daemon_reads_it(tmp_path):
    file, path = edited(tmp_path)
    file.set_control("buttons", 12, catalog.app_entry("steam.desktop"))
    text = path.read_text(encoding="utf-8")
    assert "# my deck" in text and "# browser" in text
    assert config.load(str(path))["buttons"][12]["run"] == ["gtk4-launch", "steam"]


def test_invalid_edit_leaves_file_untouched(tmp_path):
    file, path = edited(tmp_path)
    with pytest.raises(config.ConfigError):
        file.set_control("buttons", 7, {"action": "command", "run": []})
    assert path.read_text(encoding="utf-8") == USER and 7 not in file.cfg["buttons"]


def test_default_restored_by_removing_entry(tmp_path):
    file, path = edited(tmp_path, '[buttons.1]\naction = "stop"\n')
    file.set_control("buttons", 1, None)
    assert config.load(str(path))["buttons"][1]["action"] == "play_pause"


def test_first_edit_starts_from_example(tmp_path):
    file, path = edited(tmp_path, None)
    assert not path.exists()
    file.set_values("behaviour", {"invert": True})
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Big MisteRdeck") and config.load(str(path))["behaviour"]["invert"] is True


def test_write_keeps_mode_and_marks_own_change(tmp_path):
    file, path = edited(tmp_path)
    os.chmod(path, 0o600)
    file.set_control("buttons", 6, None)
    assert os.stat(path).st_mode & 0o777 == 0o600 and not file.changed_outside()
    path.write_text(USER, encoding="utf-8")
    os.utime(path, ns=(1, 1))
    assert file.changed_outside()


def test_broken_file_set_aside(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("not toml [", encoding="utf-8")
    file = ConfigFile(str(path))
    with pytest.raises(config.ConfigError):
        file.load()
    copy = file.set_aside()
    assert pathlib.Path(copy).read_text(encoding="utf-8") == "not toml ["
    assert file.cfg["buttons"][1]["action"] == "play_pause"


def test_repeated_edits_keep_layout(tmp_path):
    """Guards: persisted format: a control changed again stays where it is, with no blank line added."""
    text = '# deck\n[buttons.1]\naction = "stop"\n\n[buttons.2]\naction = "next"\n\n[behaviour]\nstep = 5\n'
    file, path = edited(tmp_path, text)
    for scene in ("Camera", "Screen", "Camera"):
        file.set_control("buttons", 1, {"action": "obs_scene", "scene": scene})
    # by hand: only the body of [buttons.1] differs from the input
    assert path.read_text(encoding="utf-8") == text.replace('action = "stop"\n',
                                                              'action = "obs_scene"\nscene = "Camera"\n')


def test_inline_control_stays_inline(tmp_path):
    file, path = edited(tmp_path, '[buttons]\n1 = { action = "stop" }\n2 = { action = "next" }\n')
    file.set_control("buttons", 1, {"action": "mute"})
    file.set_control("buttons", 1, {"action": "previous"})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["[buttons]", '1 = {action = "previous"}'] and config.load(str(path))["buttons"][2]
