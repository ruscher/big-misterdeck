"""The deck drawn as it sits on the desk: four knobs over twelve keys.

Every control is a toggle button of one group, so selecting one is a radio
choice that keyboards and screen readers already know; a knob's arc is a small
drawn widget inside its button, which carries the name and the value.
"""

import math

from gi.repository import Adw, GLib, Gsk, Gtk, Pango

from . import catalog
from .catalog import _

FLASH_MS = 300
ARC_START, ARC_SWEEP = 135.0, 270.0     # degrees, clockwise from the lower left (screen y grows down)


class Dial(Gtk.Widget):
    """A knob's position as an arc; ``percent`` None = not read yet."""

    __gtype_name__ = "BigMisterdeckDial"
    SIZE, WIDTH = 64, 6.0

    def __init__(self):
        super().__init__()
        self.percent = None
        self.set_size_request(self.SIZE, self.SIZE)
        self.label = Gtk.Label(css_classes=["numeric", "heading"])
        self.label.set_parent(self)
        self.set_layout_manager(Gtk.BinLayout())
        self.set_percent(None)
        Adw.StyleManager.get_default().connect("notify::accent-color", lambda *_: self.queue_draw())

    def set_percent(self, percent):
        if percent == self.percent and self.label.get_label():
            return
        self.percent = percent
        self.label.set_label("–" if percent is None else f"{percent}%")
        self.queue_draw()

    def do_snapshot(self, snapshot):
        size = min(self.get_width(), self.get_height())
        radius = (size - self.WIDTH) / 2
        centre = (self.get_width() / 2, self.get_height() / 2)
        track = self.get_color()
        track.alpha = 0.18
        self._arc(snapshot, centre, radius, ARC_SWEEP, track)
        if self.percent:
            accent = Adw.StyleManager.get_default().get_accent_color_rgba()
            self._arc(snapshot, centre, radius, ARC_SWEEP * min(self.percent, 100) / 100, accent)
        self.snapshot_child(self.label, snapshot)

    def _arc(self, snapshot, centre, radius, sweep, color):
        def point(degrees):
            angle = math.radians(degrees)
            return centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle)
        builder = Gsk.PathBuilder.new()
        builder.move_to(*point(ARC_START))
        builder.svg_arc_to(radius, radius, 0, sweep > 180, True, *point(ARC_START + sweep))
        stroke = Gsk.Stroke.new(self.WIDTH)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        snapshot.append_stroke(builder.to_path(), stroke, color)


class Tile(Gtk.ToggleButton):
    """One control: its number in the corner, an icon or dial, and what it does."""

    def __init__(self, kind, number, index):
        super().__init__(css_classes=["deck-key" if kind == "buttons" else "dial-tile"])
        self.kind, self.number, self.index = kind, number, index
        self.flash_id = 0
        self.title = ""
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        if kind == "buttons":
            self.icon = Gtk.Image(pixel_size=24)
            body.append(self.icon)
            self.dial = None
        else:
            self.dial = Dial()
            self.dial.set_halign(Gtk.Align.CENTER)
            body.append(self.dial)
        self.text = Gtk.Label(css_classes=["caption"], wrap=True, lines=2, justify=Gtk.Justification.CENTER,
                              wrap_mode=Pango.WrapMode.WORD_CHAR, ellipsize=Pango.EllipsizeMode.END,
                              max_width_chars=14)
        body.append(self.text)
        corner = Gtk.Label(label=str(index), css_classes=["caption", "numeric", "dimmed"],
                           halign=Gtk.Align.START, valign=Gtk.Align.START)
        overlay = Gtk.Overlay(child=body)
        overlay.add_overlay(corner)
        self.set_child(overlay)

    def show(self, title, icon=None, free=False):
        """``icon``: a symbolic icon name, or the app's own Gio.Icon for an app button."""
        self.title = title
        self.text.set_label(title)
        self.text.set_css_classes(["caption", "dimmed"] if free else ["caption"])
        if isinstance(icon, str):
            self.icon.set_from_icon_name(icon)
        elif icon is not None:
            self.icon.set_from_gicon(icon)
        self._name()

    def set_percent(self, percent):
        if self.dial.percent != percent:
            self.dial.set_percent(percent)
            self._name()

    def _name(self):
        if self.kind == "buttons":
            name = _("Button {n}: {action}").format(n=self.index, action=self.title)
        elif self.dial.percent is None:
            name = _("Knob {n}: {action}").format(n=self.index, action=self.title)
        else:
            name = _("Knob {n}: {action}, {percent}%").format(n=self.index, action=self.title,
                                                              percent=self.dial.percent)
        self.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.set_tooltip_text(name)

    def flash(self):
        self.add_css_class("live")
        if self.flash_id:
            GLib.source_remove(self.flash_id)
        self.flash_id = GLib.timeout_add(FLASH_MS, self._unflash)

    def _unflash(self):
        self.flash_id = 0
        self.remove_css_class("live")
        return GLib.SOURCE_REMOVE


class DeckView(Gtk.Box):
    """Calls ``on_select(kind, number)`` when a control is chosen by click, keyboard or the deck itself."""

    def __init__(self, on_select):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=24, css_classes=["deck"],
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
        self.on_select = on_select
        self.tiles = {}
        self.rows = []
        self.update_property([Gtk.AccessibleProperty.LABEL], [_("Deck controls")])
        group = None
        for kind, numbers, rows in catalog.LAYOUT:
            grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True, css_classes=["deck-row"])
            for row, line in enumerate(rows):
                for column, number in enumerate(line):
                    tile = Tile(kind, number, numbers.index(number) + 1)
                    if group is None:
                        group = tile
                    else:
                        tile.set_group(group)
                    tile.connect("clicked", self._clicked)
                    grid.attach(tile, column, row, 1, 1)
                    self.tiles[kind, number] = tile
            self.append(grid)
            self.rows.append(grid)

    def _clicked(self, tile):
        # "clicked", not "toggled": a key chosen again stays active and toggles nothing, yet must show its pane
        self.on_select(tile.kind, tile.number)

    def select(self, kind, number):
        self.tiles[kind, number].set_active(True)
        self.on_select(kind, number)

    def show_config(self, cfg, app_name, app_icon):
        """Labels and icons from the validated config; ``app_name``/``app_icon(desktop_id)`` for app buttons."""
        for (kind, number), tile in self.tiles.items():
            entry = cfg[kind].get(number, {"action": "none"})
            if kind == "knobs":
                tile.show(catalog.knob_label(entry), free=entry["action"] == "none")
                continue
            action = catalog.action_of(entry)
            if action == catalog.APP:
                desktop_id = catalog.app_id(entry)
                tile.show(catalog.button_label(entry, app_name(desktop_id)), app_icon(desktop_id))
            else:
                tile.show(catalog.button_label(entry), catalog.BUTTONS[action][0], free=action == "none")

    def show_value(self, number, percent):
        tile = self.tiles.get(("knobs", number))
        if tile:
            tile.set_percent(percent)

    def forget_values(self):
        for number in catalog.KNOB_NUMBERS:
            self.tiles["knobs", number].set_percent(None)

    def flash(self, kind, number):
        tile = self.tiles.get((kind, number))
        if tile:
            tile.flash()
            if not tile.get_active():
                tile.set_active(True)
                self.on_select(kind, number)
