"""What the window follows without polling (the deck's events, the user service, the apps
playing sound) and the thread its blocking work (OBS, a test press) runs on.

The deck is read the way the daemon reads it, through its own ``aseqdump`` on the
shared ALSA sequencer, so both see every event and the window never asks the
daemon for anything. A new or vanished ``/dev/snd`` node tells it when to look
for the port again. The service is watched over systemd's session D-Bus API.
"""

import json
import logging
import os
import re
import threading

from gi.repository import Gio, GLib

from .. import config, midi
from .catalog import _

log = logging.getLogger("big-misterdeck")
UNIT = "big-misterdeck.service"
# A USB MIDI device registers its sequencer client a moment after its /dev/snd node appears.
SETTLE_MS = 700


class DeckWatcher:
    """Calls ``on_state(port_or_None)`` when the deck comes or goes, ``on_event(Event)`` per event."""

    def __init__(self, on_state, on_event):
        self.on_state, self.on_event = on_state, on_event
        self.pattern = None
        self.port = False                # not looked yet; None once a search found nothing
        self.process = None
        self.cancel = Gio.Cancellable()
        self.settle = 0
        self.monitor = Gio.File.new_for_path("/dev/snd").monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", self._devices_changed)

    def watch(self, pattern):
        if pattern != self.pattern:
            self.pattern = pattern
            self._stop_stream()
            self._find()

    def close(self):
        self.cancel.cancel()
        self.monitor.cancel()
        if self.settle:
            GLib.source_remove(self.settle)
        self._stop_stream()

    def _devices_changed(self, *_):
        if self.settle:
            GLib.source_remove(self.settle)
        self.settle = GLib.timeout_add(SETTLE_MS, self._settled)

    def _settled(self):
        self.settle = 0
        # A USB hub reset can bring the deck back on the same port while aseqdump runs on,
        # unsubscribed: any change under /dev/snd subscribes again.
        self._stop_stream()
        self._find()
        return GLib.SOURCE_REMOVE

    def _find(self):
        try:
            lister = Gio.Subprocess.new(["aseqdump", "-l"], Gio.SubprocessFlags.STDOUT_PIPE
                                        | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as error:
            log.warning("aseqdump: %s", error.message)
            self._set_port(None)
            return
        lister.communicate_utf8_async(None, self.cancel, self._listed, self.pattern)

    def _listed(self, lister, result, pattern):
        try:
            _, out, _ = lister.communicate_utf8_finish(result)
        except GLib.Error as error:
            if not error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                log.warning("aseqdump -l: %s", error.message)
            return
        if pattern != self.pattern or self.process is not None:
            return                      # the pattern changed meanwhile: its own search answers
        regex = re.compile(pattern, re.IGNORECASE)
        port = next((port for port, name in midi.parse_ports(out or "") if regex.search(name)), None)
        if port is None:
            self._set_port(None)
            return
        self.process = Gio.Subprocess.new(["aseqdump", "-p", port], Gio.SubprocessFlags.STDOUT_PIPE
                                          | Gio.SubprocessFlags.STDERR_SILENCE)
        lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
        lines.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self._line, self.process)
        self._set_port(port)

    def _line(self, lines, result, process):
        try:
            line, _ = lines.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if process is not self.process:
            return
        if line is None:                # aseqdump ended: the deck was unplugged
            self._stop_stream()
            self._set_port(None)
            self._devices_changed()     # look again after a pause, not in a loop with an aseqdump that fails
            return
        event = midi.parse_event(line)
        if event:
            self.on_event(event)
        lines.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self._line, process)

    def _stop_stream(self):
        if self.process is not None:
            self.process.force_exit()
            self.process = None

    def _set_port(self, port):
        if port != self.port:
            self.port = port
            self.on_state(port)


class ServiceWatcher:
    """Calls ``on_state(state)`` with systemd's ActiveState, "refused" (failed: the configuration was refused),
    "missing" (no unit) or "unknown" (no systemd)."""

    def __init__(self, on_state):
        self.on_state = on_state
        self.state = "unknown"
        self.refused_at = 0.0            # when the service last exited refusing its configuration, epoch seconds
        self.manager = None
        self.unit = None
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES, None,
                                  "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                                  "org.freedesktop.systemd1.Manager", None, self._manager_ready)

    def _manager_ready(self, _source, result):
        try:
            self.manager = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error as error:
            log.warning("systemd: %s", error.message)
            return self._set("unknown")
        # Without a subscriber systemd sends no PropertiesChanged for its units.
        self.manager.call("Subscribe", None, Gio.DBusCallFlags.NONE, -1, None, None)
        self.manager.call("LoadUnit", GLib.Variant("(s)", (UNIT,)), Gio.DBusCallFlags.NONE, -1, None,
                          self._unit_found)

    def _unit_found(self, manager, result):
        try:
            (path,) = manager.call_finish(result).unpack()
        except GLib.Error as error:
            log.warning("systemd LoadUnit: %s", error.message)
            return self._set("unknown")
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.systemd1",
                                  path, "org.freedesktop.systemd1.Unit", None, self._unit_ready)

    def _unit_ready(self, _source, result):
        try:
            self.unit = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error as error:
            log.warning("systemd unit: %s", error.message)
            return self._set("unknown")
        self.unit.connect("g-properties-changed", lambda *_: self._read())
        self._read()

    def _read(self):
        load = self.unit.get_cached_property("LoadState")
        active = self.unit.get_cached_property("ActiveState")
        if load is not None and load.unpack() == "not-found":
            self._set("missing")
        elif active is None:
            return
        elif active.unpack() != "failed":
            self._set(active.unpack())
        elif self.state not in ("failed", "refused"):
            # why it stopped is on the Service interface, final by the time the unit reads "failed"
            self.unit.get_connection().call(
                "org.freedesktop.systemd1", self.unit.get_object_path(), "org.freedesktop.DBus.Properties",
                "GetAll", GLib.Variant("(s)", ("org.freedesktop.systemd1.Service",)),
                GLib.VariantType("(a{sv})"), Gio.DBusCallFlags.NONE, -1, None, self._failure_read)

    def _failure_read(self, connection, result):
        try:
            (service,) = connection.call_finish(result).unpack()
        except GLib.Error as error:
            log.warning("systemd service: %s", error.message)
            service = {}
        refused = service.get("Result") == "exit-code" and service.get("ExecMainStatus") == config.EXIT_REFUSED
        active = self.unit.get_cached_property("ActiveState")
        if active is not None and active.unpack() == "failed":     # not started again meanwhile
            if refused:
                self.refused_at = service.get("ExecMainExitTimestamp", 0) / 1e6     # CLOCK_REALTIME, microseconds
            self._set("refused" if refused else "failed")

    def refused_this(self, path):
        """Whether the service refused ``path`` as it is now: the refusal came after its last change."""
        try:
            changed = os.stat(path).st_mtime
        except FileNotFoundError:
            return False                 # removed since: the service would run the defaults
        return 0 < self.refused_at and changed <= self.refused_at

    def _set(self, state):
        if state != self.state:
            self.state = state
            self.on_state(state)

    def start(self, done=None):
        self._job("StartUnit", done)

    def restart(self, done=None):
        self._job("RestartUnit", done)

    def apply(self, done=None):
        """Restart the service if it runs, so it reads the new file; nothing when it is stopped."""
        self._job("TryRestartUnit", done)

    def _job(self, method, done):
        if self.manager is None:
            if done:
                done(_("No systemd user session"))
            return

        def finished(manager, result):
            error = None
            try:
                manager.call_finish(result)
            except GLib.Error as failure:
                error = failure.message
                log.warning("systemd %s: %s", method, error)
            if done:
                done(error)
        self.manager.call(method, GLib.Variant("(ss)", (UNIT, "replace")), Gio.DBusCallFlags.NONE, -1, None,
                          finished)


def in_worker(work, done, failed):
    """Run blocking ``work()`` (OBS, a test press) off the main loop; ``done(result)`` runs back on it,
    with ``failed`` when ``work`` raised, so the pane never waits forever."""
    def run():
        try:
            result = work()
        except Exception:  # noqa: BLE001 - logged with its traceback, and the pane is told
            log.exception("window worker")
            result = failed

        def deliver():
            done(result)
            return GLib.SOURCE_REMOVE
        GLib.idle_add(deliver)
    threading.Thread(target=run, daemon=True).start()


class AppStreams:
    """Apps playing sound now, from ``pactl``; follows ``pactl subscribe`` while someone listens.

    ``on_change`` receives [(name, binary, media, icon)], or None when pactl cannot tell.
    """

    def __init__(self, on_change):
        self.on_change = on_change
        self.cancel = Gio.Cancellable()
        self.process = None
        self.pending = 0
        self.asked = 0                   # listings can overlap: only the latest one is shown
        try:
            self.process = Gio.Subprocess.new(["pactl", "subscribe"], Gio.SubprocessFlags.STDOUT_PIPE
                                              | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as error:
            log.warning("pactl subscribe: %s", error.message)
        else:
            lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
            lines.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self._line)
        self._list()

    def close(self):
        self.cancel.cancel()
        if self.pending:
            GLib.source_remove(self.pending)
        if self.process is not None:
            self.process.force_exit()

    def _line(self, lines, result):
        try:
            line, _ = lines.read_line_finish_utf8(result)
        except GLib.Error:
            return
        if line is None:
            return
        # "Event 'new' on sink-input #12": a burst of them when an app starts; list once after it
        if "sink-input" in line and not self.pending:
            self.pending = GLib.timeout_add(300, self._list)
        lines.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self._line)

    def _list(self):
        self.pending = 0
        try:
            lister = Gio.Subprocess.new(["pactl", "-f", "json", "list", "sink-inputs"],
                                        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.on_change(None)
            return GLib.SOURCE_REMOVE
        self.asked += 1
        lister.communicate_utf8_async(None, self.cancel, self._listed, self.asked)
        return GLib.SOURCE_REMOVE

    def _listed(self, lister, result, asked):
        try:
            _, out, _ = lister.communicate_utf8_finish(result)
            items = json.loads(out) if lister.get_successful() else None
        except GLib.Error as error:
            if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                return
            items = None
        except ValueError:
            items = None
        if asked != self.asked:
            return
        if not isinstance(items, list):
            self.on_change(None)
            return
        streams = []
        for item in items:
            props = item.get("properties", {}) if isinstance(item, dict) else {}
            name = props.get("application.name") or props.get("application.process.binary")
            if name:
                streams.append((name, props.get("application.process.binary") or name,
                                props.get("media.name") or "", props.get("application.icon_name")))
        self.on_change(streams)
