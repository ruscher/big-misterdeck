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


def test_default_restored(tmp_path):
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
    assert lines[:2] == ["[buttons]", '1 = { action = "previous" }'] and config.load(str(path))["buttons"][2]


def test_comments_survive_edit_and_reset(tmp_path):
    """Guards: persisted format: the comments after a control and on its lines stay through an edit and a reset."""
    example = pathlib.Path(config.EXAMPLE).read_text(encoding="utf-8")
    text = example.replace('[buttons.5]\naction = "mute_microphone"\n',
                           '[buttons.5]\naction = "mute_microphone"  # mic\n# under five\n')
    file, path = edited(tmp_path, text)
    file.set_control("knobs", 19, {"action": "obs_volume", "source": "Mic/Aux"})
    file.set_control("buttons", 5, {"action": "obs_scene", "scene": "Camera"})
    file.set_control("knobs", 19, None)
    file.set_control("buttons", 5, None)
    comments = [line for line in text.splitlines() if line.lstrip().startswith("#")]
    written = path.read_text(encoding="utf-8")
    assert [line for line in written.splitlines() if line.lstrip().startswith("#")] == comments
    assert '"mute_microphone"  # mic' in written
    assert config.load(str(path)) == config.load(config.EXAMPLE)


def test_new_key_follows_last_key(tmp_path):
    text = '[knobs.18]\naction = "app_volume"\napps = "vlc"\n# about 18\n\n[behaviour]\nstep = 5\n'
    file, path = edited(tmp_path, text)
    file.set_control("knobs", 18, {"action": "obs_volume", "source": "Mic"})
    file.set_values("behaviour", {"invert": True})
    # by hand: source takes the place apps had, invert follows step
    assert path.read_text(encoding="utf-8") == ('[knobs.18]\naction = "obs_volume"\nsource = "Mic"\n# about 18\n\n'
                                                '[behaviour]\nstep = 5\ninvert = true\n')


def test_outside_change_refused(tmp_path):
    """Guards: data loss: a save never writes over what an editor changed after the window read the file."""
    file, path = edited(tmp_path)
    path.write_text(USER + '\n[buttons.7]\naction = "next"\n', encoding="utf-8")
    os.utime(path, ns=(1, 1))
    with pytest.raises(config.ConfigError):
        file.set_values("behaviour", {"invert": True})
    assert "[buttons.7]" in path.read_text(encoding="utf-8")


def test_symlinked_file_stays_link(tmp_path):
    real = tmp_path / "dotfiles" / "config.toml"
    real.parent.mkdir()
    real.write_text(USER, encoding="utf-8")
    link = tmp_path / "config.toml"
    link.symlink_to(real)
    file = ConfigFile(str(link))
    file.load()
    file.set_control("buttons", 6, {"action": "mute"})
    assert link.is_symlink() and 'action = "mute"' in real.read_text(encoding="utf-8")


def test_other_spelling_refused(tmp_path):
    """Guards: data integrity: a save that the service would not run is refused, never reported as done."""
    text = '[buttons."01"]\naction = "stop"\n'
    file, path = edited(tmp_path, text)
    with pytest.raises(config.ConfigError, match='"01"'):
        file.set_control("buttons", 1, {"action": "mute"})
    assert path.read_text(encoding="utf-8") == text
