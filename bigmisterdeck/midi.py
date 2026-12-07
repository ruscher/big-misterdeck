"""MIDI input through the ALSA sequencer (``aseqdump`` from alsa-utils).

The sequencer is used instead of opening ``/dev/snd/midiC*D0`` so the deck stays
shared: OBS, a DAW or ``aseqdump`` in a terminal still receive its events while
Big MisteRdeck runs. It also needs no Python MIDI library.
"""

import os
import re
import subprocess
from dataclasses import dataclass

NOTE_ON, NOTE_OFF, CONTROL = "note_on", "note_off", "control"

# " 36:0   Note on                 0, note 4, velocity 127"
# " 36:0   Control change          0, controller 16, value 1"
_EVENT = re.compile(
    r"^\s*\d+:\d+\s+(?P<kind>Note on|Note off|Control change)\s+(?P<channel>\d+),\s+"
    r"(?:note|controller)\s+(?P<number>\d+),\s+(?:velocity|value)\s+(?P<value>\d+)")
# "  36:0    Arduino Leonardo                 Arduino Leonardo MIDI 1"
_PORT = re.compile(r"^\s*(?P<port>\d+:\d+)\s+(?P<rest>.+?)\s*$")


@dataclass(frozen=True)
class Event:
    kind: str
    channel: int
    number: int
    value: int


def parse_event(line):
    """An :class:`Event` from one ``aseqdump`` line, or None (headers, other messages)."""
    match = _EVENT.match(line)
    if not match:
        return None
    kind = {"Note on": NOTE_ON, "Note off": NOTE_OFF, "Control change": CONTROL}[match["kind"]]
    value = int(match["value"])
    if kind == NOTE_ON and value == 0:          # running status: note on with velocity 0 is a release
        kind = NOTE_OFF
    return Event(kind, int(match["channel"]), int(match["number"]), value)


def parse_ports(text):
    """[(port, description)] from ``aseqdump -l``."""
    ports = []
    for line in text.splitlines()[1:]:
        match = _PORT.match(line)
        if match:
            ports.append((match["port"], " ".join(match["rest"].split())))
    return ports


def find_port(pattern, lister=None):
    """The first sequencer port whose names match ``pattern`` (case-insensitive), or None."""
    lister = lister or (lambda: subprocess.run(["aseqdump", "-l"], capture_output=True, text=True,
                                               timeout=5, check=False).stdout)
    regex = re.compile(pattern, re.IGNORECASE)
    for port, description in parse_ports(lister()):
        if regex.search(description):
            return port
    return None


def open_stream(port):
    """``aseqdump`` subscribed to ``port``; its stdout yields one event per line."""
    return subprocess.Popen(["aseqdump", "-p", port], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            bufsize=0)


# "client 129: 'aseqdump' [type=user,pid=2476417]"
_CLIENT = re.compile(r"^client\s+(?P<id>\d+):\s+'(?P<name>[^']*)'\s+\[(?P<info>[^\]]*)\]")
_PID = re.compile(r"\bpid=(?P<pid>\d+)")
# "\tConnected From: 32:0, 14:0[real:0]"
_FROM = re.compile(r"^\s+Connected From:\s*(?P<ports>.*)$")


def subscribed(text, pid, port):
    """Whether the sequencer client of process ``pid`` still receives from ``port``.

    ``text`` is ``aconnect -l``. Returns None when the listing does not name
    the process (older alsa-utils without ``pid=``, or it has not registered
    yet), so the caller can tell "unknown" from "lost".
    """
    found, inside, connected = False, False, False
    for line in text.splitlines():
        client = _CLIENT.match(line)
        if client:
            pid_match = _PID.search(client["info"])
            inside = bool(pid_match) and int(pid_match["pid"]) == pid
            found = found or inside
            continue
        source = _FROM.match(line)
        if inside and source:
            ports = re.findall(r"\d+:\d+", source["ports"])
            connected = connected or port in ports
    return connected if found else None


def still_subscribed(stream, port, lister=None):
    """:func:`subscribed` for a stream from :func:`open_stream` (None if aconnect fails).

    A USB reset can drop the deck and bring it back under the same client
    number: ``aseqdump`` keeps running but loses its subscription and never
    sees another event, so it must be checked from outside.
    """
    # aconnect translates "client" and "Connected From": the parser reads the C locale's words
    lister = lister or (lambda: subprocess.run(["aconnect", "-l"], capture_output=True, text=True, timeout=5,
                                               check=False, env={**os.environ, "LC_ALL": "C"}).stdout)
    try:
        return subscribed(lister(), stream.pid, port)
    except (OSError, subprocess.SubprocessError):
        return None
