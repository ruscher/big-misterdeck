import pytest

from bigmisterdeck import config
from bigmisterdeck.gui import catalog


def test_every_backend_action_has_a_label():
    assert set(catalog.BUTTONS) - {catalog.APP} == config.BUTTON_ACTIONS
    assert set(catalog.KNOBS) == config.KNOB_ACTIONS


def test_app_button_round_trip():
    entry = catalog.app_entry("org.mozilla.firefox.desktop")
    assert catalog.action_of(entry) == catalog.APP and catalog.app_id(entry) == "org.mozilla.firefox"
    assert catalog.action_of({"action": "command", "run": ["firefox"]}) == "command"


@pytest.mark.parametrize("pattern, names", [
    ("spotify", ["spotify"]), ("firefox|chrom|brave", ["firefox", "chrom", "brave"]),
    ("vlc|mpv.*", None), ("(a|b)", None),
])
def test_apps_in_pattern(pattern, names):
    assert catalog.apps_in(pattern) == names


def test_pattern_matches_names_literally():
    assert catalog.pattern_of(["vlc", "Google Chrome"]) == r"vlc|Google\ Chrome"
    assert catalog.apps_in(catalog.pattern_of(["vlc", "mpv"])) == ["vlc", "mpv"]


def test_labels():
    assert catalog.knob_label({"action": "app_volume", "apps": "firefox|chrom|brave"}) == "Firefox and 2 more"
    assert catalog.button_label(catalog.app_entry("steam.desktop"), "Steam") == "Open Steam"
    assert catalog.button_label({"action": "none"}) == "Free"


def test_layout_places_every_control_once():
    for _kind, numbers, rows in catalog.LAYOUT:
        placed = [number for row in rows for number in row]
        assert sorted(placed) == sorted(numbers)
        assert {len(row) for row in rows} == {4}
