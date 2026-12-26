#!/bin/sh
# Legt einen Menüeintrag für Lüftikus an.
set -e
ordner=$(cd "$(dirname "$0")" && pwd)
ziel="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$ziel"
cat > "$ziel/lueftikus.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Lüftikus
Comment=Lohnt sich Lüften gerade?
Exec=/usr/bin/python3 "$ordner/lueftikus.py"
Icon=weather-few-clouds
Terminal=false
Categories=Utility;
EOF
echo "Fertig – Lüftikus steht jetzt im Startmenü."
