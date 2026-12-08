#!/usr/bin/env python3
"""Native Wayland dashboard using GTK and Cairo."""
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from uuid import uuid4

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_foreign("cairo")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import backend as core

APP_ID = "org.archdashboard.Dashboard"
HERE = Path(__file__).parent
ACCENTS = ((.63, .68, 1), (.73, .63, 1), (.50, .85, .72), (.58, .69, .97), (.55, .81, .94))
TODAY = dt.date.today


def box(gap=8, direction=Gtk.Orientation.VERTICAL):
    return Gtk.Box(orientation=direction, spacing=gap)


def row(gap=8):
    return box(gap, Gtk.Orientation.HORIZONTAL)


def label(text="", style=None, wrap=False):
    item = Gtk.Label(label=str(text), xalign=0)
    item.set_selectable(False)
    if style:
        item.get_style_context().add_class(style)
    if wrap:
        item.set_line_wrap(True)
        item.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        item.set_max_width_chars(55)
    return item


def button(text, callback, style=None):
    item = Gtk.Button(label=text)
    item.connect("clicked", lambda _button: callback())
    if style:
        item.get_style_context().add_class(style)
    return item


def append(container, element, expand=False):
    container.pack_start(element, expand, expand, 0)
    return element


def clear(container):
    for child in container.get_children():
        container.remove(child)


def scroll(widget, height=0, automatic=False):
    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    if height:
        scroller.set_min_content_height(height)
    if automatic:
        scroller.set_propagate_natural_height(True)
    scroller.add(widget)
    return scroller


def card(title, subtitle=""):
    pane = box(8)
    pane.get_style_context().add_class("card")
    append(pane, label(title, "section-title"))
    if subtitle:
        append(pane, label(subtitle, "muted", True))
    return pane


def size_text(value):
    return f"{value / 2**30:.1f}".replace(".", ",") + " ГиБ" if value is not None else "—"


def num(value, suffix=""):
    return f"{value:g}".replace(".", ",") + suffix if value is not None else "—"


class Dashboard(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.window = None
        self.nav = {}
        self.current = "overview"
        self.range = 60
        self.range_controls = {}
        self.history = []
        self.show_series = {"cpu": True, "ram": True}
        self.metrics = []
        self.entries = []
        self.projects = []
        self.services = []
        self.tasks = []
        self.apps = []
        self.chats = []
        self.chat = None
        self.selected_day = TODAY()
        self.vpn_profiles = []
        self.vpn_busy = False
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dashboard")

    def do_startup(self):
        Gtk.Application.do_startup(self)
        core.start()
        self.tasks = core.load_entries("tasks")
        self.apps = core.load_entries("apps")
        self.projects = core.projects()
        for name, keys, handler in (
            ("quit", ["<Primary>q"], self.quit),
            ("search", ["<Primary>k"], self.search),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _param, execute=handler: execute())
            self.add_action(action)
            self.set_accels_for_action("app." + name, keys)

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        self.window = Gtk.ApplicationWindow(application=self, title="Arch Dashboard")
        self.window.set_default_size(1440, 900)
        self.window.set_size_request(900, 600)
        self.window.get_style_context().add_class("arch-dashboard")
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            self.window.set_decorated(False)
        provider = Gtk.CssProvider()
        provider.load_from_path(str(HERE / "style.css"))
        Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        overlay = Gtk.Overlay()
        wallpaper = Gtk.DrawingArea()
        wallpaper.connect("draw", self.draw_background)
        overlay.add(wallpaper)
        layout = box(12)
        layout.set_margin_start(22)
        layout.set_margin_end(22)
        layout.set_margin_top(16)
        layout.set_margin_bottom(16)
        layout.set_hexpand(True)
        layout.set_vexpand(True)
        overlay.add_overlay(layout)
        top = append(layout, row(5))
        top.get_style_context().add_class("topbar")
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(130)
        self.stack.set_homogeneous(False)
        pages = (
            ("overview", "Обзор", self.overview()),
            ("projects", "Проекты", self.project_page()),
            ("services", "Сервисы", self.service_page()),
            ("calendar", "Календарь", self.calendar_page()),
            ("ai", "ИИ", self.ai_page()),
            ("vpn", "VPN", self.vpn_page()),
        )
        for name, title, page in pages:
            self.stack.add_named(scroll(page), name)
            self.nav[name] = append(top, button(title, lambda key=name: self.switch(key), "nav"))
        spacer = append(top, row(), True)
        spacer.set_can_focus(False)
        append(top, button("Клавиши", self.shortcuts))
        append(top, button("Поиск  Ctrl+K", self.search))
        self.clock = append(top, label("", "muted"))
        self.clock.set_margin_start(9)
        self.clock.set_margin_end(9)
        header = append(layout, row())
        self.page_title = append(header, label("Обзор", "title"), True)
        self.meta = append(header, label("", "muted"))
        append(layout, self.stack, True)
        self.window.add(overlay)
        self.window.show_all()
        self.window.maximize()
        self.switch("overview")
        self.set_range(self.range)
        self.refresh()
        self.update_clock()
        GLib.timeout_add_seconds(10, self.refresh)
        GLib.timeout_add_seconds(2, self.update_clock)
        GLib.timeout_add(450, self.poll_agent)

    def do_shutdown(self):
        core.AGENT.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        Gtk.Application.do_shutdown(self)

    def switch(self, key):
        self.current = key
        self.stack.set_visible_child_name(key)
        for name, item in self.nav.items():
            context = item.get_style_context()
            (context.add_class if name == key else context.remove_class)("selected")
        self.page_title.set_text(self.nav[key].get_label())
        if key == "vpn":
            self.fetch_vpn()
        elif key == "ai":
            self.sync_agent_choices()

    def update_clock(self):
        self.clock.set_text(dt.datetime.now().strftime("%H:%M"))
        return True

    @staticmethod
    def draw_background(widget, context):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        context.set_source_rgb(.034, .032, .046)
        context.paint()
        for x, y, radius, color in ((w*.82, h*.13, w*.72, (.32, .34, .60, .27)),
                                     (w*.04, h*.84, w*.66, (.13, .48, .39, .23))):
            halo = cairo.RadialGradient(x, y, 0, x, y, max(1, radius))
            halo.add_color_stop_rgba(0, *color)
            halo.add_color_stop_rgba(1, *color[:3], 0)
            context.set_source(halo)
            context.paint()
        context.set_source_rgba(1, 1, 1, .10)
        for y in range(9, h, 27):
            for x in range(9, w, 27):
                context.new_sub_path()
                context.arc(x, y, .8, 0, math.tau)
        context.fill()
        return False

    def overview(self):
        page = box(11)
        self.banner = append(page, button("", self.open_first_error, "alert"))
        self.banner.set_no_show_all(True)
        metrics = append(page, row(9))
        for index, name in enumerate(("Процессор", "Память", "Видеокарта", "SSD", "Сеть")):
            item = append(metrics, card(name), True)
            main = append(item, row(9))
            value = append(main, label("—", "metric-value"), True)
            gauge = Gtk.DrawingArea()
            gauge.set_size_request(42, 42)
            gauge.progress = None
            gauge.connect("draw", self.draw_gauge, ACCENTS[index])
            append(main, gauge)
            note = append(item, label("", "muted", True))
            self.metrics.append((value, note, gauge))
        disk = append(page, card("Хранилище SSD"))
        self.disk_bar = append(disk, Gtk.ProgressBar())
        self.disk_bar.set_show_text(True)
        self.disk_caption = append(disk, label("—", "muted", True))
        columns = append(page, row(11))
        activity = append(columns, card("Нагрузка системы"), True)
        activity.set_size_request(430, -1)
        options = append(activity, row(5))
        for caption, minutes in (("15 мин", 15), ("1 час", 60), ("24 часа", 1440)):
            self.range_controls[minutes] = append(options, button(caption, lambda value=minutes: self.set_range(value)))
        for key in ("cpu", "ram"):
            check = Gtk.CheckButton(label=key.upper())
            check.set_active(True)
            check.connect("toggled", self.toggle_series, key)
            append(options, check)
        self.range_caption = append(activity, label("", "muted"))
        self.chart = Gtk.DrawingArea()
        self.chart.set_size_request(-1, 173)
        append(activity, self.chart, True)
        self.chart.connect("draw", self.draw_chart)
        right = append(columns, card("Сервисы", "Проверка локальных и настроенных источников"), True)
        right.set_size_request(290, -1)
        self.overview_services = append(right, box(5))
        append(right, button("Все сервисы", lambda: self.switch("services")))
        lower = append(page, row(11))
        project_box = append(lower, card("Проекты", "Этапы и открытые задачи"), True)
        self.project_summary = append(project_box, row(6))
        task_box = append(lower, card("Задачи на сегодня"), True)
        self.today_tasks = append(task_box, box(5))
        append(task_box, button("Календарь", lambda: self.switch("calendar")))
        apps = append(page, card("Мои приложения"))
        self.app_tiles = append(apps, Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6, row_spacing=6))
        self.app_tiles.set_max_children_per_line(7)
        append(apps, button("Управлять списком", self.manage_apps))
        return page

    @staticmethod
    def draw_gauge(widget, context, accent):
        x, y = widget.get_allocated_width()/2, widget.get_allocated_height()/2
        radius = max(1, min(x, y)-4)
        context.set_line_width(3)
        context.set_source_rgba(1, 1, 1, .12)
        context.arc(x, y, radius, 0, math.tau)
        context.stroke()
        if widget.progress is not None:
            context.set_source_rgb(*accent)
            context.arc(x, y, radius, -math.pi/2, -math.pi/2+math.tau*min(100,max(0,widget.progress))/100)
            context.stroke()
        return False

    def set_range(self, value):
        self.range = value
        self.history = core.chart_history(value)
        for minutes, item in self.range_controls.items():
            renderer = item.get_style_context()
            (renderer.add_class if minutes == value else renderer.remove_class)("selected")
        self.chart.queue_draw()

    def toggle_series(self, control, key):
        self.show_series[key] = control.get_active()
        self.chart.queue_draw()

    def draw_chart(self, widget, context):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        left, right, top, bottom = 40, width-13, 12, height-21
        context.set_font_size(10)
        now = time.time()
        start = now-self.range*60
        def x(timestamp):
            return left+(right-left)*max(0,min(1,(timestamp-start)/(now-start)))
        def y(percent):
            return bottom-(bottom-top)*percent/100
        for p in (0,25,50,75,100):
            context.set_source_rgba(1,1,1,.13)
            context.move_to(left,y(p))
            context.line_to(right,y(p))
            context.stroke()
            context.set_source_rgb(.67,.67,.77)
            context.move_to(2,y(p)+3)
            context.show_text(f"{p}%")
        for fraction in (0,.25,.5,.75,1):
            value = start+(now-start)*fraction
            caption = dt.datetime.fromtimestamp(value).strftime("%H:%M")
            context.set_source_rgb(.67,.67,.77)
            context.move_to(x(value)-fraction*27,height-4)
            context.show_text(caption)
        for series, accent in (("cpu",ACCENTS[0]),("ram",ACCENTS[2])):
            if not self.show_series[series]:
                continue
            context.set_source_rgb(*accent)
            context.set_line_width(1.7)
            previous = False
            for point in self.history:
                value = point[series]
                if value is None:
                    previous = False
                    continue
                coordinates = (x(point["at"]), y(value))
                (context.line_to if previous else context.move_to)(*coordinates)
                previous = True
            context.stroke()
        return False

    def project_page(self):
        page = row(11)
        pane = append(page, card("Работа в процессе", "Этапы, прогресс и задачи"), True)
        self.project_list = append(pane, box())
        social = append(page, card("Соцсети", "Подписчики, посты и очередь"), True)
        self.social_grid = append(social, Gtk.Grid(column_spacing=12,row_spacing=9))
        return page

    def service_page(self):
        page = row(11)
        self.service_list = append(page, card("Состояние сервисов"), True)
        self.service_events = append(page, card("Недоступные источники"), True)
        return page

    def calendar_page(self):
        page = row(11)
        left = append(page, card("Календарь"), True)
        self.calendar = append(left, Gtk.Calendar())
        self.calendar.set_display_options(Gtk.CalendarDisplayOptions.SHOW_HEADING | Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES)
        self.calendar.connect("day-selected", self.choose_day)
        self.calendar.connect("month-changed", self.month_changed)
        right = append(page, card("Задачи"), True)
        self.task_date = append(right, label("", "muted"))
        self.day_tasks = append(right, box(5))
        append(right, button("Создать задачу", self.create_task, "primary"))
        return page

    def choose_day(self, widget):
        year, month, day = widget.get_date()
        if day:
            self.selected_day = dt.date(year, month+1, day)
            self.render_tasks()

    def month_changed(self, widget):
        self.mark_days()
        self.choose_day(widget)

    def mark_days(self):
        year, month, _day = self.calendar.get_date()
        self.calendar.clear_marks()
        for item in self.tasks:
            date = dt.date.fromisoformat(item["date"])
            if date.year == year and date.month == month+1:
                self.calendar.mark_day(date.day)

    def render_tasks(self):
        for date, region in ((TODAY(),self.today_tasks),(self.selected_day,self.day_tasks)):
            clear(region)
            items = sorted((item for item in self.tasks if item["date"]==date.isoformat()),key=lambda item:item["time"] or "99:99")
            if not items:
                append(region,label("На эту дату задач нет.", "muted"))
            for item in items:
                append(region,button(("["+item["time"]+"]  " if item["time"] else "")+item["name"],
                    lambda entry=item:self.info(entry["name"],entry["date"]+" · "+entry["note"]), "row"))
            region.show_all()
        self.task_date.set_text(self.selected_day.strftime("%d.%m.%Y"))
        self.mark_days()

    def form(self, title):
        dialog = Gtk.Dialog(title=title, transient_for=self.window, modal=True)
        dialog.set_default_size(460, -1)
        dialog.get_style_context().add_class("arch-dashboard")
        dialog.add_button("Отмена", Gtk.ResponseType.CANCEL)
        dialog.add_button("Сохранить", Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(13)
        return dialog, area

    @staticmethod
    def field(area, title, value="", maximum=200):
        append(area,label(title,"muted"))
        entry=append(area,Gtk.Entry())
        entry.set_max_length(maximum)
        entry.set_text(value)
        return entry

    def create_task(self):
        dialog, area = self.form("Новая задача")
        name = self.field(area, "Название", maximum=100)
        date = self.field(area, "Дата  ГГГГ-ММ-ДД", self.selected_day.isoformat(), 10)
        when = self.field(area, "Время  ЧЧ:ММ, необязательно", maximum=5)
        append(area,label("Проект","muted"))
        project = append(area,Gtk.ComboBoxText())
        project.append_text("Без проекта")
        for item in self.projects:
            project.append_text(item["name"])
        project.set_active(0)
        error_label = append(area,label("", "danger",True))
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                entry = {"id":"task-"+uuid4().hex,"name":name.get_text(),"date":date.get_text(),"time":when.get_text(),"note":project.get_active_text()}
                self.tasks = core.save_entries("tasks", [*self.tasks,entry])
                next_day = dt.date.fromisoformat(entry["date"])
                self.calendar.select_month(next_day.month-1,next_day.year)
                self.calendar.select_day(next_day.day)
                self.render_tasks()
                break
            except (ValueError,OSError) as error:
                error_label.set_text(str(error))
        dialog.destroy()

    def render_apps(self):
        clear(self.app_tiles)
        if not self.apps:
            self.app_tiles.add(label("Добавь свои приложения или ссылки на макеты.", "muted", True))
        for item in self.apps:
            caption=item["name"]+(" · в разработке" if item["inProgress"] else "")
            self.app_tiles.add(button(caption,lambda app=item:self.open_app(app),"row"))
        self.app_tiles.show_all()

    def open_app(self, app):
        if app["url"]:
            self.open_link(app["url"])
        else:
            self.info(app["name"],"У приложения пока нет ссылки.")

    def manage_apps(self):
        dialog = Gtk.Dialog(title="Мои приложения", transient_for=self.window, modal=True)
        dialog.get_style_context().add_class("arch-dashboard")
        dialog.set_default_size(550,360)
        dialog.add_button("Готово",Gtk.ResponseType.CLOSE)
        area = dialog.get_content_area()
        area.set_border_width(12)
        listing = box()
        def render():
            clear(listing)
            for item in self.apps:
                line=append(listing,row())
                append(line,label(item["name"],wrap=True),True)
                append(line,button("Изменить",lambda app=item:self.edit_app(app,render)))
                append(line,button("Удалить",lambda app=item:self.delete_app(app,render)))
            listing.show_all()
        append(area,scroll(listing,175),True)
        append(area,button("Добавить приложение",lambda:self.edit_app(None,render),"primary"))
        render()
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def delete_app(self, app, done):
        try:
            self.apps=core.save_entries("apps",[item for item in self.apps if item["id"]!=app["id"]])
            self.render_apps()
            done()
        except (ValueError, OSError) as error:
            self.info("Приложения",str(error))

    def edit_app(self, existing, done):
        dialog, area = self.form("Приложение")
        item=existing or {}
        name=self.field(area,"Название",item.get("name",""),72)
        url=self.field(area,"Ссылка HTTP(S), необязательно",item.get("url",""),500)
        staging=append(area,Gtk.CheckButton(label="В разработке"))
        staging.set_active(item.get("inProgress",False))
        error_label=append(area,label("", "danger",True))
        dialog.show_all()
        while dialog.run()==Gtk.ResponseType.OK:
            try:
                entry={"id":item.get("id","app-"+uuid4().hex),"name":name.get_text(),"url":url.get_text(),"inProgress":staging.get_active()}
                data=[entry if app["id"]==entry["id"] else app for app in self.apps] if existing else [*self.apps,entry]
                self.apps=core.save_entries("apps",data)
                self.render_apps()
                done()
                break
            except (ValueError,OSError) as error:
                error_label.set_text(str(error))
        dialog.destroy()

    def ai_page(self):
        page=row(10)
        left=append(page,card("Диалоги"),False)
        left.set_size_request(185,-1)
        append(left,button("＋ Новый диалог",self.new_chat))
        self.chat_tree=Gtk.TreeStore(str,int)
        tree=Gtk.TreeView(model=self.chat_tree)
        tree.set_headers_visible(False)
        tree.append_column(Gtk.TreeViewColumn("Диалоги", Gtk.CellRendererText(),text=0))
        tree.get_selection().connect("changed",self.chat_selected)
        self.tree_view=tree
        append(left,scroll(tree,245),True)
        center=append(page,card("Cline"),True)
        center.set_size_request(385,-1)
        self.ai_title=append(center,label("Новый диалог","section-title"))
        self.ai_status=append(center,label("","muted",True))
        self.transcript=Gtk.TextView(editable=False,cursor_visible=False,wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.transcript.set_left_margin(8)
        self.transcript.set_right_margin(8)
        self.transcript.set_top_margin(7)
        self.transcript_scroll=append(center,scroll(self.transcript,235),True)
        self.project_select=append(center,Gtk.ComboBoxText())
        self.prompt=self.field(center,"Сообщение",maximum=1200)
        self.prompt.set_placeholder_text("Напиши задачу для выбранного проекта")
        self.prompt.connect("activate",lambda _widget:self.send_prompt())
        actions=append(center,row())
        self.send_button=append(actions,button("Отправить",self.send_prompt,"primary"))
        self.stop_button=append(actions,button("Остановить",self.stop_prompt))
        self.permission_box=append(center,card("Cline запрашивает разрешение"))
        self.permission_box.set_no_show_all(True)
        self.permission_detail=append(self.permission_box,label("",wrap=True))
        self.permission_detail.set_selectable(True)
        permission_actions=append(self.permission_box,row())
        self.approve_button=append(permission_actions,button("Разрешить один раз",lambda:self.approve("allow_once"),"primary"))
        append(permission_actions,button("Отклонить",lambda:self.approve("reject_once")))
        right=append(page,card("Использовано","Инструменты, файлы и ссылки"))
        right.set_size_request(241,-1)
        self.evidence=box()
        append(right,scroll(self.evidence,265),True)
        self.new_chat()
        return page

    def sync_agent_choices(self):
        selected=self.project_select.get_active_id()
        self.project_select.remove_all()
        self.project_select.append("","Выбрать проект")
        for item in self.projects:
            self.project_select.append(item["id"],item["name"])
        wanted=(self.chat or {}).get("project") or selected
        if not self.project_select.set_active_id(wanted or ""):
            self.project_select.set_active(0)
        self.ai_status.set_text("Локальный Cline · ACP" if shutil.which("cline") else "Cline CLI не установлен")

    def refresh_chat_tree(self):
        self.chat_tree.clear()
        group=self.chat_tree.append(None,["Рабочие сессии",-1])
        for index, chat in enumerate(self.chats):
            self.chat_tree.append(group,[chat["title"],index])
        self.tree_view.expand_all()

    def new_chat(self):
        self.chat={"id":uuid4().hex,"title":"Новый диалог","messages":[],"project":None,"running":False,"state":None}
        self.chats.append(self.chat)
        self.refresh_chat_tree()
        self.render_chat()

    def chat_selected(self, selection):
        model, iterator=selection.get_selected()
        if iterator:
            index=model.get_value(iterator,1)
            if index>=0:
                self.chat=self.chats[index]
                self.render_chat()

    def send_prompt(self):
        request=self.prompt.get_text().strip()
        chat=self.chat
        choice=chat.get("project") or self.project_select.get_active_id()
        project=next((item for item in self.projects if item["id"]==choice),None)
        if not request or chat["running"]:
            return
        if not project:
            self.ai_status.set_text("Выбери проект из config.json.")
            return
        try:
            core.AGENT.submit(chat["id"],Path(project["path"]),request)
        except (ValueError,OSError) as error:
            self.ai_status.set_text(str(error))
            return
        if not chat["messages"]:
            chat["title"]=request[:37]+("…" if len(request)>37 else "")
        chat["project"]=project["id"]
        chat["messages"].append(("Ты",request))
        chat["running"]=True
        chat["state"]=None
        self.prompt.set_text("")
        self.refresh_chat_tree()
        self.render_chat()

    def stop_prompt(self):
        try:
            core.AGENT.cancel(self.chat["id"])
        except (ValueError,OSError) as error:
            self.ai_status.set_text(str(error))

    def approve(self, decision):
        state=self.chat.get("state") or {}
        permission=state.get("permission")
        if not permission:
            return
        try:
            core.AGENT.permission(self.chat["id"],permission["id"],decision)
            self.permission_box.hide()
        except (ValueError,OSError) as error:
            self.ai_status.set_text(str(error))

    def poll_agent(self):
        changed=False
        for chat in self.chats:
            if not chat["running"]:
                continue
            snapshot=core.AGENT.status(chat["id"])
            if not snapshot["busy"]:
                chat["running"]=False
                if snapshot["answer"]:
                    chat["messages"].append(("Cline",snapshot["answer"]))
                    snapshot["answer"]=""
            if chat["state"]!=snapshot:
                chat["state"]=snapshot
                changed|=chat is self.chat
        if changed:
            self.render_chat()
        return True

    def render_chat(self):
        chat=self.chat
        self.ai_title.set_text(chat["title"])
        self.sync_agent_choices()
        self.project_select.set_sensitive(not chat["messages"])
        self.send_button.set_sensitive(not chat["running"])
        self.stop_button.set_sensitive(chat["running"])
        state=chat.get("state") or {}
        messages=list(chat["messages"])
        if state.get("answer"):
            messages.append(("Cline",state["answer"]))
        if state.get("error"):
            self.ai_status.set_text(state["error"])
        body="\n\n".join(f"{author}\n{text}" for author,text in messages)
        buffer=self.transcript.get_buffer()
        buffer.set_text(body or "Выбери папку проекта и напиши сообщение.")
        end=buffer.get_end_iter()
        mark=buffer.create_mark(None,end,False)
        self.transcript.scroll_mark_onscreen(mark)
        buffer.delete_mark(mark)
        clear(self.evidence)
        append(self.evidence,label("Инструменты","muted"))
        files=set()
        for tool in state.get("tools",[]):
            append(self.evidence,label((tool.get("title") or tool.get("kind") or "Инструмент")+
                (" · "+tool["status"] if tool.get("status") else ""),wrap=True))
            for location in tool.get("locations") or []:
                if location.get("path"):
                    files.add(location["path"]+(f':{location["line"]}' if location.get("line") else ""))
        if not state.get("tools"):
            append(self.evidence,label("Вызовов пока нет.","muted"))
        append(self.evidence,label("Источники","muted"))
        for path in sorted(files)[:40]:
            item=append(self.evidence,label(path,"source",True))
            item.set_selectable(True)
        links=re.findall(r'https?://[^\s<>"\])]+',body)
        for link in list(dict.fromkeys(links))[:15]:
            launch=append(self.evidence,Gtk.LinkButton(uri=link,label=link))
            launch.set_halign(Gtk.Align.START)
            launch.connect("activate-link",lambda item:self.launch_link(item.get_uri()))
        if not links and not files:
            append(self.evidence,label("Файлы и ссылки появятся здесь.","muted",True))
        self.evidence.show_all()
        permission=state.get("permission")
        if permission:
            tool=permission["tool"]
            paths="\n".join(item.get("path","") for item in tool.get("locations") or [])
            details=str(tool.get("rawInput") or tool.get("content") or "")
            body="\n".join(value for value in (tool.get("kind",""),tool.get("title",""),paths,details) if value)
            self.permission_detail.set_text(body)
            self.approve_button.set_sensitive(any(option["kind"]=="allow_once" for option in permission["options"]))
            self.permission_box.set_no_show_all(False)
            self.permission_box.show_all()
            self.permission_box.set_no_show_all(True)
        else:
            self.permission_box.hide()

    def vpn_page(self):
        page=row(11)
        controls=append(page,card("Профили VPN","NetworkManager · WireGuard"),True)
        self.vpn_combo=append(controls,Gtk.ComboBoxText())
        self.vpn_combo.connect("changed",self.render_vpn)
        actions=append(controls,row())
        self.vpn_up=append(actions,button("Подключить",lambda:self.vpn_operation("up"),"primary"))
        self.vpn_down=append(actions,button("Отключить",lambda:self.vpn_operation("down")))
        append(actions,button("Импорт WireGuard",self.import_vpn))
        append(actions,button("Обновить",self.fetch_vpn))
        self.vpn_notice=append(controls,label("","muted",True))
        right=append(page,card("Состояние VPN"),True)
        self.vpn_state=append(right,label("—",wrap=True))
        self.vpn_result=append(right,label("Пинг: —","muted"))
        self.vpn_target=self.field(right,"Адрес внутри VPN для проверки пинга",maximum=253)
        self.vpn_ping=append(right,button("Проверить пинг",lambda:self.vpn_operation("ping")))
        return page

    def fetch_vpn(self):
        self.run_background(core.vpn_profiles,self.receive_vpn,lambda error:self.vpn_notice.set_text(error))

    def receive_vpn(self,data):
        old=self.vpn_combo.get_active_id()
        self.vpn_profiles=data["profiles"]
        self.vpn_combo.handler_block_by_func(self.render_vpn)
        self.vpn_combo.remove_all()
        for profile in self.vpn_profiles:
            self.vpn_combo.append(profile["id"],profile["name"]+(" · подключён" if profile["active"] else ""))
        if not old or not self.vpn_combo.set_active_id(old):
            self.vpn_combo.set_active(0)
        self.vpn_combo.handler_unblock_by_func(self.render_vpn)
        if data["error"]:
            self.vpn_notice.set_text(data["error"])
        self.render_vpn()

    def render_vpn(self, _widget=None):
        current=next((item for item in self.vpn_profiles if item["id"]==self.vpn_combo.get_active_id()),None)
        active=[item["name"] for item in self.vpn_profiles if item["active"]]
        self.vpn_state.set_text("Подключены: "+", ".join(active) if active else "Отключён")
        self.vpn_up.set_sensitive(bool(current and not current["active"] and not self.vpn_busy))
        self.vpn_down.set_sensitive(bool(current and current["active"] and not self.vpn_busy))
        self.vpn_ping.set_sensitive(bool(current and current["active"] and not self.vpn_busy))
        if _widget:
            self.vpn_result.set_text("Пинг: —")

    def import_vpn(self):
        dialog=Gtk.FileChooserDialog(title="Конфигурация WireGuard",transient_for=self.window,action=Gtk.FileChooserAction.OPEN)
        dialog.add_button("Отмена",Gtk.ResponseType.CANCEL)
        dialog.add_button("Импортировать",Gtk.ResponseType.OK)
        pattern=Gtk.FileFilter()
        pattern.set_name("WireGuard (*.conf)")
        pattern.add_pattern("*.conf")
        dialog.add_filter(pattern)
        name=dialog.get_filename() if dialog.run()==Gtk.ResponseType.OK else None
        dialog.destroy()
        if name:
            def load():
                with Path(name).open("rb") as file:
                    payload=file.read(24001)
                if len(payload)>24000:
                    raise ValueError("Файл слишком большой")
                return core.vpn_action("import",{"config":payload.decode()})
            self.execute_vpn(load)

    def vpn_operation(self,action):
        values={"id":self.vpn_combo.get_active_id(),"target":self.vpn_target.get_text()}
        self.execute_vpn(lambda:core.vpn_action(action,values))

    def execute_vpn(self, execute):
        if self.vpn_busy:
            return
        self.vpn_busy=True
        self.render_vpn()
        self.vpn_notice.set_text("Выполняется…")
        def success(result):
            self.vpn_busy=False
            self.vpn_notice.set_text(result.get("message",""))
            if "average" in result:
                suffix=f' · потери {num(result["loss"], "%")}' if result["loss"] is not None else ""
                self.vpn_result.set_text("Пинг: "+num(result["average"]," мс")+suffix)
            else:
                self.vpn_result.set_text("Пинг: —")
            self.fetch_vpn()
        def fail(error):
            self.vpn_busy=False
            self.vpn_notice.set_text(error)
            self.render_vpn()
        self.run_background(execute,success,fail)

    def run_background(self, task, success, error):
        future=self.executor.submit(task)
        def handle(result):
            try:
                value=result.result()
            except Exception as problem:
                GLib.idle_add(error,str(problem))
                return
            GLib.idle_add(success,value)
        future.add_done_callback(handle)

    def open_first_error(self):
        first=next((item for item in self.services if item["tone"]=="bad"),None)
        if first:
            self.info(first["name"],first["status"]+" · "+first["note"])

    def render_services(self):
        for region, records, empty_text, keep_title in (
            (self.overview_services,self.services[:4],"Источники пока не настроены.",0),
            (self.service_list,self.services,"Добавь сервисы в config.json.",1),
            (self.service_events,[item for item in self.services if item["tone"]!="good"],"Нет ошибок у настроенных источников.",1),
        ):
            for child in region.get_children()[keep_title:]:
                region.remove(child)
            if not records:
                append(region,label(empty_text,"muted",True))
            for item in records:
                style={"good":"success","bad":"danger","wait":"warning"}.get(item["tone"])
                line=append(region,row())
                append(line,button(item["name"],lambda value=item:self.info(value["name"],value["status"]+" · "+value["note"]),"row"),True)
                append(line,label(item["status"],style))
            region.show_all()
        first=next((item for item in self.services if item["tone"]=="bad"),None)
        if first:
            self.banner.set_label(first["name"]+" · "+first["status"]+" · "+first["note"])
        self.banner.set_visible(first is not None)

    def render_projects(self):
        for region, projects in ((self.project_summary,self.projects[:3]),(self.project_list,self.projects)):
            clear(region)
            if not projects:
                append(region,label("Добавь папки проектов в config.json.","muted",True))
            for item in projects:
                tile=append(region,box(5),True)
                append(tile,button(item["name"],lambda value=item:self.info(value["name"],value["note"]+"\n"+value["path"]),"row"))
                append(tile,label(item["note"] or "Этап не указан","muted",True))
                if item["total"]:
                    progress=append(tile,Gtk.ProgressBar())
                    progress.set_fraction(min(1,item["done"]/item["total"]))
                    append(tile,label(f'{item["done"]} / {item["total"]} задач',"muted"))
            region.show_all()
        clear(self.social_grid)
        for i,col in enumerate(("Канал","Подписчики","Посты","В очереди")):
            self.social_grid.attach(label(col,"muted"),i,0,1,1)
        socials=[item for item in core.config_list("social") if isinstance(item,dict)][:40]
        for j,item in enumerate(socials,1):
            values=(item.get("name",""),*(num(item.get(key)) if isinstance(item.get(key),(int,float)) else "—" for key in ("followers","posts","queued")))
            for i,value in enumerate(values):
                self.social_grid.attach(label(value),i,j,1,1)
        if not socials:
            self.social_grid.attach(label("Источники соцсетей пока не настроены.","muted"),0,1,4,1)
        self.social_grid.show_all()

    def refresh(self):
        system,services=core.snapshot()
        old=self.services
        self.services=services
        new_projects=core.projects()
        if old!=services or not self.entries:
            self.render_services()
        if self.projects!=new_projects or not self.entries:
            self.projects=new_projects
            self.render_projects()
            if self.current=="ai":
                self.sync_agent_choices()
        if not self.entries:
            self.render_tasks()
            self.render_apps()
        p=system or {}
        disk=p.get("disk") or {}
        network=p.get("network") or [None,None]
        used,total=disk.get("used"),disk.get("total")
        ratio=100*used/total if total else None
        values=((num(p.get("cpu"),"%"),"Текущая загрузка",p.get("cpu")),
                (size_text(p.get("ram_used")),"из "+size_text(p.get("ram_total")),p.get("ram")),
                (num(p.get("gpu"),"%"),"Датчик показаний" if p.get("gpu") is not None else "Датчик недоступен",p.get("gpu")),
                (size_text(disk.get("free")),"Свободно из "+size_text(total),ratio),
                (num(network[0]," Мбит/с"),"↑ "+num(network[1]," Мбит/с"),None))
        for (caption,note,area),(reading,description,progress) in zip(self.metrics,values):
            caption.set_text(reading)
            note.set_text(description)
            area.progress=progress
            area.queue_draw()
        self.disk_bar.set_fraction((ratio or 0)/100)
        self.disk_bar.set_text(size_text(used)+" занято  ·  "+size_text(disk.get("free"))+" свободно")
        self.disk_caption.set_text("Всего "+size_text(total)+(f' · {disk["path"]}' if disk else ""))
        self.meta.set_text("Обновлено в "+dt.datetime.fromtimestamp(system["at"]).strftime("%H:%M") if system else "Собираю показатели")
        self.history=core.chart_history(self.range)
        self.range_caption.set_text("История текущего сеанса" if len(self.history)>1 else "Собираю показания")
        self.chart.queue_draw()
        self.entries=[("Диск",self.disk_caption.get_text()+"\n"+self.disk_bar.get_text())]
        return True

    def shortcuts(self):
        lines = ["Ctrl+K   Поиск в дашборде", "Ctrl+Q   Закрыть дашборд"]
        try:
            result = subprocess.run(["hyprctl", "-j", "binds"], capture_output=True,
                                    text=True, timeout=2, check=True)
            modifiers = [(1, "Shift"), (4, "Ctrl"), (8, "Alt"), (64, "Super")]
            for binding in json.loads(result.stdout):
                keys = [name for mask, name in modifiers if binding["modmask"] & mask]
                key = binding.get("key") or str(binding.get("keycode") or "")
                keys.append(key)
                action = binding.get("description") or " ".join(filter(None, (
                    binding.get("dispatcher"), binding.get("arg"))))
                lines.append("+".join(filter(None, keys)) + "   " + action)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            lines.append("Системные сочетания доступны внутри Hyprland.")
        dialog = Gtk.Dialog(title="Горячие клавиши", transient_for=self.window, modal=True)
        dialog.set_default_size(620, 420)
        dialog.add_button("Закрыть", Gtk.ResponseType.CLOSE)
        content = label("\n".join(lines), wrap=True)
        content.set_selectable(True)
        dialog.get_content_area().pack_start(scroll(content), True, True, 8)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def info(self,title,body):
        dialog=Gtk.MessageDialog(transient_for=self.window,modal=True,buttons=Gtk.ButtonsType.CLOSE,text=title)
        dialog.get_style_context().add_class("arch-dashboard")
        dialog.format_secondary_text(body)
        dialog.run()
        dialog.destroy()

    def launch_link(self,uri):
        self.open_link(uri)
        return True

    def open_link(self,uri):
        parsed=urlsplit(uri)
        if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.password:
            self.info("Ссылка","Поддерживаются ссылки HTTP и HTTPS.")
            return
        try:
            Gio.AppInfo.launch_default_for_uri(uri,None)
        except GLib.Error as error:
            self.info("Ссылка",str(error))

    def search(self):
        if not self.window:
            return
        dialog=Gtk.Dialog(title="Поиск",transient_for=self.window,modal=True)
        dialog.set_default_size(500,350)
        dialog.get_style_context().add_class("arch-dashboard")
        dialog.add_button("Закрыть",Gtk.ResponseType.CLOSE)
        area=dialog.get_content_area()
        query=append(area,Gtk.SearchEntry())
        results=box(5)
        append(area,scroll(results,210),True)
        choices=(self.entries+
            [(item["name"],item["note"]+"\n"+item["path"]) for item in self.projects]+
            [(item["name"],item["status"]+" · "+item["note"]) for item in self.services]+
            [(item["name"],item["date"]+" · "+item["note"]) for item in self.tasks]+
            [(item["name"],item["url"] or "Без ссылки") for item in self.apps])
        def pick(name,note):
            dialog.response(Gtk.ResponseType.CLOSE)
            self.info(name,note)
        def render(_query=None):
            clear(results)
            text=query.get_text().casefold().strip()
            matches=[(name,note) for name,note in choices if text in (name+" "+note).casefold()][:30]
            for name,note in matches:
                append(results,button(name,lambda title=name,body=note:pick(title,body),"row"))
            if not matches:
                append(results,label("Ничего не найдено.","muted"))
            results.show_all()
        query.connect("search-changed",render)
        render()
        dialog.show_all()
        query.grab_focus()
        dialog.run()
        dialog.destroy()


if __name__=="__main__":
    GLib.set_prgname(APP_ID)
    sys.exit(Dashboard().run(sys.argv))
