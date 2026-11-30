# Auto-start Cage + Golden OSX OS session on tty1
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then
    export XDG_SESSION_TYPE=wayland
    export XDG_CURRENT_DESKTOP=cage
    export SDL_VIDEODRIVER=wayland
    exec cage -s -- /usr/local/bin/golden-osx-session
fi
