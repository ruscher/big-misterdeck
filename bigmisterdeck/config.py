"""Configuration: ``~/.config/big-misterdeck/config.toml`` over the built-in defaults.

Knobs are keyed by MIDI controller number, buttons by note number (the
MisteRdeck sends notes 1-12 and controllers 16-19). Run
``big-misterdeck --listen`` to see the numbers your deck sends.
"""

import copy
import os
import re
import tomllib

from .obs import ACTIONS as OBS_ACTIONS

KNOB_ACTIONS = {"volume", "microphone", "app_volume", "obs_volume", "none"}
BUTTON_ACTIONS = {"play_pause", "next", "previous", "stop", "mute", "mute_microphone", "volume_up",
                  "volume_down", "command", "none", *OBS_ACTIONS}
# OBS actions and the setting each one needs: the name of a source or scene in OBS
NAMED = {"obs_volume": ("source", "audio source"), "obs_mute": ("source", "audio source"),
         "obs_scene": ("scene", "scene"), "obs_source_visibility": ("source", "source")}

DEFAULTS = {
    "device": {"match": "MisteRdeck|Arduino Leonardo|Arduino Micro|Pro Micro"},
    "knobs": {
        "16": {"action": "volume"},
        "17": {"action": "microphone"},
        "18": {"action": "app_volume", "apps": "spotify"},
        "19": {"action": "app_volume", "apps": "firefox|chrom|brave|vivaldi|opera"},
    },
    "buttons": {
        "1": {"action": "play_pause"},
        "2": {"action": "previous"},
        "3": {"action": "next"},
        "4": {"action": "mute"},
        "5": {"action": "mute_microphone"},
    },
    "behaviour": {
        "max_volume": 100,      # percent reached at the knob's end (up to 150)
        "step": 5,              # percent for volume_up / volume_down buttons
        "rate_hz": 25,          # at most this many volume changes per second per knob
        "invert": False,        # knobs wired backwards
    },
}


EXAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.example.toml")


class ConfigError(ValueError):
    pass


# The service exits with this on a ConfigError. It matches RestartPreventExitStatus in the unit; the window
# reads it to tell a refused configuration from a crash.
EXIT_REFUSED = 2


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "big-misterdeck", "config.toml")


def _merge(base, extra):
    out = copy.deepcopy(base)
    for key, value in extra.items():
        if key in ("knobs", "buttons") and isinstance(value, dict):
            # per control: an entry replaces that knob/button only (action = "none" turns a default off)
            out[key] = {**out.get(key, {}), **{str(k): copy.deepcopy(v) for k, v in value.items()}}
        elif isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def validate(cfg):
    """Raise :class:`ConfigError` with every problem; return the config with int keys."""
    problems = [f"[{section}] must be a table" for section in ("device", "behaviour", "knobs", "buttons")
                if not isinstance(cfg.get(section, {}), dict)]
    if problems:
        raise ConfigError("\n".join(problems))
    knobs, buttons = {}, {}
    for section, actions, target in (("knobs", KNOB_ACTIONS, knobs), ("buttons", BUTTON_ACTIONS, buttons)):
        for key, entry in (cfg.get(section) or {}).items():
            try:
                number = int(key)
            except (TypeError, ValueError):
                problems.append(f"[{section}] \"{key}\": the key must be a MIDI number")
                continue
            if not 0 <= number <= 127:
                problems.append(f"[{section}] \"{key}\": MIDI numbers are 0-127")
                continue
            if not isinstance(entry, dict) or entry.get("action") not in actions:
                problems.append(f"[{section}.\"{key}\"] action must be one of: {', '.join(sorted(actions))}")
                continue
            if entry["action"] == "app_volume":
                try:
                    re.compile(str(entry.get("apps", "")))
                except re.error as error:
                    problems.append(f"[{section}.\"{key}\"] apps is not a valid pattern: {error}")
                if not entry.get("apps"):
                    problems.append(f"[{section}.\"{key}\"] app_volume needs apps = \"name|other\"")
            if entry["action"] in NAMED:
                field, what = NAMED[entry["action"]]
                if not (isinstance(entry.get(field), str) and entry[field].strip()):
                    problems.append(f"[{section}.\"{key}\"] {entry['action']} needs {field} = "
                                    f"\"name of the OBS {what}\"")
            if entry["action"] == "command" and not (isinstance(entry.get("run"), list) and entry["run"]
                                                     and all(isinstance(a, str) for a in entry["run"])):
                problems.append(f"[{section}.\"{key}\"] command needs run = [\"program\", \"arg\", ...]")
            target[number] = dict(entry)
    behaviour = cfg.get("behaviour") or {}
    for key, top in (("max_volume", 150), ("rate_hz", 100), ("step", 50)):
        value = behaviour.get(key, DEFAULTS["behaviour"][key])
        # bool is an int in Python, and true = 1 is no volume anyone meant
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= top:
            problems.append(f"[behaviour] {key} must be a whole number 1-{top}")
    if not isinstance(behaviour.get("invert", False), bool):
        problems.append("[behaviour] invert must be true or false")
    match = (cfg.get("device") or {}).get("match")
    if not isinstance(match, str):
        problems.append("[device] match must be text (a pattern)")
    elif not match.strip():
        problems.append("[device] match is empty: it would pick the first MIDI port, not the deck")
    else:
        try:
            re.compile(match)
        except re.error as error:
            problems.append(f"[device] match is not a valid pattern: {error}")
    if problems:
        raise ConfigError("\n".join(problems))
    out = dict(cfg)
    out["knobs"], out["buttons"] = knobs, buttons
    return out


def load(file=None):
    """Defaults merged with the user's file (absent file = defaults)."""
    file = file or path()
    if not os.path.exists(file):
        return validate(DEFAULTS)
    with open(file, "rb") as handle:
        try:
            user = tomllib.load(handle)
        except tomllib.TOMLDecodeError as error:
            raise ConfigError(f"{file}: {error}") from error
    return over_defaults(user)


def over_defaults(user):
    """The user's settings (a parsed config.toml) over the defaults, validated."""
    return validate(_merge(DEFAULTS, user))
