hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })
hl.config({
    input = { kb_layout = "us,ru", kb_options = "grp:alt_shift_toggle" },
    general = { gaps_in = 4, gaps_out = 8, border_size = 1 },
    decoration = { rounding = 12 }
})

local function launch(keys, command, description)
    hl.bind(keys, hl.dsp.exec_cmd(command), { description = description })
end
launch("SUPER + E", "thunar", "Приложения | Файлы")
launch("SUPER + B", "firefox", "Приложения | Браузер")
launch("SUPER + R", 'rofi -show drun -theme "${XDG_CONFIG_HOME:-$HOME/.config}/rofi/archbord.rasi"', "Приложения | Запуск приложений")
hl.bind("SUPER + C", hl.dsp.window.close(), { description = "Окна | Закрыть окно" })
for n = 1, 9 do
    hl.bind("SUPER + " .. n, hl.dsp.focus({ workspace = tostring(n) }), { description = "Рабочие пространства | Стол " .. n })
end
hl.on("hyprland.start", function()
    hl.exec_cmd('swaybg -m fill -i "${XDG_DATA_HOME:-$HOME/.local/share}/archbord/wallpaper.png"')
    hl.exec_cmd('waybar -c "${XDG_CONFIG_HOME:-$HOME/.config}/waybar/config.jsonc" -s "${XDG_CONFIG_HOME:-$HOME/.config}/waybar/style.css"')
end)
