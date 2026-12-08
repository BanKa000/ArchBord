#!/usr/bin/python3
import calendar
import datetime as dt
import subprocess
from pathlib import Path
import gi
gi.require_version("Gtk","3.0")
gi.require_version("GtkLayerShell","0.1")
from gi.repository import Gtk, GtkLayerShell as Layer, GLib, Gdk

css=Gtk.CssProvider()
css.load_from_data(b"window {background: transparent;} .box {background: #151516; border: 1px solid #444142; border-radius: 14px; padding: 3px 8px;} button {color: #f2f0ef; background: #222224; border: none; box-shadow: none; border-radius: 9px; padding: 2px 6px; min-height: 19px;} button:hover {background: #404043;} label {color: #f2f0ef;} .today {background: #635054;}")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,600)
def button(title,action):
    b=Gtk.Button(label=title)
    b.connect("clicked",lambda *_:action())
    return b

def surface(monitor,side,layer):
    w=Gtk.Window()
    w.set_visual(w.get_screen().get_rgba_visual())
    Layer.init_for_window(w)
    Layer.set_monitor(w,monitor)
    Layer.set_layer(w,layer)
    Layer.set_namespace(w,"arch-suite")
    Layer.set_exclusive_zone(w,-1)
    for edge,gap in side:
        Layer.set_anchor(w,edge,True)
        Layer.set_margin(w,edge,gap)
    return w

MONTHS="Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()
class Menu:
    def __init__(self,monitor,clock):
        edges=[(Layer.Edge.TOP,5)]
        if not clock: edges.append((Layer.Edge.RIGHT,13))
        self.w=surface(monitor,edges,Layer.Layer.OVERLAY)
        events=Gtk.EventBox()
        self.w.add(events)
        self.outer=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        self.outer.get_style_context().add_class("box")
        events.add(self.outer)
        self.btn=button("◉",self.toggle)
        self.outer.add(self.btn)
        self.clock=clock
        self.open=False
        self.timer=0
        self.body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        self.outer.add(self.body)
        self.body.set_no_show_all(True)
        events.connect("enter-notify-event", self.enter)
        events.connect("leave-notify-event", self.leave)
        self.w.show_all()
        if clock:
            self.tick()
            GLib.timeout_add_seconds(2,self.tick)
        else:
            self.btn.set_tooltip_text("Сеть и Bluetooth")
    def tick(self):
        self.btn.set_label(dt.datetime.now().strftime("%H:%M"))
        return True
    def enter(self,*_):
        if self.timer: GLib.source_remove(self.timer); self.timer=0
        if not self.open: self.show()
        return False
    def leave(self,widget,event):
        if event.detail!=Gdk.NotifyType.INFERIOR and not self.timer:
            self.timer=GLib.timeout_add(450,self.hide)
        return False
    def hide(self):
        self.timer=0
        self.body.hide()
        self.open=False
        return False
    def toggle(self):
        if self.open: self.hide()
        else: self.show()
    def show(self):
        self.open=True
        self.date=dt.date.today().replace(day=1)
        self.year_view=False
        self.render()
    def move(self,n):
        count=self.date.year*12+self.date.month-1+n*(12 if self.year_view else 1)
        y,m=divmod(count,12)
        if 1<=y<=9999: self.date=dt.date(y,m+1,1)
        self.render()
    def pick(self,m):
        self.date=self.date.replace(month=m); self.year_view=False; self.render()
    def years(self):
        self.year_view=not self.year_view; self.render()
    def render(self):
        for c in self.body.get_children(): c.destroy()
        if self.clock:
            h=Gtk.Box(); self.body.add(h)
            for name,fn in [("‹",lambda:self.move(-1)),(str(self.date.year) if self.year_view else MONTHS[self.date.month-1]+" "+str(self.date.year),self.years),("›",lambda:self.move(1))]:
                h.pack_start(button(name,fn),True,True,0)
            g=Gtk.Grid(column_homogeneous=True); self.body.add(g)
            if self.year_view:
                for i,m in enumerate(MONTHS): g.attach(button(m,lambda n=i+1:self.pick(n)),i%3,i//3,1,1)
            else:
                for i,name in enumerate("Пн Вт Ср Чт Пт Сб Вс".split()): g.attach(Gtk.Label(label=name),i,0,1,1)
                for r,week in enumerate(calendar.monthcalendar(self.date.year,self.date.month)):
                    for i,n in enumerate(week):
                        lab=Gtk.Label(label=str(n) if n else "")
                        if n and self.date.replace(day=n)==dt.date.today(): lab.set_markup(f"<b><u>{n}</u></b>")
                        g.attach(lab,i,r+1,1,1)
        else:
            self.status=Gtk.Label(); self.body.add(self.status)
            for name,cmd in [("Wi-Fi вкл.",["nmcli","radio","wifi","on"]),("Wi-Fi выкл.",["nmcli","radio","wifi","off"]),("Bluetooth вкл.",["bluetoothctl","power","on"]),("Bluetooth выкл.",["bluetoothctl","power","off"])]:
                self.body.add(button(name,lambda c=cmd:self.change(c)))
            self.change([])
        self.body.set_no_show_all(False); self.body.show_all(); self.body.set_no_show_all(True)
    def change(self,cmd):
        from threading import Thread
        label=self.status
        def read(args):
            return subprocess.run(args,capture_output=True,text=True,timeout=5)
        def run():
            try:
                if cmd:
                    result=read(cmd)
                    if result.returncode: raise ValueError(result.stderr.strip() or "Команда не выполнена")
                wifi=read(["nmcli","radio","wifi"]).stdout.strip()
                bt=read(["bluetoothctl","show"]).stdout
                msg="Wi-Fi · "+(wifi or "—")+"   BT · "+("вкл." if "Powered: yes" in bt else "выкл.")
            except (OSError,ValueError,subprocess.TimeoutExpired) as e: msg=str(e)[:85]
            def update():
                if label.get_parent(): label.set_text(msg)
                return False
            GLib.idle_add(update)
        Thread(target=run,daemon=True).start()

def dock(monitor):
    w=surface(monitor,[(Layer.Edge.BOTTOM,14)],Layer.Layer.BOTTOM)
    row=Gtk.Box(spacing=4); row.get_style_context().add_class("box"); w.add(row)
    for name,args in [("Терминал",["foot"]),("Файлы",["thunar"]),("Firefox",["firefox"]),("Дашборд",[str(Path.home()/".local/bin/arch-dashboard")]),("Блокировка",["loginctl","lock-session"])]:
        row.add(button(name,lambda c=args:subprocess.Popen(c)))
    w.show_all()
    return w
display=Gdk.Display.get_default()
surfaces={}
def add(_,monitor):
    surfaces[monitor]=[Menu(monitor,True),Menu(monitor,False),dock(monitor)]
def remove(_,monitor):
    for item in surfaces.pop(monitor,[]): (item.w if isinstance(item,Menu) else item).destroy()
for i in range(display.get_n_monitors()): add(display,display.get_monitor(i))
display.connect("monitor-added",add)
display.connect("monitor-removed",remove)
Gtk.main()
