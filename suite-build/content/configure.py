from pathlib import Path
import os, shlex
import sys
root=Path(sys.argv[1])
lock=(root/"lock.template").read_text().replace("@WALL@",str(root/"wallpaper.png"))
for key,title,side,x,y,interval in [
    ("weather","","left",40,-66,900000),("hardware","СИСТЕМА","left",40,-195,10000),
    ("social","СОЦСЕТИ","right",-40,-66,60000),("projects","ПРОЕКТЫ","right",-40,-420,60000)]:
    cmd="/usr/bin/python3 "+shlex.quote(str(root/"readings.py"))+" "+key
    if title: cmd="printf '"+title+"\\n'; "+cmd
    lock+=f"""
label {{
    monitor =
    text = cmd[update:{interval}] {cmd}
    font_family = Sans
    font_size = 14
    color = rgb(eeeae8)
    position = {x}, {y}
    halign = {side}
    valign = top
}}
"""
(root/"lock.conf").write_text(lock)
