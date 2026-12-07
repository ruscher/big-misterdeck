"""The running service: finds the deck, follows its events and applies them.

* Knob turns arrive as ~90 events per sweep; each knob applies only its latest
  value, at most ``rate_hz`` times per second, and never the same percent twice.
* Unplugging the deck (or a reset) ends the event stream; the service waits for
  the port to come back and resubscribes, without restarting.
* A USB hub reset can bring the deck back under the same port before
  ``aseqdump`` notices: it keeps running, unsubscribed and silent. The
  subscription is checked every few seconds and renewed when it is gone.
"""

import functools
import logging
import os
import select
import threading
import time

from . import actions, config, midi
from . import obs as obs_ws

log = logging.getLogger("big-misterdeck")


class Deck:
    """Turns MIDI events into actions (no I/O of its own: testable without a device)."""

    def __init__(self, cfg, audio, clock=time.monotonic, obs=None):
        self.cfg = cfg
        self.audio = audio
        self.obs = obs
        self.clock = clock
        behaviour = cfg.get("behaviour", {})
        self.interval = 1.0 / int(behaviour.get("rate_hz", 25))
        self.max_volume = int(behaviour.get("max_volume", 100))
        self.invert = bool(behaviour.get("invert", False))
        self.pending = {}            # knob -> percent waiting for its turn
        self.applied = {}            # knob -> last percent applied
        self.last_at = {}            # knob -> when it was last applied

    def handle(self, event):
        if event.kind == midi.NOTE_ON:
            button = self.cfg["buttons"].get(event.number)
            if button:
                done = actions.press(button, self.audio, self.cfg["behaviour"], obs=self.obs)
                log.info("button %s: %s", event.number, done.text)
        elif event.kind == midi.CONTROL and event.number in self.cfg["knobs"]:
            # an OBS fader has its own scale: the knob's whole travel is the slider's whole travel
            top = 100 if self.cfg["knobs"][event.number]["action"] == "obs_volume" else self.max_volume
            self.pending[event.number] = actions.knob_percent(event.value, top, self.invert)
            self.flush()

    def flush(self):
        """Apply pending knob values whose interval has passed; returns seconds until the next is due."""
        now = self.clock()
        wait = None
        for number, percent in list(self.pending.items()):
            due = self.last_at.get(number, -1e9) + self.interval
            if now < due:
                wait = due - now if wait is None else min(wait, due - now)
                continue
            del self.pending[number]
            if self.applied.get(number) == percent:
                continue
            knob = self.cfg["knobs"][number]
            actions.turn(knob, percent, self.audio, self.obs)
            self.applied[number], self.last_at[number] = percent, now
            log.debug("knob %s: %s %s%%", number, knob["action"], percent)
        return wait


def follow(stream, deck, stop, alive=None, check_every=3.0, clock=time.monotonic):
    """Feed ``stream`` (aseqdump) lines to ``deck`` until it ends or ``stop`` is set.

    ``alive()`` is called every ``check_every`` seconds; False (the stream lost
    its subscription) ends the stream too, None (unknown) does not.

    Reads the raw descriptor (os.read) and splits lines itself: a buffered
    readline() after select() would leave lines that arrived together in the
    buffer, unseen until the next event, and a knob would lag behind.
    """
    fd = stream.stdout.fileno()
    pending = b""
    next_check = clock() + check_every
    while not stop.is_set():
        if alive is not None and clock() >= next_check:
            next_check = clock() + check_every
            if alive() is False:
                log.warning("deck stopped sending events (MIDI subscription lost); reconnecting")
                break
        timeout = deck.flush()
        ready, _, _ = select.select([fd], [], [], 0.25 if timeout is None else min(0.25, timeout))
        if not ready:
            if stream.poll() is not None:
                break
            continue
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        pending += chunk
        *lines, pending = pending.split(b"\n")
        for line in lines:
            event = midi.parse_event(line.decode("utf-8", errors="replace"))
            if event:
                deck.handle(event)
    deck.flush()


def run(cfg=None, audio=None, stop=None, find=midi.find_port, open_stream=midi.open_stream, retry=2.0,
        obs=None, alive=midi.still_subscribed):
    cfg = cfg or config.load()
    audio = audio or actions.Audio()
    stop = stop or threading.Event()
    obs = obs or obs_ws.Client()        # connects only when a knob first needs OBS
    deck = Deck(cfg, audio, obs=obs)
    try:
        _serve(cfg, deck, stop, find, open_stream, retry, alive)
    finally:
        obs.close()
    return 0


def _serve(cfg, deck, stop, find, open_stream, retry, alive):
    waiting_logged = False
    while not stop.is_set():
        port = find(cfg["device"]["match"])
        if port is None:
            if not waiting_logged:
                log.info("waiting for the deck (pattern %r)", cfg["device"]["match"])
                waiting_logged = True
            stop.wait(retry)
            continue
        waiting_logged = False
        log.info("deck connected on MIDI port %s", port)
        stream = open_stream(port)
        try:
            check = functools.partial(alive, stream, port) if alive else None
            follow(stream, deck, stop, alive=check)
        finally:
            stream.terminate()
            try:
                stream.wait(timeout=2)
            except Exception:  # noqa: BLE001 - it must not outlive us
                stream.kill()
            if stream.stdout:
                stream.stdout.close()
        if not stop.is_set():
            log.info("deck disconnected")
            stop.wait(retry)
