import os

import pytest

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from bigmisterdeck.gui.live import ServiceWatcher  # noqa: E402

REFUSED = {"Result": ("s", "exit-code"), "ExecMainStatus": ("i", 2),
           "ExecMainExitTimestamp": ("t", 1_700_000_000_500_000)}


class Connection:
    """The session bus: records calls; answers Properties.GetAll on the Service interface, or fails."""

    def __init__(self, service=None):
        self.service, self.calls = service, []

    def call(self, *args):
        self.calls.append(args)

    def call_finish(self, _result):
        if self.service is None:
            raise GLib.Error("org.freedesktop.DBus.Error.NoReply")
        return GLib.Variant("(a{sv})", ({key: GLib.Variant(kind, value)
                                         for key, (kind, value) in self.service.items()},))


class Unit:
    def __init__(self, active, connection, load="loaded"):
        self.properties = {"ActiveState": active, "LoadState": load}
        self.connection = connection

    def get_cached_property(self, name):
        return GLib.Variant("s", self.properties[name])

    def get_connection(self):
        return self.connection

    def get_object_path(self):
        return "/org/freedesktop/systemd1/unit/big_2dmisterdeck_2eservice"


def watcher(active, state="active", service=None, load="loaded"):
    states = []
    watch = ServiceWatcher.__new__(ServiceWatcher)
    watch.on_state, watch.state, watch.refused_at = states.append, state, 0.0
    watch.unit = Unit(active, Connection(service), load)
    return watch, states


# org.freedesktop.systemd1(5): Result is "exit-code" for a non-zero exit and "signal" when killed;
# ExecMainStatus is the exit code or the signal number. The service exits with 2 only on a refused configuration.
@pytest.mark.parametrize("service, expected", [
    (REFUSED, "refused"),
    ({**REFUSED, "ExecMainStatus": ("i", 1)}, "failed"),
    ({**REFUSED, "Result": ("s", "signal")}, "failed"),
    (None, "failed"),
])
def test_failed_service_reason(service, expected):
    watch, states = watcher("failed", service=service)
    watch._failure_read(watch.unit.connection, None)
    assert states == [expected]


def test_refusal_time_recorded():
    watch, _ = watcher("failed", service=REFUSED)
    watch._failure_read(watch.unit.connection, None)
    assert watch.refused_at == 1_700_000_000.5


def test_restarted_before_reason_arrives():
    watch, states = watcher("activating", service=REFUSED)
    watch._failure_read(watch.unit.connection, None)
    assert states == []


@pytest.mark.parametrize("state, asks", [("active", 1), ("failed", 0), ("refused", 0)])
def test_reason_asked_once_per_failure(state, asks):
    watch, _ = watcher("failed", state=state)
    watch._read()
    assert len(watch.unit.connection.calls) == asks


@pytest.mark.parametrize("load, active, expected", [("not-found", "inactive", "missing"),
                                                     ("loaded", "activating", "activating")])
def test_unit_state_passed_on(load, active, expected):
    watch, states = watcher(active, state="unknown", load=load)
    watch._read()
    assert states == [expected] and watch.unit.connection.calls == []


@pytest.mark.parametrize("refused_at, mtime, expected", [
    (1000.0, 900.0, True),       # refused after the last change: this version
    (1000.0, 1000.0, True),
    (1000.0, 1100.0, False),     # changed after the refusal: not read yet
    (0.0, 900.0, False),         # no refusal time known
    (1000.0, None, False),       # file removed since
])
def test_refusal_of_current_file(tmp_path, refused_at, mtime, expected):
    path = tmp_path / "config.toml"
    if mtime is not None:
        path.write_text("", encoding="utf-8")
        os.utime(path, (mtime, mtime))
    watch, _ = watcher("failed", state="refused")
    watch.refused_at = refused_at
    assert watch.refused_this(path) is expected
