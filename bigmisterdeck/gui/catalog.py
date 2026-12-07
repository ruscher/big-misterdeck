"""What each action is called and shown as in the window; no GTK, so tests need no display.

Labels are English msgids translated at use, never stored: the config file
keeps the action identifiers.
"""

import gettext
import os
import re


DOMAIN = "big-misterdeck"
# Private to the program: <dir>/bigmisterdeck/gui -> <dir>/locale, where <dir> is ~/.local/share/big-misterdeck,
# /usr/share/big-misterdeck or a checkout.
LOCALEDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "locale")
_translation = gettext.translation(DOMAIN, LOCALEDIR, fallback=True)
_ = _translation.gettext
ngettext = _translation.ngettext


def N_(text):
    """Marks a msgid for xgettext; translated later with _()."""
    return text


# "Open an app" is a command button that starts a desktop entry: the config file
# needs no new action, and the window recognizes it by its launcher.
APP = "app"
LAUNCHER = "gtk4-launch"

BUTTONS = {          # action -> (icon, label), in the order the action list shows them
    "play_pause": ("media-playback-start-symbolic", N_("Play or pause")),
    "previous": ("media-skip-backward-symbolic", N_("Previous track")),
    "next": ("media-skip-forward-symbolic", N_("Next track")),
    "stop": ("media-playback-stop-symbolic", N_("Stop playback")),
    "mute": ("audio-volume-muted-symbolic", N_("Mute sound")),
    "mute_microphone": ("microphone-sensitivity-muted-symbolic", N_("Mute microphone")),
    "volume_up": ("audio-volume-high-symbolic", N_("Raise volume")),
    "volume_down": ("audio-volume-low-symbolic", N_("Lower volume")),
    APP: ("application-x-executable-symbolic", N_("Open an app")),
    "command": ("utilities-terminal-symbolic", N_("Run a command")),
    "obs_scene": ("video-display-symbolic", N_("Switch OBS scene")),
    "obs_scene_up": ("go-up-symbolic", N_("OBS scene above")),
    "obs_scene_down": ("go-down-symbolic", N_("OBS scene below")),
    "obs_studio_transition": ("go-next-symbolic", N_("OBS studio mode transition")),
    "obs_stream": ("network-transmit-symbolic", N_("Start or stop streaming in OBS")),
    "obs_stream_start": ("network-transmit-symbolic", N_("Start streaming in OBS")),
    "obs_stream_stop": ("network-offline-symbolic", N_("Stop streaming in OBS")),
    "obs_record": ("media-record-symbolic", N_("Start or stop recording in OBS")),
    "obs_record_start": ("media-record-symbolic", N_("Start recording in OBS")),
    "obs_record_stop": ("media-playback-stop-symbolic", N_("Stop recording in OBS")),
    "obs_record_pause": ("media-playback-pause-symbolic", N_("Pause or resume OBS recording")),
    "obs_mute": ("microphone-disabled-symbolic", N_("Mute an OBS source")),
    "obs_source_visibility": ("view-reveal-symbolic", N_("Show or hide an OBS source")),
    "obs_virtual_camera": ("camera-web-symbolic", N_("Turn the OBS virtual camera on or off")),
    "obs_replay_buffer": ("media-playlist-repeat-symbolic", N_("Turn the OBS replay buffer on or off")),
    "obs_replay_save": ("document-save-symbolic", N_("Save OBS replay")),
    "none": ("list-add-symbolic", N_("Nothing")),
}
# A key holds two short lines: these say on the key what the full name says in the list.
SHORT = {
    "obs_scene_up": N_("Scene above"),
    "obs_scene_down": N_("Scene below"),
    "obs_studio_transition": N_("Transition"),
    "obs_stream": N_("Stream on or off"),
    "obs_stream_start": N_("Go live"),
    "obs_stream_stop": N_("End stream"),
    "obs_record": N_("Record on or off"),
    "obs_record_start": N_("Start recording"),
    "obs_record_stop": N_("Stop recording"),
    "obs_record_pause": N_("Pause recording"),
    "obs_virtual_camera": N_("Virtual camera"),
    "obs_replay_buffer": N_("Replay buffer"),
    "obs_replay_save": N_("Save replay"),
}
KNOBS = {
    "volume": ("audio-speakers-symbolic", N_("Main volume")),
    "microphone": ("audio-input-microphone-symbolic", N_("Microphone")),
    "app_volume": ("applications-multimedia-symbolic", N_("App volume")),
    "obs_volume": ("video-display-symbolic", N_("OBS source volume")),
    "none": ("list-add-symbolic", N_("Nothing")),
}
# A test press of these goes live, ends a broadcast or starts or ends a file: the window asks first.
ASK_BEFORE_TEST = {
    "obs_stream": N_("Start or stop the stream now?"),
    "obs_stream_start": N_("Start the stream now?"),
    "obs_stream_stop": N_("End the stream now?"),
    "obs_record": N_("Start or stop recording now?"),
    "obs_record_start": N_("Start recording now?"),
    "obs_record_stop": N_("Stop recording now?"),
}


KNOB_NUMBERS = (16, 17, 18, 19)
BUTTON_NUMBERS = tuple(range(1, 13))
# Where each control sits on the deck, row by row as seen from the front: the
# buttons count up the columns from the lower right.
LAYOUT = (
    ("knobs", KNOB_NUMBERS, ((16, 17, 18, 19),)),
    ("buttons", BUTTON_NUMBERS, ((12, 9, 6, 3), (11, 8, 5, 2), (10, 7, 4, 1))),
)

# A name as pattern_of writes it (re.escape escapes only non-word characters), or a plain word.
_LITERAL = re.compile(r"(?:[\w.-]|\\\W)+")


def action_of(entry, knob=False):
    """The action the editor shows: a command that only launches a desktop entry is an app."""
    action = entry.get("action", "none") if entry else "none"
    if not knob and action == "command" and app_id(entry):
        return APP
    return action


def app_id(entry):
    run = entry.get("run") or []
    return run[1] if len(run) == 2 and run[0] == LAUNCHER else None


def app_entry(desktop_id):
    """The button for "open this app": ``desktop_id`` as GIO reports it (``firefox.desktop``)."""
    return {"action": "command", "run": [LAUNCHER, desktop_id.removesuffix(".desktop")]}


def apps_in(pattern):
    """The app names an app_volume pattern lists, or None when it is a pattern only an expert can read."""
    parts = [part.strip() for part in str(pattern).split("|")]
    if parts and all(_LITERAL.fullmatch(part) for part in parts):
        return [re.sub(r"\\(\W)", r"\1", part) for part in parts]
    return None


def pattern_of(names):
    """The app_volume pattern for a list of names (each matched as written, not as a pattern)."""
    return "|".join(re.escape(name) for name in names)


def button_label(entry, app_name=None):
    """A key's short label: the app, scene or program it uses, else the action's name."""
    action = action_of(entry)
    if action == APP:
        return _("Open {app}").format(app=app_name or app_id(entry))
    if action == "obs_scene":
        return _("Scene {scene}").format(scene=entry["scene"])
    if action == "obs_mute":
        return _("Mute {source}").format(source=entry["source"])
    if action == "obs_source_visibility":
        return _("Show or hide {source}").format(source=entry["source"])
    if action == "command":
        return os.path.basename(entry["run"][0])
    if action == "none":
        return _("Free")
    return _(SHORT.get(action) or BUTTONS[action][1])


def knob_label(entry):
    action = action_of(entry, knob=True)
    if action == "app_volume":
        names = apps_in(entry["apps"])
        if not names:
            return _("Some apps")
        first = names[0][:1].upper() + names[0][1:]        # "Google Chrome" stays as written
        more = len(names) - 1
        if not more:
            return first
        return ngettext("{app} and {n} more", "{app} and {n} more", more).format(app=first, n=more)
    if action == "obs_volume":
        return entry["source"]
    if action == "none":
        return _("Free")
    return _(KNOBS[action][1])
