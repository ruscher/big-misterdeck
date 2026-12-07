"""The side pane: what the chosen control does, changed and saved on the spot.

Every change goes through the window's ``save`` (validate, write, apply), so the
pane never writes the file itself. A choice that still needs a detail (an app,
a command, an OBS scene) waits on screen until the detail is given.
"""

import re
import shlex

from gi.repository import Adw, Gtk

from .. import config, obs
from . import catalog
from .catalog import N_, _
from .live import AppStreams, in_worker

# The OBS lists an action's names come from (a scene can be a source in another scene), the list's
# title, the field's title and a note; the setting it fills is config.NAMED's.
OBS_DETAILS = {
    "obs_scene": (("GetSceneList",), N_("Scene"), N_("Scene name"), None),
    "obs_mute": (("GetInputList",), N_("Audio source"), N_("Audio source name"), None),
    "obs_source_visibility": (("GetInputList", "GetSceneList"), N_("Source"), N_("Source name"),
                              N_("Shown or hidden in the scene on air when pressed.")),
    "obs_volume": (("GetInputList",), N_("Audio source"), N_("Audio source name"), None),
}


def obs_names(action):
    """The names OBS offers for ``action``'s detail: inputs by name, then scenes as OBS lists them;
    None when OBS cannot be reached (blocking)."""
    client = obs.Client(retry=0, report=False)      # the pane says when OBS is closed
    names = []
    try:
        for request in OBS_DETAILS[action][0]:
            answer = client.request(request)
            if answer is None:
                return None
            if request == "GetSceneList":
                found = obs.scene_names(answer)
            else:
                found = sorted((item["inputName"] for item in answer.get("inputs") or [] if isinstance(item, dict)
                                and isinstance(item.get("inputName"), str) and item["inputName"]), key=str.casefold)
            names += [name for name in found if name not in names]
    finally:
        client.close()
    return names


# Widget names of the pane's controls that keep the keyboard focus across a rebuild.
FOCUS_SPOTS = {"action", "obs-list", "obs-name", "obs-reload", "command", "app", "apps-add", "test", "restore"}


def named(widget, name):
    """The first descendant of ``widget`` called ``name``, depth first."""
    child = widget.get_first_child()
    while child is not None:
        if child.get_name() == name:
            return child
        found = named(child, name)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


def default_entry(section, number):
    return config.DEFAULTS[section].get(str(number))


class Editor(Gtk.Box):
    """``window`` gives ``cfg``, ``save(section, number, entry)``, ``test(entry, done)``,
    ``app_name(id)``, ``app_icon(id)``, ``choose_app(done)`` and ``knob_percent(number)``."""

    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.section = self.number = None
        self.pending = None              # an action chosen whose detail is still missing
        self.streams = None
        self.building = False
        self.page = Adw.PreferencesPage()
        self.append(self.page)
        self.page.set_vexpand(True)
        self.groups = []
        self.position = None
        self.status = None
        self.obs_seen = {}               # the last names OBS gave per list, shown at once on a rebuild

    # --- what is shown --------------------------------------------------------------
    def show_control(self, section, number):
        self.section, self.number, self.pending = section, number, None
        self.rebuild()

    def close(self):
        """Stop following the apps playing sound (a pactl child) when the window closes."""
        if self.streams is not None:
            self.streams.close()
            self.streams = None

    def rebuild(self, status=None):
        spot = self._focus_spot()
        self.close()
        for group in self.groups:
            self.page.remove(group)
        self.groups = []
        if self.section is None or self.window.cfg is None:
            return
        self.building = True
        entry = self.pending or self.window.cfg[self.section].get(self.number, {"action": "none"})
        knob = self.section == "knobs"
        action = catalog.action_of(entry, knob=knob)
        self._head(knob)
        self._action_row(action, knob)
        if action in OBS_DETAILS:
            self._obs_detail(entry, action)
        elif action == catalog.APP:
            self._app_detail(entry)
        elif action == "command":
            self._command_detail(entry)
        elif action == "app_volume":
            self._app_volume_detail(entry)
        self._foot(entry, knob, status)
        self.building = False
        if spot:
            self._refocus(spot)

    def _focus_spot(self):
        """The name of the pane's control that has the keyboard, which a rebuild gives it back."""
        root = self.get_root()
        widget = root.get_focus() if root else None
        while widget is not None and widget is not self:
            if widget.get_name() in FOCUS_SPOTS:
                return widget.get_name()
            widget = widget.get_parent()
        return None

    def _refocus(self, spot):
        for name in (spot, "action"):     # a control gone or disabled by the change hands it to the action
            widget = named(self.page, name)
            if widget is not None and widget.is_visible() and widget.is_sensitive() and widget.grab_focus():
                return

    def _add(self, group):
        self.page.add(group)
        self.groups.append(group)
        return group

    def _head(self, knob):
        index = (catalog.KNOB_NUMBERS if knob else catalog.BUTTON_NUMBERS).index(self.number) + 1
        title = _("Knob {n}").format(n=index) if knob else _("Button {n}").format(n=index)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(Gtk.Label(label=title, css_classes=["title-2"], xalign=0, wrap=True))
        if knob:
            self.position = Gtk.Label(css_classes=["dimmed"], xalign=0, wrap=True)
            self.show_value(self.window.knob_percent(self.number))
            box.append(self.position)
        group = Adw.PreferencesGroup()
        group.add(box)
        self._add(group)

    def show_value(self, percent):
        if self.position is not None and self.section == "knobs":
            if percent is None:
                self.position.set_label(_("Turn it to see where it is"))
            else:
                self.position.set_label(_("Now at {percent}%").format(percent=percent))

    def _action_row(self, action, knob):
        actions = catalog.KNOBS if knob else catalog.BUTTONS
        ids = list(actions)
        labels = [_(label) for _icon, label in actions.values()]
        row = Adw.ComboRow(name="action", title=_("Action"), model=Gtk.StringList.new(labels))
        row.set_selected(ids.index(action))
        row.connect("notify::selected", lambda r, _p: self._action_chosen(ids[r.get_selected()]))
        group = Adw.PreferencesGroup()
        group.add(row)
        if action == "none" and not knob:
            group.set_description(_("Choose what this button does."))
        self._add(group)

    def _action_chosen(self, action):
        if self.building:
            return
        if action in (catalog.APP, "command") or action in OBS_DETAILS or action == "app_volume":
            self.pending = {"action": action}
            self.rebuild()
            return
        self._save({"action": action})

    # --- details per action ---------------------------------------------------------
    def _app_detail(self, entry):
        group = self._add(Adw.PreferencesGroup(title=_("App")))
        desktop_id = catalog.app_id(entry) if entry.get("run") else None
        if desktop_id:
            row = Adw.ActionRow(title=self.window.app_name(desktop_id), use_markup=False)
            row.add_prefix(Gtk.Image(gicon=self.window.app_icon(desktop_id), pixel_size=32))
            label = _("Change the app…")
        else:
            row = Adw.ActionRow(title=_("None chosen"))
            label = _("Choose the app…")
        button = Gtk.Button(name="app", label=label, valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _b: self.window.choose_app(self._app_chosen))
        row.add_suffix(button)
        group.add(row)

    def _app_chosen(self, desktop_id):
        self._save(catalog.app_entry(desktop_id))

    def _command_detail(self, entry):
        group = self._add(Adw.PreferencesGroup(
            title=_("Command"),
            description=_("Runs without a shell. Separate the arguments with spaces; quote one that holds spaces.")))
        row = Adw.EntryRow(name="command", title=_("Program and arguments"), show_apply_button=True)
        row.set_text(shlex.join(entry.get("run") or []))
        row.connect("apply", self._command_applied)
        group.add(row)

    def _command_applied(self, row):
        try:
            argv = shlex.split(row.get_text())
        except ValueError:
            return self._say("dialog-warning-symbolic", _("A quote is not closed."))
        if not argv:
            return self._say("dialog-warning-symbolic", _("Write the program to run."))
        self._save({"action": "command", "run": argv})

    def _obs_detail(self, entry, action):
        """A list of the names OBS has now, read again on demand, and a field to write any name."""
        lists, title, entry_title, note = OBS_DETAILS[action]
        title, entry_title, note = _(title), _(entry_title), note and _(note)
        key = config.NAMED[action][0]
        current = entry.get(key)
        group = self._add(Adw.PreferencesGroup(title="OBS Studio"))
        reload = Gtk.Button(name="obs-reload", valign=Gtk.Align.CENTER, tooltip_text=_("Read the names from OBS again"),
                            child=Adw.ButtonContent(icon_name="view-refresh-symbolic", label=_("Read again")))
        group.set_header_suffix(reload)
        combo = Adw.ComboRow(name="obs-list", title=title, visible=False)
        group.add(combo)
        written = Adw.EntryRow(name="obs-name", title=entry_title, show_apply_button=True, text=current or "")
        written.connect("apply", lambda r: self._name_given(action, key, r.get_text()))
        group.add(written)
        choices = []
        asked = [0]                       # only the latest answer counts

        def describe(text):
            group.set_description(f"{note}\n{text}" if note else text)

        def picked(row, _param):
            if self.building or row.get_selected() >= len(choices):
                return                    # filled by the window, or nothing selected
            if choices[row.get_selected()] is not None:      # OBS's own name, spaces and all
                self._save({"action": action, key: choices[row.get_selected()]})
        combo.connect("notify::selected", picked)

        def show(names):
            if names is None:
                combo.set_visible(False)
                describe(_("OBS is closed or its WebSocket server is off. Open OBS and read its names "
                           "again, or write the exact name."))
                return
            if not current:
                choices[:] = [None, *names]       # None: the prompt a list with nothing chosen starts on
            elif current in names:
                choices[:] = names
            else:
                choices[:] = [*names, current]    # a name OBS no longer has stays on the list it was chosen from
            building = self.building
            self.building = True          # filling the list is no choice of the person's
            combo.set_model(Gtk.StringList.new([_("Choose…") if name is None else name for name in choices]))
            combo.set_selected(choices.index(current) if current else 0)
            self.building = building
            combo.set_visible(True)
            describe(_("Choose from the names in the OBS open now, or write another one."))

        def listed(names, question):
            if question != asked[0] or group not in self.groups:
                return                    # a newer question, or another control is on screen by now
            self.obs_seen[lists] = names
            show(names)

        def ask(button=None):
            asked[0] += 1
            question = asked[0]
            if button is not None or lists not in self.obs_seen:
                describe(_("Asking OBS for its names…"))
            in_worker(lambda: obs_names(action), lambda names: listed(names, question), None)
        reload.connect("clicked", ask)
        if lists in self.obs_seen:
            show(self.obs_seen[lists])
        ask()

    def _name_given(self, action, key, name):
        if not name.strip():
            return self._say("dialog-warning-symbolic", _("Write the exact name."))
        self._save({"action": action, key: name.strip()})

    def _app_volume_detail(self, entry):
        apps = entry.get("apps", "")
        names = catalog.apps_in(apps)
        group = self._add(Adw.PreferencesGroup(title=_("Apps this knob controls")))
        if apps and names is None:
            row = Adw.EntryRow(title=_("Name pattern"), show_apply_button=True, text=apps)
            row.connect("apply", lambda r: self._save({"action": "app_volume", "apps": r.get_text()}))
            group.add(row)
        else:
            names = names or []
            for name in names:
                row = Adw.ActionRow(title=name, use_markup=False)
                remove = Gtk.Button(icon_name="list-remove-symbolic", valign=Gtk.Align.CENTER,
                                    css_classes=["flat", "circular"], sensitive=len(names) > 1,
                                    tooltip_text=_("Stop controlling {app}").format(app=name))
                remove.connect("clicked", lambda _b, n=name: self._set_apps([x for x in names if x != n]))
                row.add_suffix(remove)
                group.add(row)
            add = Adw.EntryRow(name="apps-add", title=_("Add by name"), show_apply_button=True)
            add.connect("apply", lambda r: r.get_text().strip() and self._set_apps([*names, r.get_text().strip()]))
            group.add(add)
        playing = self._add(Adw.PreferencesGroup(title=_("Playing sound now"),
                                                 description=_("An app shows here while it plays.")))
        rows = []

        def changed(streams):
            for row in rows:
                playing.remove(row)
            rows.clear()
            if streams is None:
                playing.set_description(_("Cannot list the apps playing now: pactl is missing or the sound "
                                          "server does not answer."))
                return
            playing.set_description(_("An app shows here while it plays."))
            for name, binary, media, icon in streams:
                row = Adw.ActionRow(title=name, subtitle=media, use_markup=False)
                row.add_prefix(Gtk.Image(icon_name=icon or "audio-x-generic-symbolic", pixel_size=32))
                if apps and re.search(apps, f"{name} {binary} {media}", re.IGNORECASE):  # as the service matches
                    row.add_suffix(Gtk.Label(label=_("Controlled"), css_classes=["dimmed"]))
                else:
                    add_button = Gtk.Button(label=_("Add"), valign=Gtk.Align.CENTER)
                    add_button.connect("clicked", lambda _b, b=binary: self._add_app(apps, names, b))
                    row.add_suffix(add_button)
                playing.add(row)
                rows.append(row)
        self.streams = AppStreams(changed)

    def _set_apps(self, names):
        self._save({"action": "app_volume", "apps": catalog.pattern_of(names)})

    def _add_app(self, apps, names, binary):
        if names is None:                 # a pattern only an expert reads: kept, the app added beside it
            self._save({"action": "app_volume", "apps": f"{apps}|{re.escape(binary)}"})
        else:
            self._set_apps([*names, binary])

    # --- foot: test, restore, what happened ---------------------------------------------
    def _foot(self, entry, knob, status):
        group = Adw.PreferencesGroup()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        buttons = Adw.WrapBox(child_spacing=8, line_spacing=8)    # a long default name wraps in a narrow pane
        action = catalog.action_of(entry, knob=knob)
        if not knob and action != "none" and not self.pending:
            test = Gtk.Button(name="test", label=_("Test now"))
            test.connect("clicked", lambda _b: self._test(entry))
            buttons.append(test)
        default = default_entry(self.section, self.number)
        current = self.window.cfg[self.section].get(self.number)
        if default:
            label = catalog.knob_label(default) if knob else catalog.button_label(default)
            restore = Gtk.Button(label=_("Back to “{action}”").format(action=label))
        else:
            restore = Gtk.Button(label=_("Leave free"))
        restore.set_name("restore")
        free = {"action": "none"}             # written by "Leave free"; the same as no entry at all
        restore.set_sensitive(bool(self.pending) or (current or free) != (default or free))
        restore.connect("clicked", lambda _b: self._save(None))
        buttons.append(restore)
        box.append(buttons)
        self.status = Gtk.Box(spacing=8, visible=False)
        self.status_icon = Gtk.Image()
        self.status_text = Gtk.Label(css_classes=["caption"], wrap=True, xalign=0, selectable=True)
        self.status.append(self.status_icon)
        self.status.append(self.status_text)
        box.append(self.status)
        group.add(box)
        self._add(group)
        if status:
            self._say(*status)

    def _say(self, icon, text):
        self.status_icon.set_from_icon_name(icon)
        self.status_text.set_label(text)
        self.status.set_visible(True)
        self.status.announce(text, Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def _save(self, entry):
        self.pending = None
        self.window.save(self.section, self.number, entry)

    def _test(self, entry):
        action = catalog.action_of(entry)

        def run(_dialog=None, response="press"):
            if response != "press":
                return
            self._say("content-loading-symbolic", _("Testing…"))
            shown = (self.section, self.number)
            self.window.test(entry, lambda outcome: shown == (self.section, self.number) and self._said(outcome))
        if action not in catalog.ASK_BEFORE_TEST:
            return run()
        dialog = Adw.AlertDialog(heading=_(catalog.ASK_BEFORE_TEST[action]),
                                 body=_("The test presses the button in OBS for real, just like the deck would."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("press", _("Press it"))
        dialog.set_response_appearance("press", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", run)
        dialog.present(self)

    def _said(self, outcome):
        ok, detail = outcome
        if ok:
            self._say("object-select-symbolic", _("Test: it worked."))
        else:
            self._say("dialog-warning-symbolic", _("Test failed: {why}").format(why=detail))

    def saved(self, icon, text):
        """The window's answer to a save: rebuild for the new value and say what happened."""
        self.rebuild((icon, text))

