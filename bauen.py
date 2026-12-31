#!/usr/bin/env python3
"""Vor jedem Push ausfuehren:  python3 bauen.py [neue Version]
Setzt die Version ueberall gleich und bettet exif.js und galerie.js in omdphoto.py ein,
damit das Programm fuer a-Shell eine einzige Datei bleibt.

Die Regeln fuer Ordner und Dateinamen gehoeren FotoDownload (app-laden/fotodownload). Sie werden bei jedem
Bauen aus dessen unveraenderter index.html uebernommen: aus ../fotodownload oder, wenn es den Ordner nicht
gibt, von GitHub. Hier nie von Hand aendern."""
import os
import re
import sys
import urllib.request


def lies(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def schreib(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def zwischen(s, a, b, neu):
    assert s.count(a) == 1 and s.count(b) == 1, (a, b)
    return s[:s.index(a) + len(a)] + neu + s[s.index(b):]



def fotodownload():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fotodownload", "index.html")
    if os.path.exists(p):
        return lies(p)
    with urllib.request.urlopen("https://raw.githubusercontent.com/app-laden/fotodownload/main/index.html", timeout=30) as a:
        return a.read().decode("utf-8")


def stueck(s, a, b):
    assert s.count(a) == 1, "FotoDownload hat sich geaendert, Stelle fehlt: " + a
    i = s.index(a)
    return s[i:s.index(b, i)]


def namen(f):
    """Regeln (JavaScript) und die beiden Karten Unterordner und Dateiname (HTML) aus FotoDownload."""
    v = re.search(r"const VERSION = '([^']+)'", f).group(1)
    js = [stueck(f, "function parseExifDate(", "/** Liest Aufnahmedatum"),
          stueck(f, "/* ---------- Namen bilden", "/* ---------- Kopieren"),
          stueck(f, "const DEFAULTS = {", "let S = ")]
    js = ("// Aus FotoDownload %s uebernommen (bauen.py). Aenderungen nur dort.\nconst FDN = (() => {\n'use strict';\n" % v + "".join(js)
          + "return {TOKEN_LIST, DEFAULTS, parseExifDate, planNames};\n})();\n")
    t = '<section class="card">'
    i, j = f.index("<h2>Unterordner</h2>"), f.index("<h2>So wird gespeichert</h2>")
    html = f[f.rindex(t, 0, i):f.rindex(t, 0, j)].rstrip()
    for k in ("folderPreset", "folderPattern", "namePattern", "tokens", "freeText", "counterStart", "counterDigits"):
        assert 'id="%s"' % k in html, k
    assert '"""' not in js + html and "</script" not in js
    return js, html, v


prog, seite, sw = lies("omdphoto.py"), lies("index.html"), lies("sw.js")
version = sys.argv[1] if len(sys.argv) > 1 else re.search(r'^VERSION = "([^"]+)"', prog, re.M).group(1)
gal = lies("galerie.js")
assert '"""' not in gal and "</script" not in gal
prog = zwischen(prog, "/*EXIF-ANFANG*/\n", "/*EXIF-ENDE*/", lies("exif.js"))
prog = zwischen(prog, "/*GALERIE-ANFANG*/\n", "/*GALERIE-ENDE*/", gal)
regeln, karten, fdv = namen(fotodownload())
prog = zwischen(prog, "/*NAMEN-ANFANG*/\n", "/*NAMEN-ENDE*/", regeln)
prog = zwischen(prog, "<!--KARTEN-ANFANG-->", "<!--KARTEN-ENDE-->", karten)
schreib("omdphoto.py", re.sub(r'^VERSION = "[^"]+"', 'VERSION = "%s"' % version, prog, count=1, flags=re.M))
schreib("index.html", re.sub(r"const VERSION='[^']+'", "const VERSION='%s'" % version, seite, count=1))
schreib("version.txt", version + "\n")   # danach sieht das Programm, ob es veraltet ist
schreib("sw.js", re.sub(r"const VERSION = '[^']+'", "const VERSION = '%s'" % version, sw, count=1))
print("Version", version, "mit den Namensregeln aus FotoDownload", fdv)
