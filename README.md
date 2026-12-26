# omdphoto

Bilder von OM-System- und Olympus-Kameras per WLAN auf iPad und iPhone ansehen, auswählen und laden – auch die in der Kamera markierten.

- **Startseite:** https://app-laden.github.io/omdphoto/ (auf den Home-Bildschirm legen)
- `index.html`, `sw.js`, `manifest.webmanifest`, `symbol-*.png`: Startseite, läuft auch ohne Internet
- `galerie.js`: geladene Bilder auf der Startseite ansehen, auswählen und teilen
- `bauen.py`: vor jedem Push ausführen; setzt die Version und bettet `exif.js` und `galerie.js` in `omdphoto.py` ein
- `exif.js`: Aufnahmedaten lesen (derselbe Text steckt in `omdphoto.py`)
- `omdphoto.py`: eigentliches Programm für a-Shell mini (nur Python-Standardbibliothek)

Eine https-Seite darf nicht direkt auf die Kamera (`http://192.168.0.10`) zugreifen. Darum startet die Startseite per Link das Python-Programm in a-Shell mini. Dieses zeigt die Oberfläche im eingebauten Browser an.

Privates Projekt, kein Angebot von OM Digital Solutions oder Olympus.
