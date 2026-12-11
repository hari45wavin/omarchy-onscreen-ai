-- Example keybindings for ~/.config/hypr/bindings.lua (Omarchy / Hyprland)

-- Option A: Native Omarchy Shell Plugin (Recommended)
o.bind("SUPER + ALT + A", "Onscreen AI", "omarchy-shell shell toggle hariom_joshi.onscreen-ai")
o.bind("SUPER + ALT + E", "Onscreen AI (Capture Error)", "$HOME/.config/omarchy/plugins/hariom_joshi.onscreen-ai/capture.sh screen --summon")

-- Option B: Standalone GTK4 Desktop Application
-- o.bind("SUPER + ALT + A", "Onscreen AI", "$HOME/.local/bin/onscreen-ai --toggle")
-- o.bind("SUPER + ALT + E", "Onscreen AI (Capture Error)", "$HOME/.local/bin/onscreen-ai --capture-error")
