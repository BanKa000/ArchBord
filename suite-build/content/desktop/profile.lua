local root = assert(os.getenv("ARCH_SUITE"))
local function quote(s) return "'" .. s:gsub("'", "'\\''") .. "'" end
local function launch(cmd) return hl.dsp.exec_cmd(cmd) end
hl.monitor({output="",mode="preferred",position="auto",scale=1})
hl.config({input={kb_layout="us,ru",kb_options="grp:alt_shift_toggle"},general={gaps_in=4,gaps_out=8,border_size=1},decoration={rounding=12}})
hl.bind("SUPER + Q",launch("foot"))
hl.bind("SUPER + E",launch("thunar"))
hl.bind("SUPER + C",hl.dsp.window.close())
hl.bind("SUPER + B",launch("firefox"))
hl.bind("SUPER + R",launch("wofi --show drun --style " .. quote(root.."/launcher.css")))
hl.bind("SUPER + L",launch(quote(root.."/lock")))
for i=1,9 do
    hl.bind("SUPER + "..i,hl.dsp.focus({workspace=tostring(i)}))
end
hl.on("hyprland.start",function()
    hl.exec_cmd("swaybg -m fill -i "..quote(root.."/wallpaper.png"))
    hl.exec_cmd("waybar -c "..quote(root.."/bar.json").." -s "..quote(root.."/bar.css"))
    hl.exec_cmd("hypridle -c "..quote(root.."/idle.conf"))
    hl.exec_cmd("/usr/bin/python3 "..quote(root.."/panel.py"))
    hl.exec_cmd(quote(os.getenv("HOME").."/.local/bin/arch-dashboard").." --no-workspace-switch",{workspace="1"})
end)
