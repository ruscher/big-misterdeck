"""The main window: the deck, its editor, and the state of the deck and the service."""

import logging
import os

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .. import __version__, actions, config, midi
from .. import obs as obs_ws
from . import catalog
from .catalog import _
from .configfile import ChangedOutside, ConfigFile
from .deck import DeckView
from .editor import Editor
from .live import DeckWatcher, ServiceWatcher, in_worker

log = logging.getLogger("big-misterdeck")
APP_ID = "io.github.ruscher.bigmisterdeck"
PREFS_DELAY_MS = 600            # a spin button sends a value per click: write once they settle

CSS = """
.deck { padding: 24px; border-radius: var(--r-window, 15px); background-color: var(--view-bg-color);
        box-shadow: inset 0 0 0 1px var(--card-shade-color); }
.deck-page { margin: 24px; }
/* Themes without libadwaita's .sidebar-pane rules leave the collapsed editor see-through. */
.editor-pane { background-color: var(--sidebar-bg-color); }
.deck-key { min-width: 104px; min-height: 80px; padding: 8px; }
/* room for two lines of label, as on the keys: a height that follows the label's width makes GTK warn */
.dial-tile { min-width: 104px; min-height: 100px; padding: 8px 4px; }
/* Four columns around the 64 px dial still fit the 360 px minimum window. */
.narrow .deck-page { margin: 12px; }
.narrow .deck { padding: 12px; }
.narrow .deck-key, .narrow .dial-tile { min-width: 60px; padding: 4px 2px; }
.deck-key:checked, .dial-tile:checked { box-shadow: inset 0 0 0 2px var(--accent-bg-color); }
.deck-key.live, .dial-tile.live {
  background-color: var(--accent-container, color-mix(in srgb, var(--accent-bg-color) 15%, transparent));
  color: var(--on-accent-container, var(--accent-color)); }
.deck-alert { padding: 12px 16px; border-radius: var(--r-card, 12px);
  background-color: color-mix(in srgb, var(--warning-bg-color) 10%, var(--card-bg-color));
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--warning-bg-color) 35%, transparent); }
.deck-alert > image { padding: 8px; border-radius: var(--r-pill, 9999px); background-color: var(--warning-bg-color);
  color: var(--warning-fg-color); }
.broken image.icon { color: var(--error-color); }
"""

N_ = catalog.N_
SERVICE_WORDS = {
    "active": N_("service running"), "reloading": N_("service running"), "activating": N_("service starting"),
    "deactivating": N_("service stopping"), "inactive": N_("service stopped"), "failed": N_("service stopped"),
    "refused": N_("service stopped"), "missing": N_("service not installed"),
}


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Big MisteRdeck", default_width=1200, default_height=680)
        self.set_size_request(360, 480)
        self.file = ConfigFile()
        self.cfg = None
        self.error = None
        self.port = False                    # False: not looked yet; None: not found
        self.service = "unknown"
        self.values = {}                      # knob number -> last position read, 0-100
        self.prefs_timer = 0
        self.prefs_write = None               # the open Preferences' pending write, run when the timer fires
        self.app_names = {}

        self.title = Adw.WindowTitle(title="Big MisteRdeck")
        header = Adw.HeaderBar(title_widget=self.title)
        menu = Gio.Menu()
        menu.append(_("Preferences"), "win.preferences")
        menu.append(_("Open the configuration file"), "win.open-config")
        menu.append(_("About Big MisteRdeck"), "win.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text=_("Main menu"), primary=True))
        self.banner = Adw.Banner(button_label=_("Start"))
        self.banner.connect("button-clicked", lambda _b: self.services.start())

        self.deck = DeckView(self._selected)
        self.alert = self._alert()
        hint = Gtk.Label(label=_("Press a button or turn a knob on the deck to find it here."),
                         css_classes=["caption", "dimmed"], wrap=True, justify=Gtk.Justification.CENTER)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, halign=Gtk.Align.CENTER,
                       css_classes=["deck-page"])
        for child in (self.alert, self.deck, hint):
            page.append(child)
        self.editor = Editor(self)
        self.split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END, max_sidebar_width=380,
                                          min_sidebar_width=320, sidebar_width_fraction=0.32)
        self.split.set_content(Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER))
        sidebar = Adw.ToolbarView(content=self.editor, css_classes=["editor-pane"])
        # Shown only while the pane covers the deck: the window's own header keeps the window controls.
        self.sidebar_header = Adw.HeaderBar(show_title=False, visible=False, show_start_title_buttons=False,
                                            show_end_title_buttons=False)
        back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Back to the deck"))
        back.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to the deck")])
        back.connect("clicked", self._back_to_deck)
        self.sidebar_header.pack_start(back)
        sidebar.add_top_bar(self.sidebar_header)
        self.split.set_sidebar(sidebar)

        self.broken = Adw.StatusPage(icon_name="dialog-error-symbolic", title=_("The configuration file has an error"))
        self.broken.add_css_class("broken")
        buttons = Adw.WrapBox(child_spacing=12, line_spacing=12, align=0.5)
        for label, handler, classes in ((_("Start from the defaults"), self._set_aside, ["pill", "suggested-action"]),
                                        (_("Open the file"), lambda *_: self._open_config(), ["pill"]),
                                        (_("Copy the error"), self._copy_error, ["pill"])):
            button = Gtk.Button(label=label, css_classes=classes)
            button.connect("clicked", handler)
            buttons.append(button)
        self.broken.set_child(buttons)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.split, "deck")
        self.stack.add_named(self.broken, "broken")

        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        self.set_content(view)

        # Only the last matching breakpoint applies, so the narrow one repeats the collapse.
        collapsed = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 760sp"))
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 560sp"))
        for breakpoint in (collapsed, narrow):
            breakpoint.add_setter(self.split, "collapsed", True)
            breakpoint.add_setter(self.sidebar_header, "visible", True)
            self.add_breakpoint(breakpoint)
        for grid in self.deck.rows:
            narrow.add_setter(grid, "column-spacing", 8)
            narrow.add_setter(grid, "row-spacing", 8)
        narrow.connect("apply", lambda _b: self.add_css_class("narrow"))
        narrow.connect("unapply", lambda _b: self.remove_css_class("narrow"))

        for name, handler in (("preferences", self._preferences), ("open-config", lambda *_: self._open_config()),
                              ("about", self._about)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)

        self.watcher = DeckWatcher(self._deck_state, self._deck_event)
        self.services = ServiceWatcher(self._service_state)
        self.monitor = Gio.File.new_for_path(self.file.file).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", self._file_changed)
        self.connect("close-request", self._closing)
        self._load()
        self.deck.select("buttons", 1)
        self._show_state()

    # --- configuration --------------------------------------------------------------
    def _load(self):
        try:
            self.file.load()
        except (config.ConfigError, OSError) as error:
            self.error = str(error)
            self.broken.set_description(_("The service does not start with this file. “Start from the defaults” "
                                          "keeps a copy of it first.") + "\n\n" + self.error)
            self.stack.set_visible_child_name("broken")
            self._show_state()
            return
        self.error = None
        self.cfg = self.file.cfg
        self.stack.set_visible_child_name("deck")
        self.deck.show_config(self.cfg, self.app_name, self.app_icon)
        self.watcher.watch(self.cfg["device"]["match"])
        self.editor.rebuild()
        self._show_state()

    def _file_changed(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                     Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN,
                     Gio.FileMonitorEvent.RENAMED) and self.file.changed_outside():
            self._load()
            self._retry_refused()

    def save(self, section, number, entry):
        try:
            self.file.set_control(section, number, entry)
        except ChangedOutside:
            self._load()
            self.editor.rebuild(("dialog-warning-symbolic", _("Not saved: the file changed outside the window. "
                                                              "It was read again, choose once more.")))
            return
        except (config.ConfigError, OSError) as error:
            self.editor.rebuild(("dialog-warning-symbolic", _("Not saved: {why}").format(why=error)))
            return
        self.cfg = self.file.cfg
        self.deck.show_config(self.cfg, self.app_name, self.app_icon)
        self._apply(self.editor.saved)

    def _apply(self, report):
        running = self.service in ("active", "reloading", "activating")
        if running or self.service == "refused":
            report("content-loading-symbolic", _("Saved. Restarting the service…"))
            # held so a save flushed as the window closes still reaches systemd before the app quits
            app = self.get_application()
            app.hold()

            def done(error):
                app.release()
                if error:
                    report("dialog-warning-symbolic", _("Saved, but the service did not restart: {why}").format(
                        why=error))
                else:
                    report("object-select-symbolic", _("Saved. The service already uses it."))
            # a service that refused the previous file starts again with this one
            (self.services.apply if running else self.services.restart)(done)
        elif self.service in ("inactive", "failed"):
            report("dialog-warning-symbolic", _("Saved. It applies when the service starts."))
        else:
            report("object-select-symbolic", _("Saved."))

    def _set_aside(self, _button):
        try:
            copy = self.file.set_aside()
        except (config.ConfigError, OSError) as error:
            self.broken.set_description(str(error))
            return
        log.info("broken configuration kept as %s", copy)
        self._load()
        self.services.restart()

    def _copy_error(self, _button):
        Gdk.Display.get_default().get_clipboard().set(self.error or "")

    def _open_config(self):
        try:
            self.file.create()
        except ChangedOutside:
            pass                          # an editor created it meanwhile: that one opens
        except OSError as error:
            log.warning("%s", error)
            return
        Gtk.FileLauncher.new(Gio.File.new_for_path(self.file.file)).launch(self, None, None)

    # --- the deck and the service ---------------------------------------------------
    def _selected(self, section, number):
        self.editor.show_control(section, number)
        self.split.set_show_sidebar(True)

    def _back_to_deck(self, _button):
        self.split.set_show_sidebar(False)
        self.deck.tiles[self.editor.section, self.editor.number].grab_focus()

    def knob_percent(self, number):
        return self.values.get(number)

    def _deck_event(self, event):
        if self.cfg is None:
            return
        if event.kind == midi.CONTROL and event.number in catalog.KNOB_NUMBERS:
            percent = actions.knob_percent(event.value, 100, self.cfg["behaviour"]["invert"])
            self.values[event.number] = percent
            self.deck.show_value(event.number, percent)
            self.deck.flash("knobs", event.number)
            if self.editor.number == event.number:
                self.editor.show_value(percent)
        elif event.kind == midi.NOTE_ON and event.number in catalog.BUTTON_NUMBERS:
            self.deck.flash("buttons", event.number)

    def _deck_state(self, port):
        self.port = port
        if port is None:
            self.values.clear()
            self.deck.forget_values()
        self._show_state()

    def _service_state(self, state):
        self.service = state
        self._show_state()
        self._retry_refused()

    def _retry_refused(self):
        """Restart a service that refused the file before its last change: it has not read this one."""
        if self.service != "refused" or self.error:
            return
        try:
            changed = os.stat(self.file.file).st_mtime
        except FileNotFoundError:
            changed = float("inf")           # removed since: the defaults apply now
        if self.services.refused_at and changed > self.services.refused_at:
            self.services.restart()

    def _show_state(self):
        if self.error:
            self.title.set_subtitle(_("Configuration error"))
        else:
            deck = {False: _("Looking for the deck…"), None: _("Deck not found")}.get(self.port, _("Deck connected"))
            words = SERVICE_WORDS.get(self.service)
            self.title.set_subtitle(f"{deck} · {_(words)}" if words else deck)
        self.lookup_action("preferences").set_enabled(not self.error)
        self.alert.set_visible(self.port is None)
        self.deck.set_opacity(0.55 if self.port is None else 1.0)
        if self.service in ("inactive", "failed"):
            self.banner.set_title(_("The service is stopped: the deck does nothing now"))
            self.banner.set_button_label(_("Start"))
            self.banner.set_revealed(True)
        elif self.service == "refused" and self.error:
            self.banner.set_title(_("The service stopped: the configuration file has an error"))
            self.banner.set_button_label(None)
            self.banner.set_revealed(True)
        elif self.service == "refused":
            self.banner.set_title(_("The service refuses this configuration: an older Big MisteRdeck runs in its "
                                    "place. Remove it with uninstall.sh"))
            self.banner.set_button_label(_("Start"))
            self.banner.set_revealed(True)
        elif self.service == "missing":
            self.banner.set_title(_("The service is not installed for this user: the deck does nothing now"))
            self.banner.set_button_label(None)
            self.banner.set_revealed(True)
        else:
            self.banner.set_revealed(False)

    def _alert(self):
        box = Gtk.Box(spacing=12, css_classes=["deck-alert"], visible=False)
        box.append(Gtk.Image(icon_name="dialog-warning-symbolic", valign=Gtk.Align.CENTER))
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        words.append(Gtk.Label(label=_("Deck not found"), css_classes=["heading"], xalign=0))
        words.append(Gtk.Label(label=_("Check the USB cable. The window notices when the deck is back, and you "
                                       "can set it up meanwhile."), wrap=True, xalign=0, max_width_chars=60))
        box.append(words)
        box.update_property([Gtk.AccessibleProperty.LABEL], [_("Deck not found")])
        return box

    # --- apps ---------------------------------------------------------------------
    def _app_info(self, desktop_id):
        try:
            return Gio.DesktopAppInfo.new(f"{desktop_id}.desktop")
        except TypeError:                 # PyGObject: no such desktop entry
            return None

    def app_name(self, desktop_id):
        if desktop_id not in self.app_names:
            info = self._app_info(desktop_id)
            self.app_names[desktop_id] = info.get_name() if info else desktop_id
        return self.app_names[desktop_id]

    def app_icon(self, desktop_id):
        info = self._app_info(desktop_id)
        icon = info.get_icon() if info else None
        return icon or Gio.ThemedIcon.new("application-x-executable")

    def choose_app(self, done):
        AppChooser(done).present(self)

    # --- test presses ---------------------------------------------------------------
    def test(self, entry, done):
        """Press a button for real, off the main loop; ``done((ok, why))``."""
        behaviour = self.cfg["behaviour"]

        def press():
            messages = Capture()
            log.addHandler(messages)
            client = obs_ws.Client(retry=0, report=False)
            try:
                if entry.get("action") in obs_ws.ACTIONS and not client.connected():
                    return False, _("OBS is closed, its WebSocket server is off or the password is wrong.")
                outcome = actions.press(entry, actions.Audio(), behaviour, obs=client)
            finally:
                client.close()
                log.removeHandler(messages)
            # the actions log in English: their words are quoted, never passed off as the window's
            return outcome.ok, _("the action reported “{message}”").format(message=messages.last or outcome.text)
        in_worker(press, done, (False, _("the window hit an error; the details are in its log")))

    # --- preferences ----------------------------------------------------------------
    def _preferences(self, *_args):
        behaviour, device = self.cfg["behaviour"], self.cfg["device"]
        dialog = Adw.PreferencesDialog(title=_("Preferences"))
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        top = Adw.SpinRow.new_with_range(1, 150, 5)
        top.set_title(_("Highest volume of the knobs (%)"))
        top.set_subtitle(_("Above 100% the sound may distort"))
        top.set_value(behaviour["max_volume"])
        step = Adw.SpinRow.new_with_range(1, 50, 1)
        step.set_title(_("How much each press changes the volume (%)"))
        step.set_subtitle(_("On the raise and lower volume buttons"))
        step.set_value(behaviour["step"])
        invert = Adw.SwitchRow(title=_("Knobs work backwards"),
                               subtitle=_("For when turning right lowers the sound"), active=behaviour["invert"])
        advanced = Adw.ExpanderRow(title=_("Advanced"), subtitle=_("Another MIDI device and updates per second"))
        match = Adw.EntryRow(title=_("MIDI device name (alternatives separated by |)"), show_apply_button=True,
                             text=device["match"])
        rate = Adw.SpinRow.new_with_range(1, 100, 1)
        rate.set_title(_("Updates per second"))
        rate.set_subtitle(_("For each knob; fewer use less processor"))
        rate.set_value(behaviour["rate_hz"])
        advanced.add_row(match)
        advanced.add_row(rate)
        for row in (top, step, invert, advanced):
            group.add(row)
        page.add(group)
        dialog.add(page)

        # Only the settings changed here are written: the rows may be older than an edit made in an editor.
        reads = {"max_volume": lambda: int(top.get_value()), "step": lambda: int(step.get_value()),
                 "rate_hz": lambda: int(rate.get_value()), "invert": invert.get_active}
        touched = set()

        def changed(_row, _param, key):
            touched.add(key)
            if self.prefs_timer:
                GLib.source_remove(self.prefs_timer)
            self.prefs_timer = GLib.timeout_add(PREFS_DELAY_MS, write)

        def write():
            self.prefs_timer = 0
            values = {key: reads[key]() for key in touched}
            touched.clear()
            self._save_values(dialog, "behaviour", values)
            return GLib.SOURCE_REMOVE
        self.prefs_write = write
        for row, key in ((top, "max_volume"), (step, "step"), (rate, "rate_hz")):
            row.connect("notify::value", changed, key)
        invert.connect("notify::active", changed, "invert")
        match.connect("apply", self._match_applied, dialog)
        dialog.connect("closed", lambda _d: self._flush_preferences())
        dialog.present(self)

    def _match_applied(self, row, dialog):
        if not row.get_text().strip():
            return self._prefs_error(dialog, _("Write the device name, or part of it."))
        self._save_values(dialog, "device", {"match": row.get_text()})

    def _flush_preferences(self):
        """A change still waiting for its timer is written now: closing must not drop it."""
        if self.prefs_timer:
            GLib.source_remove(self.prefs_timer)
            self.prefs_write()

    def _save_values(self, dialog, section, values):
        try:
            self.file.set_values(section, values)
        except ChangedOutside:
            self._load()
            return self._prefs_error(dialog, _("The file changed outside the window. It was read again, "
                                               "change the preference once more."))
        except (config.ConfigError, OSError) as error:
            return self._prefs_error(dialog, str(error))
        self.cfg = self.file.cfg
        self.watcher.watch(self.cfg["device"]["match"])
        self._apply(lambda *_: None)

    def _prefs_error(self, dialog, why):
        log.warning("preferences not saved: %s", why)
        alert = Adw.AlertDialog(heading=_("Not saved"), body=why)
        alert.add_response("close", _("Close"))
        # a write flushed as the dialog closes has only the window left to show it on
        alert.present(dialog if dialog.get_root() else self)

    def _about(self, *_args):
        about = Adw.AboutDialog(application_name="Big MisteRdeck", application_icon=APP_ID, version=__version__,
                                developer_name="Rafael Ruscher", license_type=Gtk.License.GPL_3_0,
                                website="https://github.com/ruscher/big-misterdeck",
                                issue_url="https://github.com/ruscher/big-misterdeck/issues",
                                comments=_("Volume knobs, media buttons and OBS controls for the MisteRdeck."))
        about.add_credit_section(_("Hardware"), ["MisteR_ofcl https://www.printables.com/model/134529-misterdeck"])
        about.present(self)

    def _closing(self, *_args):
        self._flush_preferences()
        self.watcher.close()
        self.editor.close()
        self.monitor.cancel()
        return False


class Capture(logging.Handler):
    """The last warning logged during a test press: why it failed, in the backend's words."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.last = None

    def emit(self, record):
        self.last = record.getMessage()


class AppChooser(Adw.Dialog):
    """The installed apps, searchable; ``done(desktop_id)`` with the one chosen."""

    def __init__(self, done):
        super().__init__(title=_("Choose the app"), content_width=420, content_height=560)
        self.done = done
        self.search = Gtk.SearchEntry(placeholder_text=_("Search apps"))
        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        apps = sorted((info for info in Gio.AppInfo.get_all() if info.should_show() and info.get_id()),
                      key=lambda info: info.get_name().casefold())
        for info in apps:
            row = Adw.ActionRow(title=info.get_name(), subtitle=info.get_description() or "", activatable=True,
                                subtitle_lines=1, use_markup=False)
            row.add_prefix(Gtk.Image(gicon=info.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                                     pixel_size=32))
            row.app_id = info.get_id()
            row.words = f"{info.get_name()} {' '.join(info.get_keywords() or [])}".casefold()
            row.connect("activated", self._chosen)
            self.list.append(row)
        self.list.set_filter_func(lambda row: self.search.get_text().casefold() in row.words)
        self.search.connect("search-changed", lambda _e: self.list.invalidate_filter())
        self.search.connect("activate", self._first)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=24,
                      margin_start=24, margin_end=24)
        box.append(self.search)
        box.append(self.list)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box, vexpand=True,
                                                          hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.set_focus(self.search)

    def _chosen(self, row):
        self.done(row.app_id)
        self.close()

    def _first(self, _entry):
        row = self.list.get_first_child()
        while row is not None and not row.get_child_visible():
            row = row.get_next_sibling()
        if row is not None:
            self._chosen(row)
