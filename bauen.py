#!/usr/bin/env python3
"""Vor jedem Push ausfuehren:  python3 bauen.py [neue Version]
Setzt die Version ueberall gleich und bettet exif.js und galerie.js in omdphoto.py ein,
damit das Programm fuer a-Shell eine einzige Datei bleibt."""
import re
import sys


def lies(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def schreib(p, s):
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def zwischen(s, a, b, neu):
    assert s.count(a) == 1 and s.count(b) == 1, (a, b)
    return s[:s.index(a) + len(a)] + neu + s[s.index(b):]


prog, seite, sw = lies("omdphoto.py"), lies("index.html"), lies("sw.js")
version = sys.argv[1] if len(sys.argv) > 1 else re.search(r'^VERSION = "([^"]+)"', prog, re.M).group(1)
gal = lies("galerie.js")
assert '"""' not in gal and "</script" not in gal
prog = zwischen(prog, "/*EXIF-ANFANG*/\n", "/*EXIF-ENDE*/", lies("exif.js"))
prog = zwischen(prog, "/*GALERIE-ANFANG*/\n", "/*GALERIE-ENDE*/", gal)
schreib("omdphoto.py", re.sub(r'^VERSION = "[^"]+"', 'VERSION = "%s"' % version, prog, count=1, flags=re.M))
schreib("index.html", re.sub(r"const VERSION='[^']+'", "const VERSION='%s'" % version, seite, count=1))
schreib("sw.js", re.sub(r"const VERSION = '[^']+'", "const VERSION = '%s'" % version, sw, count=1))
print("Version", version)
