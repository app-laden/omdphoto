# omdphoto

Bilder von OM-System- und Olympus-Kameras per WLAN auf iPad und iPhone ansehen, auswählen und laden – auch die in der Kamera markierten.

- **Startseite:** https://app-laden.github.io/omdphoto/ (auf den Home-Bildschirm legen)
- `index.html`, `sw.js`, `manifest.webmanifest`, `symbol-*.png`: Startseite, läuft auch ohne Internet
- `galerie.js`: Verzeichnisse ansehen, auswählen, bewerten und teilen (im Browser und in a-Shell mini)
- `bauen.py`: vor jedem Push ausführen; setzt die Version und bettet `exif.js` und `galerie.js` in `omdphoto.py` ein
- `exif.js`: Aufnahmedaten lesen (derselbe Text steckt in `omdphoto.py`)
- `omdphoto.py`: eigentliches Programm für a-Shell mini (nur Python-Standardbibliothek)

Eine https-Seite darf nicht direkt auf die Kamera (`http://192.168.0.10`) zugreifen. Darum startet die Startseite für die Kamera und für „Mit a-Shell öffnen“ das Python-Programm in a-Shell mini. Dessen Übersicht im eingebauten Browser führt zu Kamera, Verzeichnissen und Einstellungen, ohne weitere App-Wechsel.

Privates Projekt, kein Angebot von OM Digital Solutions oder Olympus.
- `mac.sh`: richtet das Programm am Mac ein (`curl -fsSL https://app-laden.github.io/omdphoto/mac.sh | bash`). Es erzeugt dort die kleine App „omdphoto Kamera“, die über `omdphoto://` von der Startseite gestartet wird
