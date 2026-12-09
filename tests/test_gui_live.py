import pytest

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from bigmisterdeck.gui.live import ServiceWatcher  # noqa: E402


class Unit:
    def __init__(self, active):
        self.active = active

    def get_cached_property(self, name):
        return GLib.Variant("s", self.active) if name == "ActiveState" else None


class Connection:
    """systemd's answer to Properties.GetAll on org.freedesktop.systemd1.Service, or its error."""

    def __init__(self, service):
        self.service = service

    def call_finish(self, _result):
        if self.service is None:
            raise GLib.Error("org.freedesktop.DBus.Error.NoReply")
        return GLib.Variant("(a{sv})", ({key: GLib.Variant(kind, value)
                                         for key, (kind, value) in self.service.items()},))


def watcher(active):
    states = []
    watch = ServiceWatcher.__new__(ServiceWatcher)
    watch.on_state, watch.state, watch.unit = states.append, "active", Unit(active)
    return watch, states


# systemd.exec(5): Result is "exit-code" for a non-zero exit, "signal" when killed; ExecMainStatus is the
# exit code or the signal number. The service exits with 2 only when it refuses its configuration.
@pytest.mark.parametrize("service, expected", [
    ({"Result": ("s", "exit-code"), "ExecMainStatus": ("i", 2)}, "refused"),
    ({"Result": ("s", "exit-code"), "ExecMainStatus": ("i", 1)}, "failed"),
    ({"Result": ("s", "signal"), "ExecMainStatus": ("i", 2)}, "failed"),
    (None, "failed"),
])
def test_failed_service_reason(service, expected):
    watch, states = watcher("failed")
    watch._failure_read(Connection(service), None)
    assert states == [expected]


def test_restarted_before_reason_arrives():
    watch, states = watcher("activating")
    watch._failure_read(Connection({"Result": ("s", "exit-code"), "ExecMainStatus": ("i", 2)}), None)
    assert states == []
