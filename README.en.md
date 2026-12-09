# Big MisteRdeck

Turns the **[MisteRdeck](https://www.printables.com/model/134529-misterdeck)** (a
DIY Pro Micro stream deck with 12 buttons and 4 knobs) into **volume knobs and
media buttons on Linux**, without Windows or Deej.

🇧🇷 [Leia em português](README.md)

Defaults: knob 1 master volume, knob 2 microphone, knob 3 Spotify, knob 4 web
browser; buttons 1–5 play/pause, previous, next, mute, mute microphone; buttons
6–12 free for volume ± or your own commands.

```bash
git clone https://github.com/ruscher/big-misterdeck.git
cd big-misterdeck && ./install.sh          # per user, no root
big-misterdeck --check                     # tools, deck, configuration
big-misterdeck --listen                    # what each control sends
big-misterdeck --write-config              # commented ~/.config/big-misterdeck/config.toml
```

A copy installed with `install.sh` runs instead of the package for its user and
stays at its own version: `./uninstall.sh` (the configuration stays) goes back to
the package.

**Big MisteRdeck** in the application menu (`big-misterdeck-gui`) chooses what each
knob and button does: it lights up each control you touch, saves to the same
configuration file keeping your comments, and restarts the service to apply it. OBS
scenes and sources are picked from a list read from the open OBS, or typed. The
PKGBUILD builds it as its own package, `big-misterdeck-gui` (GTK 4.16 and libadwaita 1.7 or
newer); the service runs without it.

**OBS Studio** (28+, with *Tools → WebSocket Server Settings → Enable*): knobs set
the volume of an OBS audio source, on the same scale as the mixer slider; buttons
switch scenes, record, stream and mute sources. For an OBS on this computer the port
and password come from OBS's own settings; `OBS_WEBSOCKET_URL=obsws://host:4455/password`
in the service (`systemctl --user edit big-misterdeck`) points it elsewhere.

```toml
[knobs.18]
action = "obs_volume"
source = "Mic/Aux"

[buttons.6]
action = "obs_scene"
scene = "Camera"
```

Button actions: `obs_scene` (`scene`), `obs_scene_up` and `obs_scene_down` (the
scene above or below in OBS's list, wrapping at the ends), `obs_studio_transition`,
`obs_mute` (`source`), `obs_source_visibility` (`source`, in the scene on air),
`obs_stream`, `obs_stream_start`, `obs_stream_stop`, `obs_record`,
`obs_record_start`, `obs_record_stop`, `obs_record_pause`, `obs_virtual_camera`,
`obs_replay_buffer`, `obs_replay_save`. A start or stop of an output that already
is so does nothing.
`big-misterdeck --check` verifies the connection and every scene and source name.

Needs Python 3.11+, alsa-utils (`aseqdump`), `pactl` or `wpctl`, and `playerctl`.
The deck is read through the ALSA sequencer, so OBS or a DAW keep receiving it at
the same time. A knob sweep (~90 events) is applied at most 25 times per second
without losing the final position, and an unplugged deck is picked up again when it
comes back, also after a USB hub reset brings it back on the same port.

License: GPL-3.0-or-later. The MisteRdeck hardware and 3D model are by MisteR_ofcl.
