#!/usr/bin/env python3
"""ArchBord's calendar popup, opened from the Waybar clock."""

import calendar
from datetime import date
import subprocess
import sys

MONTHS = (
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)
MONTH_LABELS = ("янв", "февр", "март", "апр", "май", "июнь", "июль", "авг", "сент", "окт", "нояб", "дек")
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
GRID_SPACING = 6
DAY_CELL_WIDTH = 42
MONTH_CELL_WIDTH = 106
GRID_WIDTH = len(WEEKDAYS) * DAY_CELL_WIDTH + (len(WEEKDAYS) - 1) * GRID_SPACING
WEEK_ROWS = 6

CSS = b"""
window.archbord-calendar { background-color: transparent; }
.calendar-card {
    background-color: #171717;
    border: 1px solid #444444;
    border-radius: 15px;
    color: #f5f5f5;
    padding: 18px 22px;
    font-family: "Inter", sans-serif;
    font-size: 15px;
    font-feature-settings: "tnum";
}
.calendar-card button {
    background-image: none;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #f5f5f5;
    box-shadow: none;
    text-shadow: none;
    padding: 0;
}
.calendar-card button:hover, .calendar-card button:focus {
    background-color: #292929;
    border-color: #444444;
}
.calendar-card .month-title { font-size: 18px; font-weight: 700; }
.calendar-card .month-title.picker-open { background-color: #242424; }
.calendar-card .weekday { color: #a4a4a4; font-weight: 600; }
.calendar-card .today { color: #a4a4a4; font-size: 14px; }
.calendar-card button.current-day { border-color: #ff474b; }
.calendar-card button.selected {
    background-color: #ff474b;
    color: #171717;
    font-weight: 700;
}
"""


class MonthView:
    def __init__(self, today=None):
        self.today = today or date.today()
        self.go_to_today()

    @property
    def heading(self):
        if self.picker_year is not None:
            return str(self.picker_year)
        return f"{MONTHS[self.month - 1]} {self.year}"

    @property
    def highlighted_month(self):
        return self.month if self.picker_year == self.year else None

    @property
    def weeks(self):
        return calendar.Calendar(firstweekday=calendar.MONDAY).monthdayscalendar(
            self.year, self.month
        )

    @property
    def week_slots(self):
        weeks = self.weeks
        return weeks + [[0] * len(WEEKDAYS) for _ in range(WEEK_ROWS - len(weeks))]

    def show_month(self, year, month):
        self.year = year
        self.month = month

    def shift(self, direction):
        if self.picker_year is not None:
            self.picker_year = max(1, min(self.picker_year + direction, date.max.year))
            return
        index = (self.year - 1) * 12 + self.month - 1 + direction
        year, month = divmod(max(0, min(index, date.max.year * 12 - 1)), 12)
        self.show_month(year + 1, month + 1)

    def toggle_picker(self):
        self.picker_year = self.year if self.picker_year is None else None

    def choose_month(self, month):
        self.show_month(self.picker_year, month)
        self.picker_year = None

    def select(self, day):
        self.selected = date(self.year, self.month, day)

    def go_to_today(self):
        self.picker_year = None
        self.show_month(self.today.year, self.today.month)
        self.selected = self.today


def build_window(app, Gtk, Gdk, layer_shell):
    model = MonthView()
    window = Gtk.ApplicationWindow(application=app)
    window.set_title("Календарь ArchBord")
    window.set_decorated(False)
    window.set_resizable(False)
    window.set_app_paintable(True)
    window.get_style_context().add_class("archbord-calendar")
    screen = window.get_screen()
    visual = screen.get_rgba_visual()
    if visual:
        window.set_visual(visual)

    if layer_shell and layer_shell.is_supported():
        layer_shell.init_for_window(window)
        layer_shell.set_namespace(window, "archbord-calendar")
        layer_shell.set_layer(window, layer_shell.Layer.OVERLAY)
        layer_shell.set_anchor(window, layer_shell.Edge.TOP, True)
        layer_shell.set_margin(window, layer_shell.Edge.TOP, 46)
        layer_shell.set_exclusive_zone(window, -1)
        layer_shell.set_keyboard_mode(window, layer_shell.KeyboardMode.ON_DEMAND)
    else:
        window.set_position(Gtk.WindowPosition.CENTER)

    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def style(widget, classname):
        widget.get_style_context().add_class(classname)
        return widget

    def on_key(_window, event):
        if event.keyval == Gdk.KEY_Escape:
            window.destroy()
            return True
        return False

    window.connect("key-press-event", on_key)
    card = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12), "calendar-card")
    window.add(card)

    grid = Gtk.Grid(column_homogeneous=True, column_spacing=GRID_SPACING, row_spacing=3)
    grid.set_size_request(GRID_WIDTH, -1)
    title = style(Gtk.Button(hexpand=True), "month-title")
    title_contents = Gtk.Box(spacing=GRID_SPACING // 2)
    title_label = Gtk.Label(hexpand=True)
    title_chevron = Gtk.Image()
    spacer = Gtk.Box()
    for side in (spacer, title_chevron):
        side.set_size_request(20, -1)
    title_contents.pack_start(spacer, False, False, 0)
    title_contents.pack_start(title_label, True, True, 0)
    title_contents.pack_start(title_chevron, False, False, 0)
    title.add(title_contents)

    def add_cell(widget, column, row, width, height):
        widget.set_size_request(width, height)
        grid.attach(widget, column, row, 1, 1)

    def redraw():
        selecting_month = model.picker_year is not None
        title_label.set_text(model.heading)
        title.get_accessible().set_name(model.heading)
        title_chevron.set_from_icon_name(
            "pan-up-symbolic" if selecting_month else "pan-down-symbolic", Gtk.IconSize.MENU,
        )
        unit = "год" if selecting_month else "месяц"
        previous.get_accessible().set_name(f"Предыдущий {unit}")
        following.get_accessible().set_name(f"Следующий {unit}")
        if selecting_month:
            title.get_style_context().add_class("picker-open")
        else:
            title.get_style_context().remove_class("picker-open")
        for child in grid.get_children():
            grid.remove(child)
        if selecting_month:
            for index, name in enumerate(MONTH_LABELS):
                button = Gtk.Button(label=name)
                button.get_accessible().set_name(f"{MONTHS[index]} {model.picker_year}")
                if index + 1 == model.highlighted_month:
                    style(button, "selected")
                button.connect("clicked", choose_month, index + 1)
                row, column = divmod(index, 3)
                add_cell(button, column, row, MONTH_CELL_WIDTH, 43)
        else:
            draw_days()
        grid.show_all()

    def draw_days():
        for column, weekday in enumerate(WEEKDAYS):
            label = style(Gtk.Label(label=weekday), "weekday")
            add_cell(label, column, 0, DAY_CELL_WIDTH, 31)
        for row, week in enumerate(model.week_slots, start=1):
            for column, day in enumerate(week):
                if day == 0:
                    add_cell(Gtk.Box(), column, row, DAY_CELL_WIDTH, 36)
                    continue
                button = Gtk.Button(label=str(day))
                cell_date = date(model.year, model.month, day)
                button.get_accessible().set_name(cell_date.strftime("%d.%m.%Y"))
                if cell_date == model.today:
                    style(button, "current-day")
                if cell_date == model.selected:
                    style(button, "selected")
                button.connect("clicked", choose_day, day)
                add_cell(button, column, row, DAY_CELL_WIDTH, 36)

    def choose_day(_button, day):
        model.select(day)
        redraw()

    def choose_month(_button, month):
        model.choose_month(month)
        redraw()

    def toggle_picker(_button):
        model.toggle_picker()
        redraw()

    def shift(_button, direction):
        model.shift(direction)
        redraw()

    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=GRID_SPACING)
    previous = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.MENU)
    following = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU)
    for button in (previous, following):
        button.set_size_request(DAY_CELL_WIDTH, 36)
    previous.connect("clicked", shift, -1)
    following.connect("clicked", shift, 1)
    title.connect("clicked", toggle_picker)
    header.pack_start(previous, False, False, 0)
    header.pack_start(title, True, True, 0)
    header.pack_end(following, False, False, 0)
    card.pack_start(header, False, False, 0)
    card.pack_start(grid, False, False, 0)

    today = style(Gtk.Button(label="Сегодня", halign=Gtk.Align.CENTER), "today")
    today.set_size_request(110, 30)
    today.set_margin_top(5)

    def return_to_today(_button):
        model.go_to_today()
        redraw()

    today.connect("clicked", return_to_today)
    card.pack_start(today, False, False, 0)
    redraw()
    window.show_all()
    return window


def main():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
    except (ImportError, ValueError):
        message = "Календарю нужен пакет python-gobject. Переустанови DestopInstall с пакетами."
        print(message, file=sys.stderr)
        try:
            subprocess.run(["notify-send", "Календарь ArchBord", message], check=False)
        except OSError:
            pass
        return 1

    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
    except (ImportError, ValueError):
        GtkLayerShell = None

    app = Gtk.Application(application_id="org.archbord.Calendar")

    def activate(application):
        window = application.get_active_window()
        if window:
            window.destroy()
        else:
            build_window(application, Gtk, Gdk, GtkLayerShell)

    app.connect("activate", activate)
    return app.run(None)


if __name__ == "__main__":
    sys.exit(main())
