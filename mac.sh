#!/bin/bash
# Richtet omdphoto auf dem Mac ein (einmalig, ohne Administratorrechte). Aufruf im Terminal:
#   curl -fsSL https://app-laden.github.io/omdphoto/mac.sh | bash
# Es entstehen nur:
#   ~/Library/Application Support/omdphoto/   Programm und Einstellungen
#   ~/Applications/omdphoto Kamera.app        kleine App, die das Programm startet (Adresse omdphoto://)
# Entfernen: beides in den Papierkorb legen. Geladene Bilder liegen in ~/Pictures/omdphoto.
QUELLE="${OMDPHOTO_QUELLE:-https://app-laden.github.io/omdphoto}"

abbruch() { echo; echo "Nicht eingerichtet: $1"; exit 1; }

einrichten() {
  [ "$(uname)" = Darwin ] || abbruch "Das hier ist nur für den Mac."
  local PY
  PY="$(command -v python3)"
  if [ -z "$PY" ] || { [ "$PY" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; }; then
    xcode-select --install >/dev/null 2>&1
    abbruch "Python fehlt noch. Bitte im Fenster „Entwicklerwerkzeuge“ auf „Installieren“ klicken und danach dieselbe Zeile noch einmal einfügen."
  fi
  local D="$HOME/Library/Application Support/omdphoto" A="$HOME/Applications/omdphoto Kamera.app"
  T="$(mktemp -d)" || abbruch "Kein Platz für Zwischendateien."
  trap '[ -n "$T" ] && rm -rf "$T"' EXIT
  mkdir -p "$D" "$HOME/Applications" || abbruch "Ordner lassen sich nicht anlegen."

  echo "1/3  Programm wird geladen ..."
  curl -fsSL "$QUELLE/omdphoto.py" -o "$T/omdphoto.py" || abbruch "Laden hat nicht geklappt. Ist der Mac im Internet (nicht im WLAN der Kamera)?"
  "$PY" -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), "omdphoto.py", "exec")' "$T/omdphoto.py" || abbruch "Das Programm ist unvollständig angekommen."

  echo "2/3  App wird erzeugt ..."
  cat > "$T/app.applescript" <<'ENDE'
property nr : 0

on hilfe(u)
	do shell script "/bin/bash " & quoted form of (POSIX path of (path to me) & "Contents/Resources/start.sh") & " " & quoted form of u
end hilfe

on starte(u)
	try
		hilfe(u)
	on error t
		activate
		display dialog t buttons {"OK"} default button 1 with title "omdphoto"
	end try
end starte

on run
	starte("omdphoto://start")
end run

-- Klick im Dock, wenn das Programm noch laeuft
on reopen
	set nr to 0
	starte("omdphoto://start")
end reopen

on open location u
	starte(u)
end open location

on idle
	set nr to nr + 1
	if nr > 2 then
		try
			hilfe("laeuft")
		on error
			quit
		end try
	end if
	return 5
end idle

on quit
	set nr to 0
	continue quit
end quit
ENDE
  osacompile -s -o "$T/omdphoto.app" "$T/app.applescript" || abbruch "Die App ließ sich nicht erzeugen."
  local R="$T/omdphoto.app/Contents/Resources" P="$T/omdphoto.app/Contents/Info.plist" B=/usr/libexec/PlistBuddy
  { echo '#!/bin/bash'; printf 'PY=%q\nQUELLE=%q\n' "$PY" "$QUELLE"; cat <<'ENDE'
D="$HOME/Library/Application Support/omdphoto"
case "$1" in   # Adressen koennen von jeder Webseite kommen: nur einzelne Woerter, das Programm kennt nur wenige davon
  laeuft) kill -0 "$(cat "$D/pid" 2>/dev/null)" 2>/dev/null; exit $? ;;
  omdphoto://aktualisieren|omdphoto://aktualisieren/)
    N="$D/omdphoto.neu"
    if curl -fsSL "$QUELLE/omdphoto.py" -o "$N" && "$PY" -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), "omdphoto.py", "exec")' "$N" 2>/dev/null; then
      mv "$N" "$D/omdphoto.py"
      V="$(sed -n 's/^VERSION = "\([0-9.]*\)"$/\1/p' "$D/omdphoto.py")"
      osascript -e 'activate' -e "display dialog \"Das Programm ist jetzt auf Version $V.\" buttons {\"OK\"} default button 1 with title \"omdphoto\"" >/dev/null 2>&1
      exit 0
    fi
    rm -f "$N"
    echo "Aktualisieren hat nicht geklappt. Ist der Mac im Internet (nicht im WLAN der Kamera)? Die bisherige Version bleibt erhalten." >&2
    exit 1 ;;
  *) SEITE="${1#omdphoto://}"; SEITE="${SEITE%/}"
    [ "omdphoto://$SEITE" = "${1%/}" ] || exit 0
    case "$SEITE" in ""|*[!a-z]*) exit 0 ;; esac ;;
esac
cd "$D" || exit 1
nohup "$PY" "$D/omdphoto.py" mac "seite=$SEITE" >"$D/protokoll.txt" 2>&1 </dev/null &
echo $! >"$D/pid"
sleep 1
if ! kill -0 "$(cat "$D/pid")" 2>/dev/null; then
  echo "omdphoto ist nicht gestartet. $(tail -n 3 "$D/protokoll.txt")" >&2
  exit 1
fi
exit 0
ENDE
  } > "$R/start.sh"
  $B -c "Delete :CFBundleIdentifier" "$P" >/dev/null 2>&1
  $B -c "Add :CFBundleIdentifier string de.app-laden.omdphoto" "$P" &&
  $B -c "Add :CFBundleURLTypes array" "$P" &&
  $B -c "Add :CFBundleURLTypes:0 dict" "$P" &&
  $B -c "Add :CFBundleURLTypes:0:CFBundleURLName string omdphoto" "$P" &&
  $B -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" "$P" &&
  $B -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string omdphoto" "$P" ||
    abbruch "Die App ließ sich nicht fertigstellen."
  $B -c "Add :LSUIElement bool true" "$P" >/dev/null 2>&1
  $B -c "Add :NSLocalNetworkUsageDescription string 'omdphoto holt die Bilder direkt von der Kamera im WLAN.'" "$P" >/dev/null 2>&1
  # Symbol ist nur Zierde: ohne geht es auch
  if curl -fsSL "$QUELLE/symbol-512.png" -o "$T/s.png" && sips -s format icns "$T/s.png" --out "$T/s.icns" >/dev/null 2>&1; then
    cp "$T/s.icns" "$R/applet.icns"
    rm -f "$R/Assets.car"
    $B -c "Delete :CFBundleIconName" "$P" >/dev/null 2>&1
  fi
  codesign --force -s - "$T/omdphoto.app" >/dev/null 2>&1 || abbruch "Die App ließ sich nicht signieren."

  echo "3/3  App wird abgelegt ..."
  mv -f "$T/omdphoto.py" "$D/omdphoto.py" || abbruch "Programm ließ sich nicht ablegen."
  # Eine fremde App gleichen Namens nie ersetzen
  if [ -e "$A" ] && [ "$($B -c "Print :CFBundleIdentifier" "$A/Contents/Info.plist" 2>/dev/null)" != de.app-laden.omdphoto ]; then
    abbruch "In „Programme“ in deinem Benutzerordner gibt es schon eine andere App „omdphoto Kamera“."
  fi
  [ ! -e "$A" ] || mv "$A" "$T/alt.app" || abbruch "Die alte App ließ sich nicht ersetzen."
  mv "$T/omdphoto.app" "$A" || abbruch "App ließ sich nicht ablegen."
  /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$A" >/dev/null 2>&1
  echo
  echo "Fertig. Dieses Fenster kann geschlossen werden."
  echo "Jetzt den Mac mit dem WLAN der Kamera verbinden und auf der omdphoto-Seite „Kamera“ anklicken."
}

einrichten
