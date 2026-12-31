# omdphoto - Bilder von OM-System-/Olympus-Kameras per WLAN ansehen und laden.
# Wird normalerweise ueber die Startseite https://app-laden.github.io/omdphoto/ gestartet.
# Von Hand:  python3 omdphoto.py          (Adresse selbst im Browser oeffnen)
#            python3 omdphoto.py innen    (oeffnet den eingebauten Browser von a-Shell)
#            python3 omdphoto.py mac      (so startet es die Mac-App aus mac.sh; oeffnet den Standardbrowser)
#            python3 omdphoto.py ordner innen   (Verzeichnis ansehen: der aktuelle Ordner)
# Auf der Kamera wird nichts geloescht oder veraendert (nur Wiedergabemodus).
import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

VERSION = "0.19.0"
PORT = 8091
HOST = os.environ.get("KAMERA", "192.168.0.10")
BASE = "http://" + HOST
EIGEN = os.path.dirname(os.path.abspath(__file__))
MAC = "mac" in sys.argv[1:]
ZIEL = os.path.join(EIGEN, "Kamerabilder")
ABLAGE = EIGEN if MAC else ZIEL   # Einstellungen und Sterne; am Mac unabhaengig vom Zielordner


def zeile_lesen(name):
    try:
        with open(os.path.join(EIGEN, name), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


if MAC:
    ZIEL = zeile_lesen("ziel.txt") or os.path.expanduser("~/Pictures/omdphoto")
PFAD = re.compile(r"^/DCIM/[A-Za-z0-9_]+/[A-Za-z0-9_]+\.[A-Za-z0-9]+$")

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
leitung = threading.BoundedSemaphore(2)   # hoechstens 2 Anfragen gleichzeitig an die Kamera


class KeineKamera(Exception):
    pass


class KameraFehler(Exception):
    """Die Kamera ist da, lehnt die Anfrage aber ab."""


def oeffnen(pfad, timeout=15, header=None):
    h = {"User-Agent": "OI.Share v2"}
    h.update(header or {})
    return opener.open(urllib.request.Request(BASE + pfad, headers=h), timeout=timeout)


def holen(pfad, timeout=15, versuche=2):
    for n in range(versuche):
        try:
            with leitung, oeffnen(pfad, timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise KameraFehler("Antwort %d" % e.code)
        except Exception as e:
            if n == versuche - 1:
                raise KeineKamera(str(e))
            time.sleep(0.4)


def kamera_modell():
    """Prueft, dass wirklich die Kamera antwortet und nicht ein Geraet im Heimnetz."""
    try:
        text = holen("/get_caminfo.cgi", timeout=5, versuche=1).decode("latin-1")
    except KameraFehler:
        raise KeineKamera("keine Kamera")
    m = re.search(r"<model>([^<]*)</model>", text)
    if not m:
        raise KeineKamera("keine Kamera")
    return m.group(1).strip()


def zeilen(daten):
    for z in daten.decode("latin-1").splitlines():
        p = z.strip().split(",")
        if len(p) >= 6 and all(x.isdigit() for x in p[2:6]):
            yield p[0].rstrip("/") + "/" + p[1], int(p[2]), int(p[3]), int(p[4]), int(p[5])


bilder = {}   # Pfad -> dict


def zielordner(b):
    return os.path.join(ZIEL, b["tag"])


GEAENDERT = os.path.join(ZIEL, ".geaendert.json")   # Datei -> Groesse beim Laden, falls Sterne dazukamen
geaendert = {}


def geaendert_lesen():
    geaendert.clear()
    try:
        with open(GEAENDERT, encoding="utf-8") as f:
            geaendert.update(json.load(f))
    except (OSError, ValueError):
        pass


geaendert_lesen()
GELADEN = os.path.join(ZIEL, ".geladen.json")   # Kamerabild -> Datei im Zielordner; noetig, weil Bilder umbenannt werden
geladen = {}


def geladen_lesen():
    geladen.clear()
    try:
        with open(GELADEN, encoding="utf-8") as f:
            geladen.update(json.load(f))
    except (OSError, ValueError):
        pass


geladen_lesen()


def bild_schluessel(b):
    return "%s|%d|%s %s" % (b["name"], b["size"], b["tag"], b["zeit"])


def geladen_merken(paare):
    for b, pfad in paare:
        geladen[bild_schluessel(b)] = os.path.relpath(pfad, ZIEL)
    if paare:
        os.makedirs(ZIEL, exist_ok=True)
        with open(GELADEN + ".neu", "w", encoding="utf-8") as f:
            json.dump(geladen, f, ensure_ascii=False)
        os.replace(GELADEN + ".neu", GELADEN)


def groesse_passt(b, pfad):
    return b["size"] in (os.path.getsize(pfad), geaendert.get(os.path.relpath(pfad, ZIEL)))


def geaendert_merken(pfad, groesse):
    rel = os.path.relpath(os.path.realpath(pfad), os.path.realpath(ZIEL))
    if rel.startswith(".."):
        return
    geaendert.setdefault(rel, groesse)
    with open(GEAENDERT + ".neu", "w", encoding="utf-8") as f:
        json.dump(geaendert, f)
    os.replace(GEAENDERT + ".neu", GEAENDERT)


def vorhanden(b):
    """Schon geladen? Erst die Merkliste, dann die Ablage unter dem Kameranamen (auch _2, _3 ...)."""
    rel = geladen.get(bild_schluessel(b))
    if rel:
        p = os.path.join(ZIEL, rel)
        if os.path.isfile(p) and groesse_passt(b, p):
            return True, p
    stamm, endung = os.path.splitext(b["name"])
    n = 1
    while True:
        p = os.path.join(zielordner(b), stamm + ("_%d" % n if n > 1 else "") + endung)
        if not os.path.exists(p):
            return False, p
        if groesse_passt(b, p):
            return True, p
        n += 1


def liste():
    modell = kamera_modell()
    try:
        holen("/switch_cammode.cgi?mode=play")
    except KameraFehler:
        pass
    try:
        markiert = {z[0] for z in zeilen(holen("/get_rsvimglist.cgi", 60))}
    except KameraFehler:
        markiert = set()
    try:
        ordner = [z[0] for z in zeilen(holen("/get_imglist.cgi?DIR=/DCIM", 60)) if z[2] & 16]
    except KameraFehler:
        ordner = []
    neu = {}
    for o in ordner:
        try:
            daten = holen("/get_imglist.cgi?DIR=" + o, 120)
        except KameraFehler:
            continue
        for pfad, groesse, attr, d, t in zeilen(daten):
            if attr & 16 or not PFAD.match(pfad):
                continue
            endung = pfad.rsplit(".", 1)[1].upper()
            art = {"JPG": "jpg", "ORF": "raw", "ORI": "raw", "MOV": "film", "MP4": "film"}.get(endung)
            if not art:
                continue
            b = {
                "path": pfad, "name": pfad.rsplit("/", 1)[1], "ext": endung, "art": art, "size": groesse,
                "tag": "%04d-%02d-%02d" % (1980 + (d >> 9), (d >> 5) & 15, d & 31),
                "zeit": "%02d:%02d:%02d" % (t >> 11, (t >> 5) & 63, (t & 31) * 2),
                "markiert": pfad in markiert,
            }
            b["da"] = vorhanden(b)[0]
            b["fotos"] = fotos_schluessel(b) in fotos_da
            neu[pfad] = b
    bilder.clear()
    bilder.update(neu)
    return {"modell": modell, "bilder": list(neu.values())}


# ---------- Vorschauen ----------
puffer = OrderedDict()
puffer_sperre = threading.Lock()


def groesstes_jpeg(b):
    """Eingebettete Vorschau eines ORF: das groesste vollstaendige JPEG (wie jpegIn in galerie.js)."""
    beste, i = (0, 0), b.find(b"\xff\xd8\xff")
    while i >= 0:
        p, gut = i + 2, False
        while p + 4 < len(b) and b[p] == 0xFF:
            t = b[p + 1]
            if t == 0xDA:
                gut = True
                break
            if t < 0xC0 or t == 0xFF:
                break
            p += 2 + (b[p + 2] << 8 | b[p + 3])
        weiter = i + 1
        if gut:
            e = b.find(b"\xff\xd9", p)
            if e < 0:
                break
            if e + 2 - i > beste[1] - beste[0]:
                beste = (i, e + 2)
            weiter = e + 2
        i = b.find(b"\xff\xd8\xff", weiter)
    return b[beste[0]:beste[1]]


def raw_vorschau(b):
    da, datei = vorhanden(b)
    if da:
        with open(datei, "rb") as f:
            kopf = f.read(6000000)
    else:
        kopf = hol_kopf(b, 6000000)
        if len(kopf) < min(6000000, b["size"]):
            raise KeineKamera("unvollstaendig")
    daten = groesstes_jpeg(kopf)
    if not daten:
        raise KameraFehler("keine Vorschau im RAW")
    return daten


def vorschau(art, pfad):
    b = bilder.get(pfad, {})
    schluessel = (art, pfad, b.get("size"))
    with puffer_sperre:
        if schluessel in puffer:
            puffer.move_to_end(schluessel)
            return puffer[schluessel]
    if art == "original":
        if b.get("art") != "jpg":
            raise KameraFehler("kein JPEG")
        da, datei = vorhanden(b)
        if da:
            with open(datei, "rb") as f:
                return f.read()
        daten = holen(pfad, 30)
        if len(daten) != b["size"]:
            raise KeineKamera("unvollstaendig")
        return merken(schluessel, daten)
    if art == "raw":
        if b.get("art") != "raw":
            raise KameraFehler("kein RAW")
        return merken(schluessel, gedreht(b, art, raw_vorschau(b)))
    if art == "klein":
        wege = ["/get_thumbnail.cgi?DIR=" + pfad]
    else:
        wege = ["/get_screennail.cgi?DIR=" + pfad, "/get_resizeimg.cgi?DIR=" + pfad + "&size=1024",
                "/get_thumbnail.cgi?DIR=" + pfad]
    for weg in wege:
        try:
            daten = holen(weg, 20)
            if daten[:2] == b"\xff\xd8":
                break
        except KameraFehler:
            pass
    else:
        raise KameraFehler("keine Vorschau")
    return merken(schluessel, gedreht(b, art, daten))


def merken(schluessel, daten):
    with puffer_sperre:
        puffer[schluessel] = daten
        while len(puffer) > 1 and sum(map(len, puffer.values())) > 80_000_000:
            puffer.popitem(last=False)
    return daten


# ---------- Sterne ----------
# Die Bewertung steht im Dateikopf: EXIF 0x4746 (Rating) oder XMP xmp:Rating.
sterne = {"laeuft": False, "nr": 0, "anzahl": 0, "feld": 0, "fehler": 0, "lauf": 0, "werte": {}}
XMP_STERNE = re.compile(rb"xmp:Rating\s*(?:=\s*[\"']|>)\s*(-?\d)")


def tiff_wert(t, gesucht):
    """Zahl aus IFD0 eines TIFF-/ORF-Kopfes; None = kein Feld."""
    e = {b"II": "<", b"MM": ">"}.get(t[:2])
    if not e or len(t) < 8:
        return None
    pos = struct.unpack(e + "I", t[4:8])[0]
    if pos + 2 > len(t):
        return None
    for i in range(struct.unpack(e + "H", t[pos:pos + 2])[0]):
        x = t[pos + 2 + 12 * i:pos + 14 + 12 * i]
        if len(x) < 12:
            break
        tag, typ = struct.unpack(e + "HH", x[:4])
        if tag == gesucht:
            return struct.unpack(e + ("I" if typ == 4 else "H"), x[8:12] if typ == 4 else x[8:10])[0]
    return None


def exif_teil(kopf):
    """TIFF-Block mit den EXIF-Daten aus JPEG oder ORF; None = keiner."""
    if kopf[:2] != b"\xff\xd8":
        return kopf
    i = 2
    while i + 4 <= len(kopf) and kopf[i] == 0xFF and kopf[i + 1] != 0xDA:
        n = struct.unpack(">H", kopf[i + 2:i + 4])[0]
        if kopf[i + 1] == 0xE1 and kopf[i + 4:i + 10] == b"Exif\0\0":
            return kopf[i + 10:i + 2 + n]
        i += 2 + n
    return None


def jpeg_masse(j):
    i = 2
    while i + 9 <= len(j) and j[i] == 0xFF and j[i + 1] != 0xDA:
        if 0xC0 <= j[i + 1] <= 0xCF and j[i + 1] not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", j[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", j[i + 2:i + 4])[0]
    return 0, 0


def gedreht(b, art, daten):
    """Die Vorschauen der Kamera kennen die Drehung nicht immer: aus dem Original uebernehmen."""
    if b.get("art") not in ("jpg", "raw"):
        return daten
    teil = exif_teil(daten)
    w, h = jpeg_masse(daten)
    if (teil and tiff_wert(teil, 0x0112)) or h > w:   # hat schon eine Angabe oder ist schon hochkant
        return daten
    if "dreh" not in b:
        try:
            teil = exif_teil(hol_kopf(b, 8192))
            b["dreh"] = (tiff_wert(teil, 0x0112) if teil else None) or 1
        except (KeineKamera, KameraFehler):
            return daten
    if b["dreh"] not in ((3, 5, 6, 7, 8) if art in ("klein", "raw") else (5, 6, 7, 8)):
        return daten
    exif = b"Exif\0\0II*\0\x08\0\0\0" + struct.pack("<HHHIHHI", 1, 0x0112, 3, 1, b["dreh"], 0, 0)
    ab = 2
    if daten[2:4] == b"\xff\xe0":   # hinter dem JFIF-Kopf einsetzen
        ab = 4 + struct.unpack(">H", daten[4:6])[0]
    return daten[:ab] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + daten[ab:]


def lies_sterne(kopf):
    werte = []
    if kopf[:2] == b"\xff\xd8":
        i = 2
        while i + 4 <= len(kopf) and kopf[i] == 0xFF and kopf[i + 1] != 0xDA:
            n = struct.unpack(">H", kopf[i + 2:i + 4])[0]
            if kopf[i + 1] == 0xE1 and kopf[i + 4:i + 10] == b"Exif\0\0":
                werte.append(tiff_wert(kopf[i + 10:i + 2 + n], 0x4746))
            i += 2 + n
    else:
        werte.append(tiff_wert(kopf, 0x4746))
    m = XMP_STERNE.search(kopf)
    if m:
        werte.append(int(m.group(1)))
    werte = [w for w in werte if w is not None]
    return min(5, max(0, max(werte))) if werte else None


def hol_kopf(b, laenge=131072):
    laenge = min(laenge, b["size"])
    try:
        with leitung, oeffnen(b["path"], 10, {"Range": "bytes=0-%d" % (laenge - 1)}) as r:
            teile = b""
            while len(teile) < laenge:
                x = r.read(laenge - len(teile))
                if not x:
                    break
                teile += x
            return teile
    except urllib.error.HTTPError as e:
        raise KameraFehler("Antwort %d" % e.code)
    except Exception as e:
        raise KeineKamera(str(e))


def sterne_suchen(auswahl, lauf):
    for b in auswahl:
        for versuch in range(3):
            while job["laeuft"] and sterne["lauf"] == lauf:   # Herunterladen hat Vorrang
                time.sleep(0.3)
            if sterne["lauf"] != lauf:
                return
            try:
                w = lies_sterne(hol_kopf(b))
                if w is not None:
                    sterne["feld"] += 1
                sterne["werte"][b["path"].rsplit(".", 1)[0]] = w or 0
                break
            except KameraFehler:
                sterne["fehler"] += 1
                break
            except KeineKamera:
                if versuch == 2:
                    sterne["fehler"] += 1
                else:
                    time.sleep(1)
        sterne["nr"] += 1
    sterne["laeuft"] = False


def sterne_start():
    je_bild = {}
    for b in list(bilder.values()):
        if b["art"] == "film":
            continue
        s = b["path"].rsplit(".", 1)[0]
        if s not in je_bild or b["art"] == "jpg":
            je_bild[s] = b
    auswahl = sorted(je_bild.values(), key=lambda b: (b["tag"], b["zeit"], b["path"]), reverse=True)
    lauf = sterne["lauf"] + 1
    sterne.update(lauf=lauf, laeuft=bool(auswahl), nr=0, anzahl=len(auswahl), feld=0, fehler=0, werte={})
    if auswahl:
        threading.Thread(target=sterne_suchen, args=(auswahl, lauf), daemon=True).start()


# ---------- Fotos-App ----------
# Direkter Aufruf von Apples Photos-Framework ueber ctypes (nur auf iPhone/iPad in a-Shell).
FOTOS_LISTE = os.path.join(ZIEL, ".in_fotos.json")
FOTOS_VERSUCH = os.path.join(ZIEL, ".fotos_versuch")   # bleibt liegen, wenn der erste Versuch abstuerzt


class FotosFehler(Exception):
    pass


class BlockInfo(ctypes.Structure):
    _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]


class Block(ctypes.Structure):
    _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int), ("reserved", ctypes.c_int),
                ("invoke", ctypes.c_void_p), ("info", ctypes.POINTER(BlockInfo))]


def mach_block(funktion, isa, *typen):
    """Objective-C-Block ohne gebundene Variablen (global). Rueckgabe muss am Leben bleiben."""
    ruf = ctypes.CFUNCTYPE(None, ctypes.c_void_p, *typen)(lambda _block, *a: funktion(*a))
    info = BlockInfo(0, ctypes.sizeof(Block))
    b = Block(isa, 1 << 28, 0, ctypes.cast(ruf, ctypes.c_void_p).value, ctypes.pointer(info))
    b.halten = (ruf, info)
    return b


class Fotos:
    def __init__(self):
        if sys.platform not in ("ios", "darwin"):
            raise FotosFehler("nur auf iPhone und iPad")
        self.c = ctypes.CDLL(None)
        self.c.objc_getClass.restype = self.c.sel_registerName.restype = ctypes.c_void_p
        self.c.objc_getClass.argtypes = self.c.sel_registerName.argtypes = [ctypes.c_char_p]
        self.c.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        self.c.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        self.adresse = ctypes.cast(self.c.objc_msgSend, ctypes.c_void_p).value
        self.isa = ctypes.addressof(ctypes.c_void_p.in_dll(self.c, "_NSConcreteGlobalBlock"))
        ctypes.CDLL("/System/Library/Frameworks/Photos.framework/Photos")
        # Ohne diesen Eintrag wuerde iOS die App beim Zugriff beenden.
        info = self.ruf(self.klasse("NSBundle"), "mainBundle")
        if not self.ruf(info, "objectForInfoDictionaryKey:", self.text("NSPhotoLibraryAddUsageDescription")):
            raise FotosFehler("diese a-Shell-Version darf nicht in die Fotos-App schreiben")
        if not self.klasse("PHPhotoLibrary") or not self.klasse("PHAssetCreationRequest"):
            raise FotosFehler("Fotos-App nicht erreichbar")

    def klasse(self, name):
        return self.c.objc_getClass(name.encode())

    def ruf(self, obj, name, *args, typen=None, res=ctypes.c_void_p):
        typen = typen or [ctypes.c_void_p] * len(args)
        f = ctypes.CFUNCTYPE(res, ctypes.c_void_p, ctypes.c_void_p, *typen)(self.adresse)
        return f(obj, self.c.sel_registerName(name.encode()), *args)

    def text(self, t):
        return self.ruf(self.klasse("NSString"), "stringWithUTF8String:", t.encode(), typen=[ctypes.c_char_p])

    def erlaubnis(self):
        """Fragt beim ersten Mal nach; nur Hinzufuegen, kein Lesen der Mediathek."""
        da = threading.Event()
        lib = self.klasse("PHPhotoLibrary")
        nur_dazu = ctypes.c_long
        stand = self.ruf(lib, "authorizationStatusForAccessLevel:", 1, typen=[nur_dazu], res=ctypes.c_long)
        if stand == 0:
            b = mach_block(lambda _s: da.set(), self.isa, ctypes.c_long)
            self._frage = b
            self.ruf(lib, "requestAuthorizationForAccessLevel:handler:", 1, ctypes.byref(b),
                     typen=[nur_dazu, ctypes.c_void_p])
            while not da.wait(0.3):
                if job["abbruch"]:
                    raise Abbruch()
            stand = self.ruf(lib, "authorizationStatusForAccessLevel:", 1, typen=[nur_dazu], res=ctypes.c_long)
        if stand not in (3, 4):
            raise FotosFehler("Zugriff nicht erlaubt. Einstellungen > Apps > a-Shell mini > Fotos")

    def sichern(self, pfad, film=False):
        pool = self.c.objc_autoreleasePoolPush()
        try:
            url = self.ruf(self.klasse("NSURL"), "fileURLWithPath:", self.text(pfad))

            def tun():
                a = self.ruf(self.klasse("PHAssetCreationRequest"), "creationRequestForAsset")
                self.ruf(a, "addResourceWithType:fileURL:options:", 2 if film else 1, url, None,
                         typen=[ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p], res=None)
            b = mach_block(tun, self.isa)
            fehler = ctypes.c_void_p()
            ok = self.ruf(self.ruf(self.klasse("PHPhotoLibrary"), "sharedPhotoLibrary"),
                          "performChangesAndWait:error:", ctypes.byref(b), ctypes.byref(fehler), res=ctypes.c_bool)
            if not ok:
                grund = "unbekannter Grund"
                if fehler.value:
                    t = self.ruf(self.ruf(fehler.value, "localizedDescription"), "UTF8String", res=ctypes.c_char_p)
                    grund = (t or b"").decode("utf-8", "replace") or grund
                raise FotosFehler(grund)
        finally:
            self.c.objc_autoreleasePoolPop(pool)


fotos_da = {}
fotos_app = None


def fotos_schluessel(b):
    return "%s|%d|%s|%s" % (b["path"], b["size"], b["tag"], b["zeit"])


def fotos_lesen():
    try:
        with open(FOTOS_LISTE, encoding="utf-8") as f:
            fotos_da.update(json.load(f))
    except (OSError, ValueError):
        pass


def fotos_merken(b):
    fotos_da[fotos_schluessel(b)] = 1
    with open(FOTOS_LISTE + ".neu", "w", encoding="utf-8") as f:
        json.dump(fotos_da, f)
    os.replace(FOTOS_LISTE + ".neu", FOTOS_LISTE)


def fotos_start():
    """Fotos-App vorbereiten. Stuerzt a-Shell dabei ab, wird es mit dieser Version nicht wiederholt."""
    global fotos_app
    if fotos_app is None:
        os.makedirs(ZIEL, exist_ok=True)
        try:
            with open(FOTOS_VERSUCH) as f:
                if f.read() == VERSION:
                    raise FotosFehler("a-Shell ist beim letzten Versuch abgestürzt, darum ist das abgeschaltet")
        except OSError:
            pass
        if not fotos_da:
            with open(FOTOS_VERSUCH, "w") as f:
                f.write(VERSION)
        try:
            fotos_app = Fotos()
        except FotosFehler:
            raise
        except Exception as e:
            raise FotosFehler(repr(e))
    fotos_app.erlaubnis()
    return fotos_app


def fotos_marke_weg():
    try:
        os.remove(FOTOS_VERSUCH)
    except OSError:
        pass


# ---------- Herunterladen ----------
job = {"laeuft": False, "warten": False, "gesamt": 0, "bytes": 0, "nr": 0, "anzahl": 0, "name": "",
       "fertig": [], "behalten": [], "fehler": [], "abbruch": False, "sekunden": 0, "version": VERSION, "id": "%d" % time.time_ns()}
job_sperre = threading.Lock()


class Abbruch(Exception):
    pass


class PlatteFehler(Exception):
    pass


def warte(sek):
    ende = time.time() + sek
    while time.time() < ende:
        if job["abbruch"]:
            raise Abbruch()
        time.sleep(0.1)


def exif_text(t, e, x):
    typ, n = struct.unpack(e + "HI", x[2:8])
    if typ != 2 or n > 200:
        return ""
    pos = struct.unpack(e + "I", x[8:12])[0] if n > 4 else 0
    roh = t[pos:pos + n] if n > 4 else x[8:8 + n]
    return roh.split(b"\0")[0].decode("latin-1").strip()


def exif_angaben(kopf):
    """Aufnahmezeit, Sekundenbruchteil, Hersteller und Modell; leere Texte, wenn etwas fehlt."""
    r = {"dto": "", "sub": "", "dt": "", "make": "", "model": ""}
    namen = {0x010F: "make", 0x0110: "model", 0x0132: "dt", 0x9003: "dto", 0x9291: "sub"}
    t = exif_teil(kopf)
    e = {b"II": "<", b"MM": ">"}.get(t[:2]) if t else None
    if not e or len(t) < 8:
        return r
    offen, gesehen = [struct.unpack(e + "I", t[4:8])[0]], set()
    while offen:
        pos = offen.pop()
        if pos in gesehen or pos + 2 > len(t):
            continue
        gesehen.add(pos)
        for i in range(struct.unpack(e + "H", t[pos:pos + 2])[0]):
            x = t[pos + 2 + 12 * i:pos + 14 + 12 * i]
            if len(x) < 12:
                break
            tag = struct.unpack(e + "H", x[:2])[0]
            if tag in namen and not r[namen[tag]]:
                r[namen[tag]] = exif_text(t, e, x)
            elif tag == 0x8769:
                offen.append(struct.unpack(e + "I", x[8:12])[0])
    return r


def exif_kamera(b):
    if "exif" not in b:
        da, datei = vorhanden(b)
        if b["art"] == "film":
            b["exif"] = exif_angaben(b"\xff\xd8")
        elif da:
            with open(datei, "rb") as f:
                b["exif"] = exif_angaben(f.read(131072))
        else:
            b["exif"] = exif_angaben(hol_kopf(b, 131072))
    return b["exif"]


def gleiches_bild(b, ordner, inhalt):
    """Liegt das Bild unter anderem Namen schon im Ordner (z. B. mit FotoDownload von der Karte kopiert)?
    Gleich heisst: gleiche Endung und Groesse, gleiche Aufnahmezeit samt Bruchteil, gleiche Kamera."""
    if ordner not in inhalt:
        try:
            inhalt[ordner] = [d.path for d in os.scandir(ordner) if d.is_file() and not d.name.startswith(".")]
        except OSError:
            inhalt[ordner] = []
    endung = os.path.splitext(b["name"])[1].lower()
    for p in inhalt[ordner]:
        if os.path.splitext(p)[1].lower() == endung and groesse_passt(b, p):
            e = exif_kamera(b)
            with open(p, "rb") as f:
                a = exif_angaben(f.read(131072))
            if e["dto"] and all(e[k] == a[k] for k in ("dto", "sub", "model")):
                return p
    return None


def teil_gut(t):
    """Namen kommen von der Oberflaeche: nichts darf aus dem Zielordner hinausfuehren."""
    return isinstance(t, str) and 0 < len(t) <= 210 and not t.startswith(".") and not re.search(r"[/\\:\x00-\x1f]", t)


def planen(einheiten):
    """Legt fuer jedes Kamerabild die Zieldatei fest (b["plan"]). Die Namen selbst kommen aus den Regeln von
    FotoDownload im Browser; hier wird nur gegen den Zielordner geprueft: _2, _3 ... bei Namensgleichheit,
    RAW und JPEG behalten denselben Namen, schon Vorhandenes wird erkannt."""
    vergeben, inhalt, gefunden = set(), {}, []
    for u in einheiten:
        if job["abbruch"]:
            raise Abbruch()
        ordner, basis = u["ordner"], u["base"]
        teile = [(bilder[p], x) for p, x in u["teile"] if p in bilder]
        if len(ordner) > 10 or not all(map(teil_gut, ordner + [basis] + [x for _, x in teile])):
            raise PlatteFehler("Name nicht erlaubt: %s" % basis)
        wo = os.path.join(ZIEL, *ordner)
        rest = []
        for b, x in teile:
            if vorhanden(b)[0]:
                continue
            p = gleiches_bild(b, wo, inhalt)
            if p:
                gefunden.append((b, p))
            else:
                rest.append((b, x))
        if not rest:
            continue
        namen = [basis] + ["%s_%d" % (basis, n) for n in range(2, 1000)]
        if u.get("paar"):   # Partner (RAW oder JPEG) liegt schon da: dessen Nummer uebernehmen
            stamm = rest[0][0]["path"].rsplit(".", 1)[0]
            for b in list(bilder.values()):
                rel = geladen.get(bild_schluessel(b)) if b["path"].rsplit(".", 1)[0] == stamm else None
                n = os.path.splitext(os.path.basename(rel))[0] if rel and os.path.dirname(os.path.join(ZIEL, rel)) == wo else ""
                if n in namen:
                    namen = [n] + namen
        for n in namen:
            ziele = [(b, os.path.join(wo, n + "." + x)) for b, x in rest]
            if not any(z.lower() in vergeben or os.path.exists(z) for _, z in ziele):
                break
        else:
            raise PlatteFehler("kein freier Name fuer %s" % basis)
        for b, z in ziele:
            b["plan"] = z
            vergeben.add(z.lower())
    geladen_merken(gefunden)
    job["schon"] = len(gefunden)


def lade_datei(b, vorher, ersetzen=False):
    schon, ziel = vorhanden(b)
    plan = b.pop("plan", None)
    if plan and not schon:
        ziel = plan
    if schon and not ersetzen:
        job["bytes"] = vorher + b["size"]
        return
    teil = ziel + ".teil"
    with puffer_sperre:
        fertig = puffer.get(("original", b["path"], b["size"]))   # beim Zoomen schon geholt
    try:
        os.makedirs(os.path.dirname(ziel), exist_ok=True)
        if fertig:
            with open(teil, "wb") as f:
                f.write(fertig)
            os.replace(teil, ziel)
            if plan:
                geladen_merken([(b, ziel)])
            job["bytes"] = vorher + b["size"]
            return
        f = open(teil, "wb")
    except OSError as e:
        raise PlatteFehler(str(e))
    abgelehnt = 0
    try:
        with f:
            while True:
                da = f.tell()
                try:
                    with leitung, oeffnen(b["path"], 15, {"Range": "bytes=%d-" % da} if da else None) as r:
                        if da and r.status != 206:   # Kamera kann nicht fortsetzen: von vorn
                            f.seek(0)
                            f.truncate()
                            da = 0
                        while True:
                            if job["abbruch"]:
                                raise Abbruch()
                            stueck = r.read(262144)
                            if not stueck:
                                break
                            try:
                                f.write(stueck)
                            except OSError as e:
                                raise PlatteFehler(str(e))
                            da += len(stueck)
                            job["bytes"] = vorher + min(da, b["size"])
                            job["warten"] = False
                    if da == b["size"]:
                        break
                    if da > b["size"]:
                        f.seek(0)
                        f.truncate()
                        abgelehnt += 1
                except (Abbruch, PlatteFehler):
                    raise
                except urllib.error.HTTPError:
                    abgelehnt += 1
                except Exception:
                    pass
                # Verbindung weg oder Datei unvollstaendig: warten, bis die Kamera wieder da ist
                if abgelehnt >= 3:
                    raise KameraFehler("Kamera liefert die Datei nicht")
                job["warten"] = True
                warte(1)
                while True:
                    try:
                        kamera_modell()
                        try:
                            holen("/switch_cammode.cgi?mode=play")
                        except KameraFehler:
                            pass
                        break
                    except KeineKamera:
                        warte(2)
        try:
            os.replace(teil, ziel)
            if plan:
                geladen_merken([(b, ziel)])
        except OSError as e:
            raise PlatteFehler(str(e))
    except BaseException:
        try:
            os.remove(teil)
        except OSError:
            pass
        raise


def in_fotos(b, vorher, app):
    war_da = vorhanden(b)[0]
    lade_datei(b, vorher)
    datei = vorhanden(b)[1]
    try:
        app.sichern(datei, b["art"] == "film")
    except FotosFehler as e:
        b["da"] = True
        job["behalten"].append(b["path"])
        fotos_marke_weg()
        raise KameraFehler("nicht in die Fotos-App übernommen (%s), liegt im Ordner" % e)
    b["fotos"] = True
    fotos_merken(b)
    fotos_marke_weg()
    if not war_da:   # nur fuer die Uebergabe gebraucht
        os.remove(datei)
        try:
            os.rmdir(os.path.dirname(datei))
        except OSError:
            pass


def arbeiter(auswahl, ziel, ersetzen, einheiten=()):
    vorher = 0
    start = time.time()
    try:
        app = fotos_start() if ziel == "fotos" else None
        if not app and einheiten:
            planen(einheiten)
        for i, b in enumerate(auswahl):
            job.update(nr=i + 1, name=b["name"], warten=False)
            try:
                if app and (ersetzen or not b["fotos"]):
                    in_fotos(b, vorher, app)
                elif not app:
                    lade_datei(b, vorher, ersetzen)
                    b["da"] = True
                job["fertig"].append(b["path"])
            except KameraFehler as e:
                job["fehler"].append("%s: %s" % (b["name"], e))
            vorher += b["size"]
            job["bytes"] = vorher
    except Abbruch:
        pass
    except FotosFehler as e:
        fotos_marke_weg() if "abgestürzt" not in str(e) else None
        job["fehler"].append("Fotos-App geht nicht: %s. Bitte als Ziel den Ordner wählen." % e)
    except (KeineKamera, KameraFehler):   # nur beim Planen; beim Laden wird auf die Kamera gewartet
        job["fehler"].append("Verbindung zur Kamera verloren. Bitte noch einmal laden.")
    except PlatteFehler as e:
        job["fehler"].append("Speichern nicht möglich (Speicher voll?): %s" % e)
    except Exception as e:
        job["fehler"].append("Unerwarteter Fehler: %r" % e)
    finally:
        for b in auswahl:
            b.pop("plan", None)
        job["sekunden"] = round(time.time() - start, 1)
        job.update(laeuft=False, warten=False)


def starte(pfade, ziel, ersetzen, einheiten=()):
    auswahl = [bilder[p] for p in pfade if p in bilder]
    with job_sperre:
        if job["laeuft"] or not auswahl:
            return False
        job.update(laeuft=True, warten=False, abbruch=False, ziel=ziel, gesamt=sum(b["size"] for b in auswahl), bytes=0,
                   nr=0, anzahl=len(auswahl), name="", fertig=[], behalten=[], fehler=[], sekunden=0, schon=0)
    threading.Thread(target=arbeiter, args=(auswahl, ziel, ersetzen, einheiten), daemon=True).start()
    return True


# ---------- Oberflaeche ----------
SEITE = r"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>omdphoto</title>
<style>
:root{--bg:#14161a;--fl:#20242b;--li:#343a44;--tx:#f1f3f6;--ls:#a4adba;--ak:#ff9f2e;--gn:#4cc38a;--rt:#ff6b5e}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--tx);font:16px/1.35 -apple-system,system-ui,sans-serif;
 padding-bottom:calc(96px + env(safe-area-inset-bottom))}
button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
button:focus-visible{outline:2px solid var(--ak);outline-offset:2px}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--li);
 padding:calc(10px + env(safe-area-inset-top)) 14px 10px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
h1{font-size:18px;margin:0;flex:1 1 auto;white-space:nowrap}
.seg{display:flex;background:var(--fl);border-radius:10px;padding:3px}
.seg button{min-height:38px;padding:0 13px;border-radius:8px;color:var(--ls);white-space:nowrap}
.seg button[aria-pressed=true]{background:var(--li);color:var(--tx);font-weight:600}
.kn{min-height:44px;padding:0 14px;border-radius:10px;background:var(--fl)}
#meld{margin:14px;padding:14px;border-radius:12px;background:var(--fl);border-left:4px solid var(--rt)}
#meld:empty{display:none}
main{padding:0 14px}
.tag{display:flex;align-items:center;justify-content:space-between;margin:16px 0 8px}
.tag h2{font-size:16px;margin:0}.tag button{min-height:40px;color:var(--ak)}
.gr{display:grid;grid-template-columns:repeat(auto-fill,minmax(155px,1fr));gap:8px}
.k{position:relative;background:var(--fl);border-radius:10px;overflow:hidden;border:2px solid transparent}
.k.an{border-color:var(--ak)}
.k>.b{display:block;position:relative;overflow:hidden;width:100%;aspect-ratio:4/3}.k img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}
.w{position:absolute;top:0;right:0;width:48px;height:48px;display:grid;place-items:center}
.w i{width:26px;height:26px;border-radius:50%;border:2px solid #fff;background:#0007;font:700 15px/22px system-ui;text-align:center;color:transparent}
.an .w i{background:var(--ak);border-color:var(--ak);color:#14161a}
.m{position:absolute;top:8px;left:8px;background:var(--ak);color:#14161a;font-size:12px;font-weight:700;border-radius:6px;padding:2px 7px}
.u{display:flex;justify-content:space-between;gap:6px;padding:6px 8px;font-size:13px;color:var(--ls)}
.u b{font-weight:600}.u b.da{color:var(--gn)}
footer{position:fixed;inset:auto 0 0;z-index:6;background:var(--fl);border-top:1px solid var(--li);
 padding:12px 14px calc(12px + env(safe-area-inset-bottom));display:flex;gap:12px;align-items:center}
#info{flex:1;min-width:0;font-size:14px;color:var(--ls)}
#bal{height:6px;border-radius:3px;background:var(--li);margin-top:6px;overflow:hidden}#bal i{display:block;height:100%;background:var(--ak);width:0}
#los{min-height:48px;padding:0 20px;border-radius:12px;background:var(--ak);color:#14161a;font-weight:700}
#los:disabled{background:var(--li);color:var(--ls)}#los.stop{background:var(--rt)}
#gross{position:fixed;inset:0;z-index:10;background:#000}
[hidden]{display:none!important}
#gross .o,#gross .n{position:absolute;left:0;right:0;z-index:2;display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 14px;transition:opacity .15s}
#gross .o{top:0;padding-top:calc(10px + env(safe-area-inset-top));background:#000}
#gross .n{bottom:0;padding-bottom:calc(10px + env(safe-area-inset-bottom));background:#000}
#gross.pur .o,#gross.pur .n{opacity:0;pointer-events:none}
#gbild{position:absolute;inset:0;overflow:hidden;touch-action:none}
#gbild img{position:absolute;left:0;top:0;max-width:none;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;pointer-events:none}
#gname{font-size:14px;color:#d5dae2;text-align:center}
#gtext{position:absolute;z-index:3;left:50%;bottom:calc(120px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#000b;border-radius:10px;padding:8px 14px;font-size:14px;white-space:nowrap}
#gtext:empty{display:none}
#gart{position:absolute;left:calc(14px + env(safe-area-inset-left));bottom:calc(66px + env(safe-area-inset-bottom));z-index:2;padding:2px;background:#0009;transition:opacity .15s}#gart button{min-height:36px;padding:0 12px;font-size:14px}#gross.pur #gart{opacity:0;pointer-events:none}
#gexif{position:absolute;z-index:3;top:calc(68px + env(safe-area-inset-top));left:14px;background:#000b;border-radius:12px;padding:10px 14px;font-size:14px;max-width:calc(100% - 28px);pointer-events:none;color:#fff}#gexif div{display:flex;justify-content:space-between;gap:18px}#gexif span{color:#b9c1cd}#gexif b{font-weight:600;text-align:right}#gx[aria-pressed=true]{background:var(--ak);color:#14161a;font-weight:700}
#gw.an{background:var(--ak);color:#14161a;font-weight:700}
.t{position:absolute;bottom:38px;left:8px;background:#000b;color:#ffd34d;font-size:13px;border-radius:6px;padding:1px 7px}
#akt{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;min-height:44px;color:var(--ls);font-size:14px}
#akti{flex:1;min-width:0}#sort{font:inherit;font-size:15px;color:var(--tx);background:var(--fl);border:0;border-radius:10px;min-height:44px;padding:0 10px}#sort:focus-visible{outline:2px solid var(--ak);outline-offset:2px}
@media(max-width:480px){#akt{flex-wrap:wrap}#akti{flex:1 0 100%}#sort{flex:1;min-width:0}}
#frage{position:fixed;inset:0;z-index:20;background:var(--bg);display:grid;place-items:center;padding:24px;overflow:auto}
#frage>div{width:100%;max-width:420px}#frage h2{font-size:24px;margin:0 0 8px}#frage p{color:var(--ls);margin:0 0 20px}
#frage button{display:block;width:100%;min-height:60px;margin-top:12px;border-radius:14px;background:var(--fl);font-size:18px;font-weight:600}
#frage .haupt{background:var(--ak);color:#14161a}
@media(max-width:480px){h1{font-size:16px}header{gap:8px 6px}header .kn{padding:0 9px;font-size:15px}header h1{order:-1;flex:1 0 100%}.seg button{padding:0 9px;font-size:15px}.tag h2{font-size:15px}#gross .kn{padding:0 11px;font-size:15px}}
#ende{color:var(--rt);box-shadow:inset 0 0 0 1px var(--rt)}#fende{color:var(--rt)}
#dlg{position:fixed;inset:0;z-index:15;background:#000a;display:grid;place-items:center;padding:16px;overflow:auto}
#dlg>div{width:100%;max-width:460px;background:var(--fl);border-radius:18px;padding:20px}
#dlg h2{font-size:21px;margin:0 0 12px}#dlg fieldset{border:0;margin:0 0 16px;padding:0}#dlg legend{color:var(--ls);font-size:14px;padding:0 0 6px}
#dlg label{display:flex;align-items:center;gap:12px;min-height:48px;padding:6px 12px;border-radius:10px;cursor:pointer}
#dlg label:has(:checked){background:var(--li)}#dlg input{width:20px;height:20px;accent-color:var(--ak);flex:none}
#dlg small{display:block;color:var(--ls);font-size:13px}#dnote{color:var(--ls);font-size:14px;margin:0 0 14px}
#dlg .z{display:flex;gap:10px}#dlg .z button{flex:1;min-height:50px;border-radius:12px;background:var(--li);font-weight:600}
#dn{margin:4px 12px 0;font-size:14px;color:var(--ls);overflow-wrap:anywhere}#dn b{color:var(--tx);font-weight:600}#dna{min-height:44px;color:var(--ak);font-weight:600}
#nd{position:fixed;inset:0;z-index:16;background:var(--bg);overflow:auto;padding:calc(14px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom))}#nd>div{max-width:520px;margin:0 auto}
#nd h1{white-space:normal;font-size:21px;margin:0 0 12px}#nd .card{background:var(--fl);border-radius:14px;padding:14px;margin:0 0 12px}#nd .cardHead{display:flex;align-items:center;gap:10px;margin:0 0 10px}#nd .cardHead h2{font-size:17px;margin:0}#nd .cardHead .sub{margin-left:auto;color:var(--ls);font-size:13px}#nd .ic{color:var(--ak);display:flex}
#nd svg.i{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}#nd select,#nd textarea,#nd input[type=text],#nd input[type=number]{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--li);border-radius:10px;padding:10px;width:100%;min-height:44px}
#nd textarea{display:block;resize:none;overflow:hidden;overflow-wrap:anywhere;font:15px/1.45 ui-monospace,Menlo,monospace}#nd input[type=number]{width:74px;text-align:center}#nd .stack{display:flex;flex-direction:column;gap:8px}
#nd .tokens{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 4px}#nd .tokens button{min-height:38px;padding:0 12px;border-radius:19px;background:var(--li);font-size:14px}#nd .tokens button::before{content:"+ ";color:var(--ak);font-weight:700}
#nd .hint,#nd .lbl{color:var(--ls);font-size:13px}#nd .lbl{margin-bottom:4px}#nd .fmtRow,#nd .counter{display:flex;align-items:center;gap:10px;margin-top:10px;color:var(--ls);font-size:14px}#nd .fmtRow>span{width:58px;flex:none}#nd .seg2{display:flex;flex:1;background:var(--bg);border-radius:10px;padding:3px}#nd .seg2 button{flex:1;min-height:38px;border-radius:8px;font:13px ui-monospace,Menlo,monospace;color:var(--ls)}#nd .seg2 button.on{background:var(--ak);color:#14161a;font-weight:700}
#nd label{display:flex;align-items:center;gap:12px;min-height:46px}#nd label input{width:20px;height:20px;accent-color:var(--ak);flex:none}#nbsp{overflow-wrap:anywhere;font-weight:600}#nd .z{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}#nd .z input{flex:1 0 100%}#nd .z button{flex:1}#nd .z .kn{background:var(--li)}#nd .z .kn:disabled{opacity:.45}#nfertig{width:100%;min-height:52px;border-radius:12px;background:var(--ak);color:#14161a;font-weight:700}
#dlg #dja{flex:2;background:var(--ak);color:#14161a}#dlg #dja:disabled{background:var(--li);color:var(--ls)}
</style></head><body>
<header><button class="kn" id="heim">‹ Übersicht</button><h1 id="titel">omdphoto</h1><button class="kn" id="neu">Neu einlesen</button><button class="kn" id="ende">✕ Beenden</button>
<div class="seg" id="fsicht"><button data-v="alle">Alle</button><button data-v="markiert">Markiert</button><button data-v="stern">Sterne</button></div>
<div class="seg" id="fart"><button data-v="markiert">Wie markiert</button><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button><button data-v="alles">Alles</button></div></header>
<div id="meld" role="status"></div><main><div id="akt" hidden><span id="akti"></span><select id="sort" aria-label="Sortieren"><option value="zeit-ab">Aufnahme: neueste zuerst</option><option value="zeit-auf">Aufnahme: älteste zuerst</option><option value="name-auf">Name: aufsteigend</option><option value="name-ab">Name: absteigend</option></select><button class="kn" id="alle">Alle auswählen</button></div><div id="raster"></div></main>
<footer><div id="info"></div><button id="los" disabled>Laden</button></footer>
<div id="gross" hidden><div id="gbild"><img id="gimg" alt=""></div><div id="gtext" role="status"></div><div id="gexif" hidden></div><div id="gart" class="seg" hidden><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button></div>
<div class="o"><button class="kn" id="gzu">Schließen</button><div id="gname"></div><button class="kn" id="gw">Auswählen</button></div>
<div class="n"><button class="kn" id="gv">‹ Zurück</button><button class="kn" id="g1">1:1</button><button class="kn" id="gx" aria-pressed="false">EXIF</button><button class="kn" id="gn">Weiter ›</button></div></div>
<div id="frage"><div><h2 id="fh">Kamera wird gesucht …</h2><p id="fp"></p><div id="fk" hidden>
<button class="haupt" data-v="markiert"></button><button data-v="stern">Bilder mit Sternen</button><button data-v="alle"></button></div><button id="fheim">‹ Übersicht</button><button id="fende">✕ Beenden</button></div></div>
<div id="dlg" hidden role="dialog" aria-modal="true" aria-labelledby="dt"><div><h2 id="dt">Herunterladen</h2><fieldset><legend>Welche Bilder?</legend><div id="dq"></div></fieldset>
<fieldset id="dz"><legend>Wohin?</legend><label><input type="radio" name="dz" value="ordner"><span>Ordner<small id="dzo">Dateien-App → a-Shell mini → Kamerabilder</small></span></label><label><input type="radio" name="dz" value="fotos"><span>Fotos-App<small>Direkt in deine Mediathek</small></span></label><div id="dn">So wird gespeichert, zum Beispiel: <b id="dnb"></b><br><button id="dna" type="button">Ordner und Namen ändern …</button></div></fieldset>
<fieldset id="da" hidden><legend id="dal"></legend><label><input type="radio" name="da" value="nein"><span>Überspringen</span></label><label><input type="radio" name="da" value="ja"><span id="dat"></span></label></fieldset>
<p id="dnote"></p><div class="z"><button id="dnein">Abbrechen</button><button id="dja">Laden</button></div></div></div>
<div id="nd" hidden role="dialog" aria-modal="true" aria-labelledby="ndt"><div><h1 id="ndt">Ordner und Dateinamen</h1>
<section class="card"><div class="cardHead"><h2>Voreinstellung</h2></div><select id="nprof" aria-label="Voreinstellung"></select><div class="z"><input type="text" id="nname" placeholder="Name, z. B. Urlaub" aria-label="Name der Voreinstellung"><button class="kn" id="nsich">Speichern</button><button class="kn" id="nweg">Löschen</button></div></section>
<!--KARTEN-ANFANG--><section class="card">
        <div class="cardHead"><span class="ic"><svg class="i" viewBox="0 0 24 24"><path d="M4 4v13a2 2 0 0 0 2 2h4"/><path d="M4 9h6"/><rect x="12" y="6" width="9" height="6" rx="1.5"/><rect x="12" y="15" width="9" height="6" rx="1.5"/></svg></span><h2>Unterordner</h2></div>
        <div class="stack">
          <select id="folderPreset">
            <option value="{Jahr}/{Datum}">Jahr › Datum</option>
            <option value="{Datum}">Datum</option>
            <option value="{Jahr}/{Datum} {Text}">Jahr › Datum + Freitext</option>
            <option value="{Jahr}/{Monat}">Jahr › Monat</option>
            <option value="{Jahr}/{Monat}/{Tag}">Jahr › Monat › Tag</option>
            <option value="">keine Unterordner</option>
            <option value="*">eigenes Muster …</option>
          </select>
          <textarea id="folderPattern" data-pattern="1" rows="1" spellcheck="false"></textarea>
        </div>
      </section>

      <section class="card">
        <div class="cardHead"><span class="ic"><svg class="i" viewBox="0 0 24 24"><path d="M4 7V5h16v2"/><path d="M12 5v14"/><path d="M9 19h6"/></svg></span><h2>Dateiname</h2><span class="sub">Platzhalter antippen</span></div>
        <textarea id="namePattern" data-pattern="1" rows="1" spellcheck="false"></textarea>
        <div class="tokens" id="tokens"></div>
        <div class="hint" style="margin-top:6px">{Datum} und {Zeit} sind der <b>Aufnahmezeitpunkt</b> aus den EXIF-Daten des Fotos.</div>
        <div class="lbl" style="margin-top:10px">Freitext für {Text}</div>
        <input type="text" id="freeText" placeholder="z. B. Kroatien">
        <div class="fmtRow"><span>Datum</span><div class="seg2" data-key="dateFmt"><button type="button" data-v="compact">20261128</button><button type="button" data-v="iso">2026-11-28</button></div></div>
        <div class="fmtRow"><span>Uhrzeit</span><div class="seg2" data-key="timeFmt"><button type="button" data-v="compact">101530</button><button type="button" data-v="dash">10-15-30</button><button type="button" data-v="dot">10.15.30</button></div></div>
        <div class="counter">Zähler ab <input type="number" id="counterStart" min="0" value="1"> mit <input type="number" id="counterDigits" min="1" max="8" value="4"> Stellen</div>
      </section><!--KARTEN-ENDE-->
<section class="card"><label><input type="checkbox" id="optPair"><span>RAW und JPEG gleicher Name</span></label><label><input type="checkbox" id="optLower"><span>Endung klein schreiben (.orf, .jpg)</span></label></section>
<section class="card"><div class="cardHead"><h2>So wird gespeichert</h2></div><div id="nbsp"></div></section>
<button id="nfertig">Fertig</button></div></div>
<script>
/*NAMEN-ANFANG*/
// Aus FotoDownload 0.9.7 uebernommen (bauen.py). Aenderungen nur dort.
const FDN = (() => {
'use strict';
function parseExifDate(s, sub){
  const m = /^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})/.exec(s || '');
  if (!m || m[1] === '0000' || +m[2] < 1 || +m[2] > 12 || +m[3] < 1) return null;
  return { Y:+m[1], M:+m[2], D:+m[3], h:+m[4], m:+m[5], s:+m[6], ms: ((sub || '').replace(/\D/g,'') + '000').slice(0,3) };
}
function dateFromMs(ms){
  const d = new Date(ms);
  return { Y:d.getFullYear(), M:d.getMonth()+1, D:d.getDate(), h:d.getHours(), m:d.getMinutes(), s:d.getSeconds(), ms: String(d.getMilliseconds()).padStart(3,'0') };
}
function dateKey(d){ return d.Y*1e10 + d.M*1e8 + d.D*1e6 + d.h*1e4 + d.m*100 + d.s + (+d.ms)/1000; }

/* ---------- Namen bilden ---------- */
const TOKEN_LIST = ['Datum','Zeit','Jahr','Monat','Tag','Std','Min','Sek','Ms','Original','Kamera','Zähler','Text'];
function normTok(t){ return t.toLowerCase().replace(/ä/g,'ae').replace(/ö/g,'oe').replace(/ü/g,'ue'); }
function tokenValues(rep, S, counter){
  const d = rep.date, p2 = n => String(n).padStart(2,'0');
  const datum = S.dateFmt === 'compact' ? `${d.Y}${p2(d.M)}${p2(d.D)}` : `${d.Y}-${p2(d.M)}-${p2(d.D)}`;
  const sep = S.timeFmt === 'compact' ? '' : S.timeFmt === 'dot' ? '.' : '-';
  const zeit = [p2(d.h), p2(d.m), p2(d.s)].join(sep);
  const cam = (rep.model || '').replace(new RegExp('^' + (rep.make || '').split(' ')[0] + '\\s*', 'i'), '').replace(/\s+/g, '-');
  return {
    datum, zeit, jahr: String(d.Y), monat: p2(d.M), tag: p2(d.D), std: p2(d.h), min: p2(d.m), sek: p2(d.s), ms: d.ms,
    original: rep.base, kamera: cam || 'Kamera', zaehler: String(counter).padStart(Math.max(1, +S.counterDigits || 1), '0'),
    text: (S.text || '').trim()
  };
}
function applyPattern(pat, vals){
  return (pat || '').replace(/\{([^}]+)\}/g, (all, t) => { const v = vals[normTok(t.trim())]; return v != null ? v : all; });
}
function cleanSegment(s){
  s = s.replace(/[\/\\:*?"<>|\x00-\x1f]/g, '-');
  s = s.replace(/[ _\-]{2,}/g, run => run.includes('_') ? '_' : run.includes('-') ? '-' : ' ');
  s = s.replace(/^[ _\-.]+|[ _\-.]+$/g, '');
  return s.slice(0, 200);
}
function buildFolder(pat, vals){
  return applyPattern(pat, vals).split('/').map(cleanSegment).filter(Boolean);
}

/** Fasst RAW+JPG (gleicher Name im gleichen Ordner) zu Einheiten zusammen. */
function makeUnits(items, S){
  const map = new Map(), units = [];
  for (const it of items){
    const key = S.pairSameName ? it.pairKey : it.id;
    let u = map.get(key);
    if (!u){ u = { key, members: [] }; map.set(key, u); units.push(u); }
    u.members.push(it);
  }
  for (const u of units){
    u.rep = u.members.find(m => m.dateSrc === 'exif' && m.kind === 'jpg') || u.members.find(m => m.dateSrc === 'exif') || u.members[0];
    u.sortKey = dateKey(u.rep.date);
  }
  units.sort((a,b) => a.sortKey - b.sortKey || a.rep.name.localeCompare(b.rep.name) || a.rep.path.localeCompare(b.rep.path));
  return units;
}
/** Plant Zielordner und Namen ohne Blick auf den Zielordner (für Vorschau und als Ausgangspunkt). */
function planNames(items, S){
  const units = makeUnits(items, S);
  let n = +S.counterStart || 0;
  const used = new Set();
  for (const u of units){
    const vals = tokenValues(u.rep, S, n++);
    u.folder = buildFolder(S.folderPattern, vals);
    let base = cleanSegment(applyPattern(S.namePattern, vals)) || 'Bild';
    const fk = u.folder.join('/').toLowerCase() + '/';
    let b = base, k = 2;
    while (u.members.some(m => used.has(fk + (b + '.' + m.ext).toLowerCase())) ) b = base + '_' + k++;
    u.base = b;
    for (const m of u.members){
      m.targetExt = S.lowerExt ? m.ext.toLowerCase() : m.origExt;
      used.add(fk + (b + '.' + m.ext).toLowerCase());
    }
  }
  return units;
}

const DEFAULTS = { namePattern:'{Datum}_{Zeit}_{Original}', folderPattern:'{Jahr}/{Datum}', text:'', dateFmt:'compact', timeFmt:'compact',
  counterStart:1, counterDigits:4, pairSameName:true, pairSelect:true, lowerExt:true, verify:true };
return {TOKEN_LIST, DEFAULTS, parseExifDate, planNames};
})();
/*NAMEN-ENDE*/
</script>
<script>
'use strict';
const ZIELTEXT=__ZIEL__;if(ZIELTEXT.startsWith('im '))document.getElementById('dzo').textContent=ZIELTEXT.slice(11,-1);
/*EXIF-ANFANG*/
// Aufnahmedaten aus JPEG und ORF lesen. Derselbe Text steht auch in omdphoto.py (zwischen den Marken).
const EXIF_NAMEN = {brennweite: 'Brennweite', belichtung: 'Belichtungszeit', blende: 'Blende', iso: 'ISO', kamera: 'Kamera', objektiv: 'Objektiv', datum: 'Datum', uhrzeit: 'Uhrzeit', format: 'Format'};
function exifLesen(puffer) {
  const v = new DataView(puffer), n = v.byteLength, r = {};
  const txt = (o, l) => { let s = ''; for (let i = 0; i < l && o + i < n; i++) { const c = v.getUint8(o + i); if (!c) break; s += String.fromCharCode(c); } return s.trim(); };
  let t = 0;
  if (n < 12) return r;
  if (v.getUint16(0) === 0xFFD8) {
    let p = 2; t = -1;
    while (p + 10 < n && v.getUint8(p) === 0xFF && v.getUint8(p + 1) !== 0xDA) {
      if (v.getUint8(p + 1) === 0xE1 && txt(p + 4, 4) === 'Exif') { t = p + 10; break; }
      p += 2 + v.getUint16(p + 2);
    }
    if (t < 0) return r;
  }
  const ifd = (start, basis, le) => {
    const m = new Map(); if (start < 0 || start + 2 > n) return m;
    const z = v.getUint16(start, le);
    for (let i = 0; i < z && start + 14 + 12 * i <= n; i++) {
      const o = start + 2 + 12 * i, typ = v.getUint16(o + 2, le), l = v.getUint32(o + 4, le);
      const g = l * ([0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8, 4][typ] || 1);
      m.set(v.getUint16(o, le), {typ, l, o: g > 4 ? basis + v.getUint32(o + 8, le) : o + 8, le});
    }
    return m;
  };
  const zahl = e => { if (!e || e.o + 2 > n) return null; if (e.typ === 3) return v.getUint16(e.o, e.le); if (e.o + 4 > n) return null; if (e.typ === 4 || e.typ === 13) return v.getUint32(e.o, e.le);
    if ((e.typ === 5 || e.typ === 10) && e.o + 8 <= n) { const b = v.getUint32(e.o + 4, e.le); return b ? v.getUint32(e.o, e.le) / b : null; } return null; };
  const wort = e => e ? txt(e.o, e.l) : '';
  if (t + 8 > n) return r;
  const le = v.getUint16(t) === 0x4949, a = ifd(t + v.getUint32(t + 4, le), t, le);
  const ab0 = t + v.getUint32(t + 4, le), folge = ab0 + 2 <= n ? ab0 + 2 + 12 * v.getUint16(ab0, le) : n;   // eingebettetes Vorschaubild
  if (folge + 4 <= n && v.getUint32(folge, le)) { const q = ifd(t + v.getUint32(folge, le), t, le), vo = zahl(q.get(0x201)), vl = zahl(q.get(0x202)); if (vo && vl && t + vo + vl <= n && v.getUint16(t + vo) === 0xFFD8) r.mini = [t + vo, vl]; }
  const zeiger = zahl(a.get(0x8769)), x = zeiger ? ifd(t + zeiger, t, le) : new Map();
  r.kamera = wort(a.get(0x110)); r.dreh = zahl(a.get(0x112));
  const st = a.get(0x4746); if (st && st.typ === 3 && st.o + 2 <= n) { r.sterne = zahl(st); r.sterneOrt = st.o; r.le = le; } r.f = zahl(x.get(0x829D)); r.t = zahl(x.get(0x829A)); r.mm = zahl(x.get(0x920A)); r.iso = zahl(x.get(0x8827));
  r.wann = wort(x.get(0x9003)) || wort(a.get(0x132)); r.objektiv = wort(x.get(0xA434));
  const mk = x.get(0x927C);
  if (!r.objektiv && mk) {   // Objektivname in den Herstellerangaben von Olympus / OM System
    const kopf = txt(mk.o, 10), weit = kopf === 'OM SYSTEM' ? 16 : kopf === 'OLYMPUS' ? 12 : 0;
    if (weit && mk.o + weit < n) {
      const ml = v.getUint16(mk.o + weit - 4) === 0x4949, q = ifd(mk.o + weit, mk.o, ml).get(0x2010);
      if (q) r.objektiv = wort(ifd(q.typ === 7 ? q.o : mk.o + zahl(q), mk.o, ml).get(0x203));
    }
  }
  return r;
}
function exifWert(feld, r, arten) {
  const de = (z, s) => z.toLocaleString('de-DE', {maximumFractionDigits: s, useGrouping: false}), w = (r.wann || '').match(/^(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d)/);
  switch (feld) {
    case 'brennweite': return r.mm ? de(r.mm, 1) + ' mm' : '–';
    case 'belichtung': return r.t ? (r.t < .3 ? '1/' + Math.round(1 / r.t) : de(r.t, 1)) + ' s' : '–';
    case 'blende': return r.f ? 'f/' + de(r.f, 1) : '–';
    case 'iso': return r.iso ? String(r.iso) : '–';
    case 'kamera': return r.kamera || '–';
    case 'objektiv': return r.objektiv || '–';
    case 'datum': return w ? w[3] + '.' + w[2] + '.' + w[1] : '–';
    case 'uhrzeit': return w ? w[4] : '–';
    case 'format': return arten.includes('film') ? 'Video' : arten.includes('jpg') ? (arten.includes('raw') ? 'JPEG + RAW' : 'JPEG') : 'RAW';
  }
}
function exifZeigen(kasten, felder, r, arten) {
  kasten.replaceChildren();
  if (!felder.length) { kasten.textContent = 'In den Einstellungen ist nichts ausgewählt.'; return; }
  for (const f of felder) {
    const z = document.createElement('div'), a = document.createElement('span'), b = document.createElement('b');
    a.textContent = EXIF_NAMEN[f]; b.textContent = exifWert(f, r, arten); z.append(a, b); kasten.append(z);
  }
}
/*EXIF-ENDE*/
const EXIF_FELDER='__EXIF__'.split(',').filter(f=>EXIF_NAMEN[f]);
const $=i=>document.getElementById(i);
let ziel='ordner',sort='zeit-ab',gefragt=false,st=null,artM='markiert',beendet=false,gruppen=[],sicht='alle',art='jpg',wahl=new Set(),offen=-1,job=null,verbunden=false,liest=false,lief=false,schluss='';
try{ziel=localStorage.getItem('kb-ziel')||ziel;art=localStorage.getItem('kb-art')||art;const s=localStorage.getItem('kb-sort');if([...$('sort').options].some(o=>o.value===s))sort=s}catch(e){}
$('sort').value=sort;
const mb=b=>(b/1e6).toLocaleString('de-DE',{maximumFractionDigits:b<1e7?1:0})+' MB';
const api=(p,d)=>fetch(p,d?{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify(d)}:{cache:'no-store'}).then(r=>r.json());
const A=()=>sicht==='markiert'?artM:art;
const dateien=g=>{const a=A();return g.d.filter(b=>a==='alles'||(a==='markiert'?b.markiert:b.art===a))};
// Dateien fuer Bilder aus anderen Ansichten: "Wie markiert" gilt nur fuer markierte, sonst JPEG/RAW/Alles
const dateienX=g=>{const a=A()==='markiert'&&!g.markiert?art:A();return g.d.filter(b=>a==='alles'||(a==='markiert'?b.markiert:b.art===a))};
const fertig=b=>ziel==='fotos'?b.fotos:b.da;
const sichtbar=()=>gruppen.filter(g=>dateien(g).length&&(sicht==='alle'||(sicht==='stern'?g.sterne>0:g.markiert)));
const bildvon=g=>(g.d.find(b=>b.art==='jpg')||g.d[0]);
const url=(a,g)=>{const b=bildvon(g);return '/'+a+'?p='+encodeURIComponent(b.path)+'&v='+b.size+'-2'};
function datum(t){const[j,m,d]=t.split('-');const x=new Date(j,m-1,d);return x.toLocaleDateString('de-DE',{weekday:'long',day:'numeric',month:'long',year:'numeric'})}
// Zeit aus der Dateiliste der Kamera (auf 2 s genau); bei gleicher Zeit entscheidet der Name
const N=new Intl.Collator('de',{numeric:true}),kurz=g=>g.s.split('/').pop();
function ordnen(){const nm=(x,y)=>N.compare(kurz(x),kurz(y))||N.compare(x.s,y.s),zt=(x,y)=>(x.tag+x.zeit<y.tag+y.zeit?-1:x.tag+x.zeit>y.tag+y.zeit?1:0)||N.compare(x.s,y.s),f=sort.startsWith('name')?nm:zt,v=sort.endsWith('ab')?-1:1;gruppen.sort((x,y)=>v*f(x,y))}
$('sort').onchange=e=>{sort=e.target.value;try{localStorage.setItem('kb-sort',sort)}catch(x){}ordnen();malen();scrollTo(0,0)};
async function einlesen(){
 if(liest||beendet)return;liest=true;$('neu').disabled=true;if(!gruppen.length)$('info').textContent='Kamera wird gelesen …';
 try{const a=await api('/api/liste');
  if(a.fehler){verbunden=false;$('meld').textContent='Keine Verbindung zur Kamera. WLAN an der Kamera starten und das Gerät in den Einstellungen damit verbinden. Es geht dann von selbst weiter.'}
  else{verbunden=true;$('meld').textContent='';$('titel').textContent='omdphoto · '+a.modell;
   const m=new Map();for(const b of a.bilder){const s=b.path.replace(/\.[^.]+$/,'');if(!m.has(s))m.set(s,{s,d:[],markiert:false,sterne:0,tag:b.tag,zeit:b.zeit});const g=m.get(s);g.d.push(b);g.markiert=g.markiert||b.markiert}
   gruppen=[...m.values()];ordnen();
   for(const s of wahl)if(!m.has(s))wahl.delete(s);if(!gefragt)fragen();else{if(sicht==='stern')sterneholen();malen()}}
 }catch(e){verbunden=false;$('meld').textContent='Das Programm antwortet nicht. Bitte über das omdphoto-Symbol auf dem Home-Bildschirm neu starten.'}
 if(!verbunden&&!gefragt){$('fh').textContent='Keine Kamera gefunden';$('fp').textContent=$('meld').textContent;$('fk').hidden=true}
 liest=false;$('neu').disabled=false;leiste()}
function fragen(){const n=gruppen.filter(g=>g.markiert).length,k=$('fk').children;
 $('fh').textContent=$('titel').textContent.split(' · ')[1]+' ist verbunden';$('fp').textContent='Was möchtest du sehen?';
 k[0].textContent='Markierte Bilder ('+n+')';k[0].disabled=!n;k[0].className=n?'haupt':'';k[0].style.opacity=n?1:.45;k[2].textContent='Alle Bilder ('+gruppen.length+')';k[2].className=n?'':'haupt';$('fk').hidden=false}
$('heim').onclick=$('fheim').onclick=()=>{beendet=true;location.href='/'};
$('fende').onclick=()=>$('ende').click();
$('fk').onclick=e=>{const v=e.target.dataset.v;if(!v)return;gefragt=true;$('frage').hidden=true;zurSicht(v)};
function zurSicht(v){sicht=v;schluss='';if(v==='stern'&&!st)sterneholen();malen()}
async function sterneholen(){
 st={laeuft:true,nr:0,anzahl:0};
 try{await api('/api/sterne',{});for(;;){const a=await api('/api/sterne');let neu=false;
   for(const g of gruppen){const w=a.werte[g.s]||0;if(w!==g.sterne){g.sterne=w;neu=true}}
   st=a;if(neu&&offen<0)malen();else aktion();if(!a.laeuft||beendet)break;await new Promise(f=>setTimeout(f,600))}
  if(offen<0)malen()}catch(e){st=null}}
function aktion(){const v=sichtbar(),n=v.filter(g=>wahl.has(g.s)).length;$('akt').hidden=!gruppen.length;
 $('akti').textContent=sicht==='stern'&&st&&st.laeuft?'Sterne werden gelesen: '+st.nr+' von '+st.anzahl:n||wahl.size?n+' von '+v.length+' ausgewählt'+(wahl.size>n?' · '+wahl.size+' in allen Ansichten':''):v.length+(v.length===1?' Bild':' Bilder');
 $('alle').hidden=!v.length;$('alle').textContent=v.length&&n===v.length?'Auswahl aufheben':'Alle auswählen'}
$('alle').onclick=()=>{const v=sichtbar(),an=v.every(g=>wahl.has(g.s));v.forEach(g=>an?wahl.delete(g.s):wahl.add(g.s));zeigen()};
function malen(){
 for(const[i,w]of[['fsicht',sicht],['fart',A()]])for(const b of $(i).children)b.setAttribute('aria-pressed',b.dataset.v===w);
 $('fsicht').children[1].textContent='Markiert ('+gruppen.filter(g=>g.markiert).length+')';$('fart').children[0].hidden=sicht!=='markiert';
 const r=$('raster');r.textContent='';let tag='',gr;const v=sichtbar(),nachName=sort.startsWith('name');
 if(nachName){gr=document.createElement('div');gr.className='gr';gr.style.marginTop='12px';r.append(gr)}
 if(!v.length&&verbunden&&!(sicht==='stern'&&(!st||st.laeuft))){const p=document.createElement('p');p.textContent=sicht==='markiert'?'In der Kamera sind keine passenden Bilder markiert.':sicht==='stern'?'Keine passenden Bilder mit Sternen gefunden. Geprüft: '+st.anzahl+', davon mit Sterne-Feld: '+st.feld+(st.fehler?', nicht lesbar: '+st.fehler:'')+'.':'Keine passenden Bilder auf der Karte.';r.append(p)}
 v.forEach((g,i)=>{
  if(!nachName&&g.tag!==tag){tag=g.tag;const t=tag,k=document.createElement('div');k.className='tag';const h=document.createElement('h2');h.textContent=datum(t);
   const b=document.createElement('button');b.textContent='Tag auswählen';b.onclick=()=>{const x=sichtbar().filter(q=>q.tag===t),an=x.every(q=>wahl.has(q.s));x.forEach(q=>an?wahl.delete(q.s):wahl.add(q.s));zeigen()};
   k.append(h,b);gr=document.createElement('div');gr.className='gr';r.append(k,gr)}
  const e=document.createElement('div');e.className='k';e.dataset.s=g.s;
  const b=document.createElement('button');b.className='b';b.setAttribute('aria-label',bildvon(g).name+' groß ansehen');b.onclick=()=>auf(i);
  const im=document.createElement('img');im.loading='lazy';im.alt='';im.src=url('klein',g);b.append(im);e.append(b);
  if(g.markiert){const m=document.createElement('span');m.className='m';m.textContent='Markiert '+g.d.filter(b=>b.markiert).map(b=>b.ext).join('+');e.append(m)}
  if(g.sterne){const t=document.createElement('span');t.className='t';t.textContent='★'.repeat(g.sterne);e.append(t)}
  const w=document.createElement('button');w.className='w';w.setAttribute('aria-label',bildvon(g).name+' auswählen');w.innerHTML='<i>✓</i>';w.onclick=()=>um(g);e.append(w);
  const u=document.createElement('div');u.className='u';const n=document.createElement('span');n.textContent=g.s.split('/').pop();
  const x=document.createElement('span');for(const d of g.d){const y=document.createElement('b');y.dataset.p=d.path;y.textContent=' '+d.ext;x.append(y)}
  u.append(n,x);e.append(u);gr.append(e)});
 zeigen()}
function um(g){wahl.has(g.s)?wahl.delete(g.s):wahl.add(g.s);zeigen()}
function zeigen(){
 const da=new Map(gruppen.flatMap(g=>g.d.map(b=>[b.path,b.da||b.fotos])));
 for(const e of document.querySelectorAll('.k')){const an=wahl.has(e.dataset.s);e.classList.toggle('an',an);e.querySelector('.w').setAttribute('aria-pressed',an);
  for(const y of e.querySelectorAll('[data-p]')){y.className=da.get(y.dataset.p)?'da':'';y.title=y.className?'schon geladen':''}}
 const g=sichtbar()[offen];if(g){$('gw').classList.toggle('an',wahl.has(g.s));$('gw').textContent=wahl.has(g.s)?'✓ Ausgewählt':'Auswählen'}
 aktion();leiste()}
const NAME={alle:'Alle',markiert:'Markiert',stern:'Sterne'};
// Moegliche Umfaenge fuers Laden: nur diese Ansicht oder mehrere zusammen
function umfang(){const v=sichtbar(),wa=gruppen.filter(g=>wahl.has(g.s)),wv=v.filter(g=>wahl.has(g.s)),o=[],m=gruppen.filter(g=>g.markiert),s=gruppen.filter(g=>g.sterne>0);
 const dazu=(t,g)=>{const d=[...new Set(g.flatMap(dateienX))];if(d.length)o.push({t,g:g.filter(x=>dateienX(x).length).length,d,neu:d.filter(b=>!fertig(b))})};
 if(wa.length){dazu('Auswahl in „'+NAME[sicht]+'“',wv);if(wa.length>wv.length)dazu('Auswahl aus allen Ansichten',wa)}
 else{const u=gruppen.filter(g=>g.markiert||g.sterne>0),lauf=st&&st.laeuft;
  if(sicht==='markiert')dazu('Alle markierten',v);if(sicht==='stern'&&!lauf)dazu('Alle mit Sternen',v);
  if(sicht==='alle'){dazu('Alle markierten',m);if(!lauf)dazu('Alle mit Sternen',s)}
  if(!lauf&&m.length&&s.length)dazu('Markierte und mit Sternen zusammen',u);
  if(sicht==='alle')dazu('Alle Bilder auf der Karte',v)}
 return o}
function leiste(){
 const l=$('los'),i=$('info');
 if(job&&job.laeuft){l.disabled=false;l.className='stop';l.textContent='Abbrechen';
  i.textContent=(job.warten?'Verbindung weg – warte auf die Kamera … ':job.name+' ')+'('+job.nr+' von '+job.anzahl+', '+mb(job.bytes)+' von '+mb(job.gesamt)+')';
  const b=document.createElement('div');b.id='bal';b.innerHTML='<i></i>';b.firstChild.style.width=(job.gesamt?100*job.bytes/job.gesamt:0)+'%';i.append(b);return}
 l.className='';const o=umfang(),n=wahl.size,x=o[0];l.disabled=!verbunden||!o.length;l.textContent='Laden …';
 if(liest&&!gruppen.length)return;
 if(!n&&(schluss||sicht==='alle'||!x)){i.textContent=schluss||'Bilder über den Kreis auswählen, zum Ansehen antippen.';return}
 const s=x?x.d.reduce((a,b)=>a+b.size,0):0;i.textContent=x?x.t+': '+zahl(x.d)+', '+mb(s):''}
const zahl=d=>d.length+(d.length===1?' Datei':' Dateien');
// ---- Ordner und Dateinamen nach den Regeln von FotoDownload (FDN, beim Bauen von dort uebernommen) ----
const NG=__NAMEN__,NFEST={'*standard':['Standard (wie FotoDownload)',{}],'*kamera':['Kameraname behalten, ein Ordner je Tag',{folderPattern:'{Datum}',namePattern:'{Original}',dateFmt:'iso',lowerExt:false}]};
let S=Object.assign({},FDN.DEFAULTS,NG.S||{}),nprofile=NG.profile||{},nprofil=NG.S?NG.profil||'':'*standard';
const nsichern=()=>api('/api/namen',{S,profile:nprofile,profil:nprofil}).catch(()=>{});
const nteil=(b,x)=>{const n=b.name,p=n.lastIndexOf('.'),[Y,M,D]=b.tag.split('-').map(Number),[h,m,s]=b.zeit.split(':').map(Number);
 const r={id:b.path,path:b.path,name:n,base:n.slice(0,p),origExt:n.slice(p+1),ext:n.slice(p+1).toLowerCase(),kind:b.art==='jpg'?'jpg':b.art==='raw'?'raw':'video',pairKey:b.path.replace(/\.[^.]+$/,''),date:{Y,M,D,h,m,s,ms:'000'},dateSrc:'datei',make:'',model:$('titel').textContent.split(' · ')[1]||''};
 if(x){const d=FDN.parseExifDate(x.dto,x.sub)||FDN.parseExifDate(x.dt,x.sub);if(d){r.date=d;r.dateSrc='exif'}r.make=x.make;r.model=x.model||r.model}return r};
// Nur wenn der Name es braucht, vorher die Aufnahmedaten lesen: die Dateiliste der Kamera kennt die Zeit nur auf 2 s genau
const nexif=()=>/\{\s*(zeit|std|min|sek|ms|kamera|z[äa]e?hler)\s*\}/i.test(S.namePattern+S.folderPattern);
function nbeispiel(b){const it=nteil(b||{path:'/DCIM/100OMSYS/P1010001.ORF',name:'P1010001.ORF',art:'raw',tag:'2026-12-31',zeit:'10:15:30'}),u=FDN.planNames([it],S)[0];return [...u.folder,u.base+'.'+it.targetExt].join(' › ')}
async function nplan(d,melde,halt){
 const vor=new Map();for(const b of d){const k=S.pairSameName?b.path.replace(/\.[^.]+$/,''):b.path,a=vor.get(k);if(!a||(b.art==='jpg'&&a.art!=='jpg'))vor.set(k,b)}
 const x=new Map();if(nexif()){const l=[...vor].filter(([,b])=>b.art!=='film');let i=0,n=0;
  await Promise.all([0,1].map(async()=>{while(i<l.length&&!halt()){const [k,b]=l[i++],a=await fetch('/api/exif?p='+encodeURIComponent(b.path));if(!a.ok)throw new Error('Kamera');x.set(k,await a.json());melde(++n,l.length)}}))}
 return FDN.planNames(d.map(b=>nteil(b,x.get(S.pairSameName?b.path.replace(/\.[^.]+$/,''):b.path))),S).map(u=>({ordner:u.folder,base:u.base,paar:!!S.pairSameName,teile:u.members.map(m=>[m.path,m.targetExt])}))}
const nhoch=()=>{for(const t of $('nd').querySelectorAll('textarea')){t.style.height='auto';t.style.height=t.scrollHeight+2+'px'}};
function nzeigen(){$('namePattern').value=S.namePattern;$('folderPattern').value=S.folderPattern;$('freeText').value=S.text||'';$('counterStart').value=S.counterStart;$('counterDigits').value=S.counterDigits;$('optPair').checked=S.pairSameName;$('optLower').checked=S.lowerExt;
 for(const g of $('nd').querySelectorAll('.seg2'))for(const b of g.children){b.classList.toggle('on',b.dataset.v===S[g.dataset.key]);b.setAttribute('aria-pressed',b.dataset.v===S[g.dataset.key])}
 const q=$('nprof');q.textContent='';for(const [v,t] of [['','– eigene Einstellungen –'],...Object.entries(NFEST).map(([k,a])=>[k,a[0]]),...Object.keys(nprofile).sort((a,b)=>a.localeCompare(b)).map(n=>['='+n,n])]){const o=document.createElement('option');o.value=v;o.textContent=t;q.append(o)}
 q.value=nprofil;if(q.selectedIndex<0)q.value=nprofil='';$('nweg').disabled=!nprofil.startsWith('=');nmuster();nhoch()}
function nmuster(){const p=[...$('folderPreset').options].find(o=>o.value===S.folderPattern);$('folderPreset').value=p?p.value:'*';$('nbsp').textContent=nbeispiel(dopt[dwahl]&&dopt[dwahl].d[0])}
function nneu(){S.namePattern=$('namePattern').value;S.folderPattern=$('folderPattern').value;S.text=$('freeText').value;S.counterStart=Math.max(0,parseInt($('counterStart').value)||0);S.counterDigits=Math.min(8,Math.max(1,parseInt($('counterDigits').value)||1));S.pairSameName=$('optPair').checked;S.lowerExt=$('optLower').checked;
 if(nprofil){nprofil='';$('nprof').value='';$('nweg').disabled=true}nmuster();nhoch()}
let nfeld=null;
for(const t of $('nd').querySelectorAll('textarea')){t.addEventListener('focus',()=>{nfeld=t});t.addEventListener('keydown',e=>{if(e.key==='Enter')e.preventDefault()})}
for(const t of FDN.TOKEN_LIST){const b=document.createElement('button');b.type='button';b.textContent=t;b.onpointerdown=e=>e.preventDefault();b.onclick=()=>{const f=nfeld||$('namePattern'),a=f.selectionStart,z=f.selectionEnd,x='{'+t+'}';f.value=f.value.slice(0,a)+x+f.value.slice(z);f.setSelectionRange(a+x.length,a+x.length);nneu()};$('tokens').append(b)}
$('nd').addEventListener('input',e=>{if(e.target.closest('#nprof,#nname,#folderPreset'))return;if(e.target.matches('textarea'))e.target.value=e.target.value.replace(/[\r\n]+/g,'');nneu()});
$('nd').addEventListener('click',e=>{const b=e.target.closest('.seg2 button');if(b){S[b.parentNode.dataset.key]=b.dataset.v;nneu();const p=nprofil;nzeigen();nprofil=p}});
$('folderPreset').onchange=e=>{if(e.target.value==='*')$('folderPattern').focus();else{$('folderPattern').value=e.target.value;nneu()}};
$('nprof').onchange=e=>{nprofil=e.target.value;const p=nprofil.startsWith('*')?NFEST[nprofil][1]:nprofile[nprofil.slice(1)];if(p)S=Object.assign({},FDN.DEFAULTS,p);$('nname').value=nprofil.startsWith('=')?nprofil.slice(1):'';nzeigen()};
$('nsich').onclick=()=>{const n=$('nname').value.trim();if(!n){$('nname').focus();return}if(nprofile[n]&&nprofil!=='='+n&&!confirm('„'+n+'“ gibt es schon. Überschreiben?'))return;nprofile[n]=Object.assign({},S);nprofil='='+n;nzeigen();nsichern()};
$('nweg').onclick=()=>{delete nprofile[nprofil.slice(1)];nprofil='';$('nname').value='';nzeigen();nsichern()};
$('dna').onclick=()=>{$('dlg').hidden=true;$('nd').hidden=false;$('nd').scrollTop=0;nzeigen()};
$('nfertig').onclick=()=>{nsichern();$('nd').hidden=true;dialog()};
let dopt=[],dwahl=0,ersetzen=false;
function dialog(){dopt=umfang();if(!dopt.length)return;dwahl=Math.min(dwahl,dopt.length-1);const q=$('dq');q.textContent='';
 dopt.forEach((o,i)=>{const l=document.createElement('label'),r=document.createElement('input');r.type='radio';r.name='dq';r.checked=i===dwahl;r.onchange=()=>{dwahl=i;dialog()};
  const s=document.createElement('span'),k=document.createElement('small'),e={};for(const b of o.d)e[b.ext]=(e[b.ext]||0)+1;
  s.textContent=o.t;k.textContent=o.g+(o.g===1?' Bild':' Bilder')+' · '+Object.entries(e).map(([a,b])=>b+' '+a).join(', ')+' · '+mb(o.d.reduce((a,b)=>a+b.size,0));s.append(k);l.append(r,s);q.append(l)});
 for(const r of document.getElementsByName('dz'))r.checked=r.value===ziel;
 $('dn').hidden=ziel==='fotos';$('dnb').textContent=nbeispiel(dopt[dwahl].d[0]);
 const o=dopt[dwahl],lad=ersetzen?o.d:o.neu,s=lad.reduce((a,b)=>a+b.size,0),alt=o.d.length-o.neu.length,n=[];
 $('da').hidden=!alt;$('dal').textContent=alt+(alt===1?' Datei wurde':' Dateien wurden')+' schon geladen. Was tun?';
 $('dat').textContent=ziel==='fotos'?'Erneut laden (liegt dann doppelt in der Fotos-App)':'Erneut laden und überschreiben';
 for(const r of document.getElementsByName('da'))r.checked=(r.value==='ja')===ersetzen;
 if(!st&&!wahl.size)n.push('Bilder mit Sternen sind erst dabei, wenn du einmal „Sterne“ geöffnet hast.');
 if(ziel==='fotos')n.push('Beim ersten Mal fragt das Gerät um Erlaubnis.');
 $('dnote').textContent=n.join(' ');$('dja').disabled=!lad.length;$('dja').textContent=lad.length?zahl(lad)+' laden, etwa '+Math.max(1,Math.round(s/5e6))+' s':'Alles schon geladen';$('dlg').hidden=false}
$('dz').onchange=e=>{ziel=e.target.value;try{localStorage.setItem('kb-ziel',ziel)}catch(x){}dialog()};
$('da').onchange=e=>{ersetzen=e.target.value==='ja';dialog()};
let nstopp=false;
$('dnein').onclick=()=>{nstopp=true;$('dlg').hidden=true;leiste()};
$('dlg').onclick=e=>{if(e.target===$('dlg'))$('dnein').click()};
$('dja').onclick=async()=>{const d=ersetzen?dopt[dwahl].d:dopt[dwahl].neu,p=d.map(b=>b.path);let einheiten=[];
 if(ziel!=='fotos'){nstopp=false;$('dja').disabled=true;$('dja').textContent='Namen werden vorbereitet …';
  try{einheiten=await nplan(d.filter(b=>!b.da),(a,n)=>{if(!nstopp)$('dja').textContent='Aufnahmedaten: '+a+' von '+n},()=>nstopp)}catch(e){if(!nstopp){$('dlg').hidden=true;$('meld').textContent='Die Aufnahmedaten ließen sich nicht lesen. Ist die Kamera noch verbunden?';leiste()}return}
  if(nstopp)return}
 $('dlg').hidden=true;schluss='';$('meld').textContent='';$('los').disabled=true;
 try{if(navigator.wakeLock)navigator.wakeLock.request('screen').catch(()=>{})}catch(e){}
 try{await api('/api/laden',{pfade:p,ziel,ersetzen,einheiten});lief=true;job=await api('/api/status')}catch(e){$('meld').textContent='Das Programm antwortet nicht.'}leiste()};
async function status(){
 if(beendet)return;
 try{job=await api('/api/status');
  if(job.laeuft)lief=true;
  else if(lief){lief=false;const f=new Set(job.fertig),h=new Set(job.behalten);for(const g of gruppen){for(const b of g.d)if(h.has(b.path))b.da=true;for(const b of g.d)if(f.has(b.path))b[job.ziel==='fotos'?'fotos':'da']=true;if(dateienX(g).some(b=>f.has(b.path))&&dateienX(g).every(b=>b.da||b.fotos))wahl.delete(g.s)}
   schluss=(job.abbruch?'Abgebrochen. ':'')+(job.fertig.length-(job.schon||0))+' geladen in '+Math.round(job.sekunden)+' s'+(job.schon?', '+job.schon+' lagen schon im Zielordner':'')+(job.fehler.length?', '+job.fehler.length+' Fehler':'')+(job.ziel==='fotos'?'. In der Fotos-App.':'. '+ZIELTEXT[0].toUpperCase()+ZIELTEXT.slice(1)+'.');
   $('meld').textContent=job.fehler.join(' · ');zeigen()}
  leiste()}catch(e){}
 setTimeout(status,job&&job.laeuft?400:2500)}
$('los').onclick=async()=>{if(job&&job.laeuft){await api('/api/abbruch',{});return}dwahl=0;ersetzen=false;dialog()};
$('fsicht').onclick=e=>{const v=e.target.dataset.v;if(v)zurSicht(v)};
$('fart').onclick=e=>{const v=e.target.dataset.v;if(!v)return;if(sicht==='markiert')artM=v;else{art=v;try{localStorage.setItem('kb-art',v)}catch(x){}}schluss='';malen()};
$('neu').onclick=()=>{schluss='';st=null;einlesen()};
$('ende').onclick=async()=>{if(job&&job.laeuft&&!confirm('Es wird noch geladen. Trotzdem beenden?'))return;
 beendet=true;try{await api('/api/ende',{heim:true})}catch(e){}document.body.innerHTML='<p style="padding:40px 24px">omdphoto ist beendet. Bleibt dieses Fenster stehen, kannst du es schließen.</p>'};
// ---- Vollbild: k = Vergroesserung (1 = eingepasst), cx/cy = Bildpunkt in der Mitte (0..1) ----
let k=1,cx=.5,cy=.5,orig=0,lade=0,finger=new Map(),start=null,tipp=0,tippzeit=0;
const G=$('gbild'),I=$('gimg');
const pass=()=>{const w=I.naturalWidth||4,h=I.naturalHeight||3,z=Math.min(G.clientWidth/w,G.clientHeight/h);return[w*z,h*z]};
const eins=()=>orig?Math.max(1,orig/(devicePixelRatio||1)/pass()[0]):4;
// Die Bildflaeche liegt zwischen den Leisten, damit nichts das Bild verdeckt. Antippen blendet sie aus: ganze Flaeche.
function platz(){const Q=$('gross'),H=Q.clientHeight;let o=0,u=0;if(!Q.classList.contains('pur')){o=Q.querySelector('.o').offsetHeight;u=Q.querySelector('.n').offsetHeight;
  if(H>=500&&!$('gart').hidden)u=H-$('gart').getBoundingClientRect().top+4}G.style.top=o+'px';G.style.bottom=u+'px'}
function setzen(){platz();const W=G.clientWidth,H=G.clientHeight,[fw,fh]=pass(),max=Math.max(4,eins()*3);k=Math.min(max,Math.max(1,k));
 const w=fw*k,h=fh*k,m=(c,l,L)=>l<=L?.5:Math.min(1-L/2/l,Math.max(L/2/l,c));cx=m(cx,w,W);cy=m(cy,h,H);
 I.style.width=w+'px';I.style.height=h+'px';I.style.transform='translate('+(W/2-cx*w)+'px,'+(H/2-cy*h)+'px)';
 $('g1').textContent=k>1.01?'Ganzes Bild':'1:1'}
function zoom(n,x,y){y-=G.offsetTop;const W=G.clientWidth,H=G.clientHeight,[fw,fh]=pass(),px=cx+(x-W/2)/(fw*k),py=cy+(y-H/2)/(fh*k);k=n;
 const e=Math.min(Math.max(4,eins()*3),Math.max(1,k));cx=px-(x-W/2)/(fw*e);cy=py-(y-H/2)/(fh*e);setzen()}
// RAW: die ins ORF eingebettete Vorschau. Bei S/W-Einstellungen, die nur fuers JPEG gelten, ist sie farbig.
let rawAn=false,rawLauf=0;
const rawVon=g=>g.d.find(b=>b.art==='raw'),alsRaw=g=>!!rawVon(g)&&(rawAn||!g.d.some(b=>b.art==='jpg'));
const rawUrl=g=>{const b=rawVon(g);return '/raw?p='+encodeURIComponent(b.path)+'&v='+b.size};
async function rawZeigen(g,warte){const l=++rawLauf,nur=!g.d.some(b=>b.art==='jpg');$('gtext').textContent='RAW-Vorschau wird geladen …';
 if(warte)await new Promise(f=>setTimeout(f,250));if(l!==rawLauf||offen<0)return;   // beim schnellen Blaettern nicht jedes RAW holen
 const n=new Image();n.src=rawUrl(g);try{await n.decode()}catch(e){if(l===rawLauf)$('gtext').textContent='RAW-Vorschau konnte nicht geladen werden.'+(nur?'':' Zu sehen ist das JPEG.');return}
 if(l!==rawLauf||offen<0)return;I.src=n.src;try{await I.decode()}catch(e){}if(l!==rawLauf||offen<0)return;
 I.style.visibility='';orig=n.naturalWidth;const t=$('gtext').textContent=nur?'Nur RAW vorhanden: eingebettete Vorschau':'RAW: eingebettete Vorschau';setTimeout(()=>{if($('gtext').textContent===t)$('gtext').textContent=''},2500);setzen()}
function artKnoepfe(g){$('gart').hidden=!rawVon(g)||!g.d.some(b=>b.art==='jpg');for(const b of $('gart').children)b.setAttribute('aria-pressed',(b.dataset.v==='raw')===rawAn)}
$('gart').onclick=e=>{const v=e.target.dataset.v,g=sichtbar()[offen];if(!v||!g||(v==='raw')===rawAn)return;rawAn=v==='raw';artKnoepfe(g);
 if(rawAn){lade=0;rawZeigen(g);return}   // Ausschnitt und Zoom bleiben
 rawLauf++;orig=0;lade=0;$('gtext').textContent='';I.src=url('gross',g);if(k>1.01)original()};
async function original(){const g=sichtbar()[offen],b=g&&bildvon(g);if(!g||orig||lade===g.s)return!!orig;
 if(alsRaw(g))return false;if(b.art!=='jpg')return false;
 lade=g.s;$('gtext').textContent='Original wird geladen ('+mb(b.size)+') …';const n=new Image();n.src=url('original',g);
 try{await n.decode()}catch(e){if(lade===g.s&&!alsRaw(g)){lade=0;$('gtext').textContent='Original konnte nicht geladen werden.'}return false}
 if(lade!==g.s||alsRaw(g))return false;lade=0;I.src=n.src;try{await I.decode()}catch(e){}if(sichtbar()[offen]!==g||alsRaw(g))return false;
 orig=n.naturalWidth;$('gtext').textContent='';setzen();return true}
async function einszu(x,y){if(k>1.01){k=1;setzen();return}const i=offen;await original();if(i===offen)zoom(eins(),x,y)}
function auf(i){const v=sichtbar();if(i<0||i>=v.length)return;offen=i;const g=v[i];if($('gross').hidden)rawAn=A()==='raw';$('gross').hidden=false;document.body.style.overflow='hidden';
 rawLauf++;k=1;cx=cy=.5;orig=0;lade=0;$('gtext').textContent='';I.style.visibility='hidden';I.onload=()=>{I.style.visibility='';setzen()};I.src=url('gross',g);
 $('gname').textContent=g.s.split('/').pop()+(g.sterne?' '+'★'.repeat(g.sterne):'')+' · '+g.zeit.slice(0,5)+' · '+(i+1)+' von '+v.length;
 $('gv').disabled=i===0;$('gn').disabled=i===v.length-1;zeigen();artKnoepfe(g);if(alsRaw(g))rawZeigen(g,true);else if(v[i+1])new Image().src=url('gross',v[i+1]);exif()}
let exifAn=false;const exifDaten=new Map();try{exifAn=localStorage.getItem('kb-exif')==='1'}catch(e){}
async function exif(){const g=sichtbar()[offen],K=$('gexif');$('gx').setAttribute('aria-pressed',exifAn);K.hidden=!exifAn;if(!g||!exifAn)return;
 const b=bildvon(g),arten=g.d.map(x=>x.art);let r=exifDaten.get(b.path);
 if(!r&&b.art!=='film'){K.textContent='Wird gelesen …';try{const a=await fetch('/kopf?p='+encodeURIComponent(b.path));if(!a.ok)throw 0;r=exifLesen(await a.arrayBuffer());exifDaten.set(b.path,r)}
  catch(e){if(sichtbar()[offen]===g)K.textContent='Aufnahmedaten nicht lesbar.';return}}
 if(sichtbar()[offen]===g&&exifAn)exifZeigen(K,EXIF_FELDER,r||{},arten)}
$('gx').onclick=()=>{exifAn=!exifAn;try{localStorage.setItem('kb-exif',exifAn?'1':'0')}catch(e){}exif()};
function zu(){rawLauf++;$('gross').hidden=true;$('gross').classList.remove('pur');I.onload=null;I.removeAttribute('src');document.body.style.overflow='';offen=-1;lade=0;finger.clear();if(sicht==='stern')malen()}
$('gzu').onclick=zu;$('gv').onclick=()=>auf(offen-1);$('gn').onclick=()=>auf(offen+1);$('gw').onclick=()=>um(sichtbar()[offen]);
$('g1').onclick=()=>einszu(G.clientWidth/2,G.offsetTop+G.clientHeight/2);
const merk=()=>{const p=[...finger.values()];start={p,k,cx,cy,x:p.reduce((a,b)=>a+b.x,0)/p.length,y:p.reduce((a,b)=>a+b.y,0)/p.length,d:p.length>1?Math.hypot(p[0].x-p[1].x,p[0].y-p[1].y):0,weit:start&&start.weit}};
G.onpointerdown=e=>{try{G.setPointerCapture(e.pointerId)}catch(x){}if(!finger.size)start=null;finger.set(e.pointerId,{x:e.clientX,y:e.clientY});if(finger.size<3){merk();if(finger.size>1)start.weit=true}};
G.onpointermove=e=>{if(!finger.has(e.pointerId)||!start)return;finger.set(e.pointerId,{x:e.clientX,y:e.clientY});const p=[...finger.values()];
 const x=p.reduce((a,b)=>a+b.x,0)/p.length,y=p.reduce((a,b)=>a+b.y,0)/p.length;if(Math.hypot(x-start.x,y-start.y)>10)start.weit=true;
 if(p.length===2&&start.d){k=start.k;cx=start.cx;cy=start.cy;zoom(start.k*Math.hypot(p[0].x-p[1].x,p[0].y-p[1].y)/start.d,start.x,start.y);
  const[fw,fh]=pass();cx-=(x-start.x)/(fw*k);cy-=(y-start.y)/(fh*k);setzen();if(k>1.3)original()}
 else if(p.length===1&&start.k>1.01){const[fw,fh]=pass();cx=start.cx-(x-start.x)/(fw*k);cy=start.cy-(y-start.y)/(fh*k);setzen()}};
const hoch=e=>{if(!finger.has(e.pointerId))return;finger.delete(e.pointerId);if(finger.size){merk();return}
 const s=start;start=null;if(!s||e.type==='pointercancel')return;const dx=e.clientX-s.x,dy=e.clientY-s.y;
 if(s.weit){if(s.p.length===1&&s.k<=1.01&&k<=1.01&&Math.abs(dx)>60&&Math.abs(dx)>Math.abs(dy))auf(offen+(dx<0?1:-1));return}
 const j=Date.now();if(j-tippzeit<320){clearTimeout(tipp);tippzeit=0;einszu(e.clientX,e.clientY)}else{tippzeit=j;tipp=setTimeout(()=>{$('gross').classList.toggle('pur');setzen()},330)}};
G.onpointerup=hoch;G.onpointercancel=hoch;
addEventListener('resize',()=>{if(offen>=0)setzen()});
addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('dlg').hidden){$('dnein').click();return}if(offen<0)return;if(e.key==='Escape')zu();if(e.key==='ArrowLeft')auf(offen-1);if(e.key==='ArrowRight')auf(offen+1)});
setInterval(()=>{if(!verbunden&&!liest&&!(job&&job.laeuft))einlesen()},3000);
malen();einlesen();status();
</script></body></html>"""


# ---------- Verzeichnis ansehen (ohne Kamera) ----------
GALERIE = r"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>omdphoto</title>
<style>:root{--bg:#14161a;--fl:#20242b;--li:#343a44;--tx:#f1f3f6;--ls:#a4adba;--ak:#ff9f2e}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:17px/1.45 -apple-system,system-ui,sans-serif}</style></head><body>
<script>__EXIFJS__</script>
<script>
window.OMD_LOKAL=true;Object.assign(window,__DATEN__);
const exifFelder=()=>OMD_FELDER.split(',').filter(f=>EXIF_NAMEN[f]),sterneAn=()=>OMD_STERNE_AN,einstellungen=()=>{};
</script>
<script>
/*GALERIE-ANFANG*/
'use strict';
// Galerie: geladene Bilder aus der Dateien-App ansehen, auswählen und teilen.
// Die Bilder bleiben auf dem Gerät; der Browser gibt der Seite nur die gewählten Dateien.
(() => {
// LOKAL: laeuft in a-Shell, die Dateien kommen vom Python-Programm statt aus der Dateien-Auswahl des Browsers.
const LOKAL = !!window.OMD_LOKAL;
class NetzDatei {
  constructor(pfad, size, ms) { this.webkitRelativePath = pfad; this.name = pfad.split('/').pop(); this.size = size; this.lastModified = ms; this.type = /\.jpe?g$/i.test(pfad) ? 'image/jpeg' : '';
    this.url = '/datei?p=' + encodeURIComponent(pfad) + '&v=' + size + '-' + ms; }
  slice(a, b = this.size) { return {arrayBuffer: async () => { b = Math.min(b, this.size); if (a >= b) return new ArrayBuffer(0);
    const q = await fetch(this.url, {headers: {Range: 'bytes=' + a + '-' + (b - 1)}}); if (!q.ok) throw new Error('nicht lesbar'); return q.arrayBuffer(); }}; }
  async holen() { const q = await fetch(this.url); if (!q.ok) throw new Error('nicht lesbar'); return new File([await q.blob()], this.name, {type: this.type, lastModified: this.lastModified}); }
}
const adr = b => b.url || URL.createObjectURL(b);
const h = document.createElement('div');
h.id = 'gal'; h.hidden = true;
h.innerHTML = `<style>
#gal{position:fixed;inset:0;z-index:30;background:var(--bg);overflow:auto;font-size:16px;-webkit-overflow-scrolling:touch}
#gal button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;-webkit-tap-highlight-color:transparent}
#gal .kn{min-height:44px;padding:0 14px;border-radius:10px;background:var(--fl)}
#gal .kopf{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--li);display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:calc(10px + env(safe-area-inset-top)) 14px 10px}
#gal h1{font-size:18px;margin:0;flex:1 1 0;min-width:70px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#gal [hidden]{display:none!important}#gal label.kn{display:flex;align-items:center;cursor:pointer}#gal .kopf{isolation:isolate}#gbar.offen b{width:30%!important;animation:lauf 1.5s linear infinite;transition:none}
#gal .seg{display:flex;background:var(--fl);border-radius:10px;padding:3px}
#gal .seg button{min-height:38px;padding:0 13px;border-radius:8px;color:var(--ls)}
#gal .seg button[aria-pressed=true]{background:var(--li);color:var(--tx);font-weight:600}
#gal .in{padding:0 14px calc(100px + env(safe-area-inset-bottom))}
#gal .tag{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:16px 0 8px}
#gal h2{font-size:16px;margin:0}#gal .tag button{min-height:40px;color:var(--ak);white-space:nowrap}
#gal .gr{display:grid;grid-template-columns:repeat(auto-fill,minmax(155px,1fr));gap:8px}
#gal .b{position:relative;background:var(--fl);border-radius:10px;overflow:hidden;border:2px solid transparent}
#gal .b.an{border-color:var(--ak)}
#gal .b>.o{position:relative;overflow:hidden;display:grid;place-items:center;width:100%;aspect-ratio:4/3;color:var(--ls);font-size:14px}
#gal .b img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}
#gal .w{position:absolute;top:0;right:0;width:48px;height:48px;display:grid;place-items:center}
#gal .w i{width:26px;height:26px;border-radius:50%;border:2px solid #fff;background:#0007;font:700 15px/22px system-ui;text-align:center;color:transparent}
#gal .an .w i{background:var(--ak);border-color:var(--ak);color:#14161a}
#gal select{font:inherit;font-size:15px;color:var(--tx);background:var(--fl);border:0;border-radius:10px;min-height:44px;padding:0 10px;max-width:100%}
#gal .st{position:absolute;bottom:36px;left:8px;background:#000b;color:#ffd34d;font-size:13px;border-radius:6px;padding:1px 7px;pointer-events:none}#gal .st:empty{display:none}
#gal .zeile{display:flex;justify-content:center;gap:2px}#gal .zeile button{width:46px;height:46px;font-size:27px;line-height:46px;color:#8b94a3}#gal .zeile button.an{color:#ffd34d}
#gal #vsterne{position:absolute;right:calc(10px + env(safe-area-inset-right));bottom:calc(62px + env(safe-area-inset-bottom));z-index:2;gap:0;transition:opacity .15s;filter:drop-shadow(0 0 2px #000)}#gal #vsterne button{width:30px;height:40px;font-size:17px;line-height:40px;color:#ffffff80}#gal #vsterne button.an{color:#ffd34d}#voll.pur #vsterne{opacity:0;pointer-events:none}
#gal #vart{position:absolute;left:calc(14px + env(safe-area-inset-left));bottom:calc(66px + env(safe-area-inset-bottom));z-index:2;padding:2px;background:#0009;transition:opacity .15s}#gal #vart button{min-height:34px;padding:0 11px;font-size:14px}#voll.pur #vart{opacity:0;pointer-events:none}
#gal.ohne #vsterne,#gal.ohne .st,#gal.ohne #gstern,#gal.ohne #gsterne,#gal.ohne #gfilter{display:none}
#gsterne{position:fixed;right:14px;bottom:calc(82px + env(safe-area-inset-bottom));z-index:4;background:var(--li);border-radius:14px;padding:8px 12px;text-align:center;font-size:14px;box-shadow:0 6px 24px #0008}
#gbar{padding:8px 14px;font-size:14px;color:var(--ls);background:var(--bg);width:calc(100% + 28px);margin:0 -14px -10px}#gbar i,#warte i{display:block;height:6px;border-radius:3px;background:var(--li);margin-top:6px;overflow:hidden}#gbar b,#warte b{display:block;height:100%;width:0;background:var(--ak);border-radius:3px;transition:width .2s}
@keyframes puls{50%{opacity:.45}}#gal .o:not(:has(img)){animation:puls 1.4s infinite}#gal .o.leer{animation:none}
#gal .u{display:flex;justify-content:space-between;gap:6px;padding:6px 8px;font-size:13px;color:var(--ls)}
#gal .fuss{position:fixed;inset:auto 0 0;z-index:3;background:var(--fl);border-top:1px solid var(--li);display:flex;align-items:center;gap:12px;padding:12px 14px calc(12px + env(safe-area-inset-bottom))}
#gal .fuss span{flex:1;font-size:14px;color:var(--ls)}
#gal .haupt{min-height:48px;padding:0 20px;border-radius:12px;background:var(--ak);color:#14161a;font-weight:700}
#gal .haupt:disabled{background:var(--li);color:var(--ls)}
#voll{position:fixed;inset:0;z-index:5;background:#000}
#voll .l{position:absolute;left:0;right:0;z-index:2;display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 14px;transition:opacity .15s;color:var(--tx)}
#voll .oben{top:0;padding-top:calc(10px + env(safe-area-inset-top));background:#000}
#voll .unten{bottom:0;padding-bottom:calc(10px + env(safe-area-inset-bottom));background:#000}
#voll.pur .l{opacity:0;pointer-events:none}
#vf{position:absolute;inset:0;overflow:hidden;touch-action:none}
#vf img{position:absolute;left:0;top:0;max-width:none;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;pointer-events:none}
#voll video{position:absolute;inset:80px 0;width:100%;height:calc(100% - 160px);z-index:1}
#vn{font-size:14px;color:#d5dae2;text-align:center}
#vt{position:absolute;z-index:3;left:50%;bottom:calc(120px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#000b;border-radius:10px;padding:8px 14px;font-size:14px;max-width:90%}
#vt:empty{display:none}
#vx{position:absolute;z-index:3;top:calc(68px + env(safe-area-inset-top));left:14px;background:#000b;border-radius:12px;padding:10px 14px;font-size:14px;max-width:calc(100% - 28px);pointer-events:none;color:#fff}#vx div{display:flex;justify-content:space-between;gap:18px}#vx span{color:#b9c1cd}#vx b{font-weight:600;text-align:right}
#ve[aria-pressed=true]{background:var(--ak)!important;color:#14161a!important;font-weight:700}
.nk{display:none}#vgross svg,#vaus svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;display:block}
#voll .nur{display:none}#voll.ganz .oben,#voll.ganz #vz,#voll.ganz #vm,#voll.ganz #vs,#voll.ganz #vgross,#voll.ganz #vart{display:none}
#voll.ganz .unten{justify-content:flex-start;gap:6px;padding:2px calc(10px + env(safe-area-inset-left)) calc(2px + env(safe-area-inset-bottom));background:#000}#voll.ganz .unten .kn{min-height:40px;background:none;font-size:15px}
#voll.ganz .nur{display:flex;align-items:center;gap:7px}#gal #voll.ganz #vsterne{bottom:calc(2px + env(safe-area-inset-bottom));z-index:3}#gal #voll.ganz.pur #vsterne{opacity:1;pointer-events:auto}
#voll.ganz #vx{left:auto;right:calc(12px + env(safe-area-inset-right));top:calc(12px + env(safe-area-inset-top));background:#0008}#voll.ganz #vt{bottom:calc(56px + env(safe-area-inset-bottom))}#voll.ganz video{inset:0;height:calc(100% - 44px)}
#vw.an{background:var(--ak)!important;color:#14161a!important;font-weight:700}
@media(max-width:480px){.nb2{display:none}.nk{display:inline}#gal .kopf.lokal h1{order:-1;flex:1 0 100%}#voll.ganz #ve{display:none}#gal .kn,#gal .seg button{padding:0 9px;font-size:15px}#gal h1{font-size:16px}#gal .fuss{flex-wrap:wrap;gap:8px}#gal .fuss span{flex:1 0 100%}#gal .fuss button{flex:1 1 auto;white-space:nowrap;padding:0 10px}#gal .in{padding-bottom:calc(140px + env(safe-area-inset-bottom))}#gsterne{bottom:calc(112px + env(safe-area-inset-bottom))}#gal h2{font-size:15px}#gart{order:1}#galle{order:2}#gsort{order:3}#gfilter{order:4}#gal select{flex:1 1 45%;width:45%;min-width:0;padding:0 8px;font-size:14px}#voll .nb{display:none}#voll .unten .kn{min-width:44px}}
</style>
<div class="kopf"><button class="kn" id="gheim" hidden>‹ Übersicht</button><h1>Bilder</h1><button class="kn" id="gwechsel" aria-label="Verzeichnis wechseln" hidden><span class="nb2">Verzeichnis wechseln</span><span class="nk">Wechseln</span></button><input type="file" id="mehr" webkitdirectory multiple><label class="kn" for="mehr" id="mehrl">＋ Ordner</label><button class="kn" id="geinst" aria-label="Einstellungen">⚙︎</button><button class="kn" id="gzurueck">Schließen</button>
<div class="seg" id="gart"><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button><button data-v="alles">Alles</button></div>
<select id="gsort" aria-label="Sortierung"><option value="datum-ab">Aufnahme: neueste zuerst</option><option value="datum-auf">Aufnahme: älteste zuerst</option><option value="name-auf">Name: aufsteigend</option><option value="name-ab">Name: absteigend</option></select>
<select id="gfilter" aria-label="Sterne-Filter"><option value="0">Alle Bilder</option><option value="1">★ und mehr</option><option value="2">★★ und mehr</option><option value="3">★★★ und mehr</option><option value="4">★★★★ und mehr</option><option value="5">★★★★★</option></select>
<button class="kn" id="galle">Alle auswählen</button><div id="gbar" role="status" style="order:9" hidden><span></span><i><b></b></i></div></div>
<div class="in" id="gin"></div>
<div class="fuss"><span id="ginfo" role="status"></span><button class="kn" id="gstern" style="background:var(--li);min-height:48px">★ Sterne</button><button class="kn" id="gfoto" style="background:var(--li);min-height:48px" hidden>Fotos-App</button><button class="kn" id="gfdl" style="background:var(--li);min-height:48px" hidden>Mit FotoDownload laden</button><button class="haupt" id="gteil">Teilen …</button></div>
<div id="gsterne" hidden>Sterne für die Auswahl<div class="zeile"></div><button class="kn" id="gkeine">Sterne entfernen</button></div>
<div id="voll" hidden><div id="vf"><img id="vi" alt=""></div><video id="vv" controls playsinline hidden></video><div id="vt" role="status"></div><div id="vx" hidden></div><div id="vsterne" class="zeile"></div><div id="vart" class="seg" hidden><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button></div>
<div class="l oben"><button class="kn" id="vzu">Schließen</button><div id="vn"></div><button class="kn" id="vw">Auswählen</button></div>
<div class="l unten"><button class="kn" id="vz" aria-label="Zurück">‹<span class="nb"> Zurück</span></button><button class="kn nur" id="vaus" aria-label="Vollbild beenden"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>Vollbild</button><button class="kn" id="v1">1:1</button><button class="kn" id="ve" aria-pressed="false">EXIF</button><button class="kn" id="vgross" aria-label="Vollbild"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button><button class="kn" id="vs">Teilen</button><button class="kn" id="vm" aria-label="Weiter"><span class="nb">Weiter </span>›</button></div></div>`;
document.body.append(h);
const $ = i => document.getElementById(i);
const ARTEN = {JPG: 'jpg', JPEG: 'jpg', ORF: 'raw', ORI: 'raw', MOV: 'film', MP4: 'film'};
let gruppen = [], art = 'jpg', wahl = new Set(), offen = -1, meldung = '';
const mb = b => (b / 1e6).toLocaleString('de-DE', {maximumFractionDigits: b < 1e7 ? 1 : 0}) + ' MB';
const dateien = g => g.d.filter(x => art === 'alles' || x.art === art);
let foto = '', liste = [], sort = 'datum-ab', ab = 0, lauf = 0, stand = '', veraltet = false;
try { const w = localStorage.getItem('omdphoto-sort'); if (/^(datum|name)-(auf|ab)$/.test(w)) sort = w; } catch (e) {}
const sichtbar = () => liste;   // Reihenfolge bleibt stehen, bis neu gemalt wird
const nachName = (a, b) => a.name.localeCompare(b.name, 'de', {numeric: true}) || a.s.localeCompare(b.s);
function ordnen() {
  const [was, wie] = sort.split('-'), v = wie === 'ab' ? -1 : 1;
  liste = gruppen.filter(g => dateien(g).length && (!ab || (g.sterne || 0) >= ab));
  liste.sort((a, b) => v * (was === 'name' ? nachName(a, b) : (a.tag < b.tag ? -1 : a.tag > b.tag ? 1 : a.zeit && b.zeit && a.zeit !== b.zeit ? (a.zeit < b.zeit ? -1 : 1) : nachName(a, b))));
}

// ---- Sterne ----
// Safari darf Originale nicht aendern. Darum merkt sich die App die Sterne und schreibt sie in die geteilte Kopie.
let merkliste = {};
try { merkliste = window.OMD_STERNE || JSON.parse(localStorage.getItem('omdphoto-sterne')) || {}; } catch (e) {}
const schluessel = x => x.f.name + '|' + x.f.size;
const gemerkt = g => { for (const x of g.d) if (schluessel(x) in merkliste) return merkliste[schluessel(x)]; return null; };
const latein = b => { let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode.apply(null, b.subarray(i, i + 8192)); return s; };
const bytes = s => Uint8Array.from(s, c => c.charCodeAt(0));
const XMP = 'http://ns.adobe.com/xap/1.0/\0', RATING = /(xmp:Rating\s*(?:=\s*["']|>)\s*)(-?\d)/;
function teileVon(b) {   // JPEG-Abschnitte bis zum Bild: [Kennung, Anfang, Ende]
  const l = []; let p = 2;
  while (p + 4 < b.length && b[p] === 0xFF && b[p + 1] !== 0xDA) { const n = p + 2 + b[p + 2] * 256 + b[p + 3]; if (n > b.length) break; l.push([b[p + 1], p, n]); p = n; }
  return l;
}
function sterneAus(b, r) { const m = latein(b).match(RATING); return Math.min(5, Math.max(0, r.sterne || 0, m ? +m[2] : 0)); }
// Kopf mit neuer Bewertung; null = in dieser Datei ist kein Platz dafuer (manche ORF)
function kopfMit(b, r, n) {
  b = b.slice(); let ok = false;
  if (r.sterneOrt !== undefined) { new DataView(b.buffer).setUint16(r.sterneOrt, n, r.le); ok = true; }
  if (b[0] !== 0xFF || b[1] !== 0xD8) return ok ? b : null;
  const teile = teileVon(b), x = teile.find(t => t[0] === 0xE1 && latein(b.subarray(t[1] + 4, t[1] + 4 + XMP.length)) === XMP);
  let von, nach, t;
  if (x) {
    t = latein(b.subarray(x[1] + 4, x[2])); [, von, nach] = x;
    if (RATING.test(t)) t = t.replace(RATING, '$1' + n);
    else {
      const d = t.match(/<rdf:Description[^>]*?(?=\/?>)/); if (!d) return ok ? b : null;
      t = t.replace(d[0], () => d[0] + (/xmlns:xmp=/.test(d[0]) ? '' : ' xmlns:xmp="http://ns.adobe.com/xap/1.0/"') + ' xmp:Rating="' + n + '"');
    }
  } else {
    const exif = teile.find(q => q[0] === 0xE1), jfif = teile.find(q => q[0] === 0xE0); von = nach = exif ? exif[2] : jfif ? jfif[2] : 2;
    t = XMP + '<?xpacket begin="\xEF\xBB\xBF" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="' + n + '"/></rdf:RDF></x:xmpmeta><?xpacket end="w"?>';
  }
  if (t.length > 65500) return ok ? b : null;
  const neu = bytes('\xFF\xE1' + String.fromCharCode((t.length + 2) >> 8, (t.length + 2) & 255) + t), aus = new Uint8Array(b.length - (nach - von) + neu.length);
  aus.set(b.subarray(0, von)); aus.set(neu, von); aus.set(b.subarray(nach), von + neu.length);
  return aus;
}
const lesen = async f => new Uint8Array(await f.slice(0, 262144).arrayBuffer());
const haupt = g => g.d.find(q => q.art === 'jpg') || g.d.find(q => q.art === 'raw');
// Kopf lesen: Aufnahmezeit und Sterne. Ergebnis bleibt an der Gruppe.
const kopf = g => g.gelesen || (g.gelesen = (async () => {
  const x = haupt(g); if (!x) { g.sterne = gemerkt(g) || 0; return {}; }
  const b = await lesen(x.f), r = exifLesen(b.buffer), w = (r.wann || '').match(/^(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d)/);
  if (w && +w[1]) { g.zeit = w[1] + '-' + w[2] + '-' + w[3] + ' ' + w[4]; g.tag = g.zeit.slice(0, 10); }
  g.eigen = sterneAus(b, r); const m = gemerkt(g); if (g.sterne === undefined) g.sterne = m === null ? g.eigen : m;
  if (!g.mini) {
    const v = r.mini ? b.slice(r.mini[0], r.mini[0] + r.mini[1]) : x.art === 'raw' ? jpegIn(b) : null;
    if (v) g.mini = URL.createObjectURL(new Blob(mitDrehung(v, r.dreh), {type: 'image/jpeg'}));
  }
  return r;
})().catch(e => { g.gelesen = null; throw e; }));
// Kopien mit den vergebenen Sternen vorbereiten, damit Teilen sofort aus dem Tipp heraus geht
async function vorbereiten(g) {
  const n = g.sterne || 0; if (g.kopieFuer === n) return;
  for (const x of g.d) {
    if (x.art === 'film') continue;
    const b = await lesen(x.f), r = exifLesen(b.buffer);
    x.neu = null; x.ohne = false; if (sterneAus(b, r) === n) continue;
    const k = kopfMit(b, r, n); if (!k) x.ohne = true;
    else { const mach = rest => new File([k, rest], x.f.name, {type: x.f.type, lastModified: x.f.lastModified}), ab = b.length; x.neu = LOKAL ? {holen: async () => mach(await x.f.slice(ab).arrayBuffer())} : mach(x.f.slice(ab)); }
  }
  if ((g.sterne || 0) === n) g.kopieFuer = n; else return vorbereiten(g);
}
const bereit = g => !sterneAn() || gemerkt(g) === null || g.kopieFuer === (g.sterne || 0) || g.kaputt;
function vorsorgen(l) { l.filter(g => !bereit(g)).reduce((p, g) => p.then(() => kopf(g)).then(() => vorbereiten(g)).catch(() => { g.kaputt = true; }), Promise.resolve()).then(zeigen); }
async function bewerten(l, n) {
  for (const g of l) { g.sterne = n; g.kopieFuer = undefined; g.kaputt = false; for (const x of g.d) merkliste[schluessel(x)] = n; }
  if (LOKAL) ruf('/api/merken', merkliste).catch(() => { meldung = 'Sterne konnten nicht gespeichert werden.'; zeigen(); });
  else try { localStorage.setItem('omdphoto-sterne', JSON.stringify(merkliste)); } catch (e) { meldung = 'Sterne konnten nicht gespeichert werden.'; }
  if (ab) veraltet = true;
  zeigen(); if (window.OMD_SCHREIBEN) schreiben(l, n); else vorsorgen(l);
}
// Nur in a-Shell und nur, wenn eingeschaltet: Sterne in die Originale schreiben, ein Bild nach dem anderen
let schreibt = Promise.resolve(), offenGesamt = 0, offenFertig = 0;
function schreiben(l, n) {
  offenGesamt += l.length;
  schreibt = schreibt.then(async () => {
    let gut = 0; const probleme = [];
    for (const g of l) {
      offenFertig++; if (g.sterne !== n) continue;   // inzwischen neu bewertet
      if (l.length > 3) { meldung = 'Sterne werden gespeichert: ' + offenFertig + ' von ' + offenGesamt; zeigen(); }
      try {
        const x = g.d.filter(q => q.art !== 'film'), a = await ruf('/api/sterne-schreiben', {n, pfade: x.map(q => q.f.webkitRelativePath)}); if (!a.fertig) throw 0;
        for (const e of a.fertig) { const q = x.find(z => z.f.webkitRelativePath === e[0]); delete merkliste[schluessel(q)]; q.f = new NetzDatei(...e); q.neu = null; gut++; }
        const jpg = a.fertig.some(e => /\.jpe?g$/i.test(e[0]));
        if (jpg) for (const q of x) delete merkliste[schluessel(q)];   // das JPEG traegt die Sterne, mehr muss die App nicht merken
        g.eigen = n; g.kopieFuer = undefined; for (const e of a.fehler) if (!jpg || !/ohne Feld/.test(e[1])) probleme.push(e[0].split('/').pop() + ': ' + e[1]);
      } catch (e) { probleme.push(g.name + ': keine Antwort'); }
    }
    ruf('/api/merken', merkliste).catch(() => {});
    if (offenFertig >= offenGesamt) offenGesamt = offenFertig = 0;
    meldung = probleme.length ? 'Nicht im Original gespeichert, nur in der App: ' + probleme.slice(0, 3).join(' · ') + (probleme.length > 3 ? ' und ' + (probleme.length - 3) + ' weitere' : '') : gut ? 'Sterne in ' + gut + (gut === 1 ? ' Datei' : ' Dateien') + ' gespeichert.' : '';
    if (offen >= 0 && probleme.length) $('vt').textContent = meldung;
    zeigen(); vorsorgen(l);
  });
}
function sternzeile(z, tun) { for (let i = 1; i <= 5; i++) { const b = document.createElement('button'); b.textContent = '★'; b.setAttribute('aria-label', i + (i === 1 ? ' Stern' : ' Sterne')); b.onclick = () => tun(i); z.append(b); } }
// Fuer Sortierung nach Aufnahme und fuer den Sterne-Filter alle Koepfe lesen (3 gleichzeitig)
async function alleLesen() {
  const n = ++lauf, l = [...new Set([...liste, ...gruppen])].filter(g => !g.fertig); let i = 0, da = 0; if (!l.length) return;
  const t0 = Date.now(), arbeit = async () => { while (i < l.length && n === lauf && !h.hidden) { const g = l[i++]; try { await kopf(g); } catch (e) {} g.fertig = true; da++;
    const s = (Date.now() - t0) / 1000, rest = s / da * (l.length - da); stand = [da, l.length, s > 3 && rest > 5 ? ', noch etwa ' + (rest > 90 ? Math.round(rest / 60) + ' Minuten' : Math.ceil(rest / 5) * 5 + ' Sekunden') : '']; balken(); } };
  stand = [0, l.length, '']; balken(); await Promise.all([arbeit(), arbeit(), arbeit(), arbeit()]);
  if (n !== lauf || h.hidden) return; stand = ''; balken();
  if (offen >= 0) veraltet = true; else if (sort.startsWith('datum') || ab) neuOrdnen();
}
// Fortschritt: erst Aufnahmedaten aller Bilder, sonst die sichtbaren Vorschaubilder
let balkenBild = 0, kommt = false, nummer = 0;
function balken() {
  if (balkenBild) return;
  balkenBild = requestAnimationFrame(() => {
    balkenBild = 0; const k = $('gbar'), alle = [...blickfeld], da = alle.filter(g => g.o && g.o.fertig).length; let text = '', teil = 0;
    const wert = n => n.toLocaleString('de-DE');
    if (LOKAL && (stand || kommt) && gruppen.length) { const n = gruppen.filter(g => g.fertig).length; text = kommt ? 'Verzeichnis wird durchsucht: ' + wert(gruppen.length) + ' Bilder gefunden' + (stand ? ', ' + wert(n) + ' geladen' : '') : wert(n) + ' von ' + wert(gruppen.length) + ' Bildern geladen' + stand[2]; teil = stand ? n / gruppen.length : 0; }
    else if (stand) { text = 'Aufnahmedaten werden gelesen: ' + wert(stand[0]) + ' von ' + wert(stand[1]) + stand[2]; teil = stand[0] / stand[1]; }
    else if (kommt) text = LOKAL ? 'Verzeichnis wird geöffnet …' : 'Weiterer Ordner wird geöffnet. Du kannst inzwischen weiter ansehen.';
    else if (da < alle.length) { text = 'Vorschaubilder werden geladen: ' + da + ' von ' + alle.length; teil = da / alle.length; }
    k.hidden = !text; k.classList.toggle('offen', kommt && (LOKAL || !stand)); k.firstChild.textContent = text; k.querySelector('b').style.width = 100 * teil + '%';
  });
}
function neuOrdnen() { veraltet = false; const y = h.scrollTop; malen(gezeichnet); h.scrollTop = y; }
const datum = t => { const m = t.match(/^(\d{4})-(\d\d)-(\d\d)$/); return m ? new Date(m[1], m[2] - 1, m[3]).toLocaleDateString('de-DE', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'}) : t; };

// dazu = weiterer Ordner: vorhandene Bilder, Auswahl und Ansicht bleiben stehen
function einlesen(neue, dazu, still) {
  const kennung = x => x.name + '|' + x.size + '|' + x.lastModified, schon = new Set(dazu ? gruppen.flatMap(g => g.d.map(x => kennung(x.f))) : []);
  const nr = ++nummer, m = new Map(), z = n => String(n).padStart(2, '0');
  for (const f of neue) {
    const p = f.name.match(/^([^.].*)\.([^.]+)$/), a = p && ARTEN[p[2].toUpperCase()];
    if (!a || schon.has(kennung(f))) continue;
    const teile = (f.webkitRelativePath || '').split('/'), ordner = (teile.length > 1 ? teile[teile.length - 2] : '').replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3');
    if (teile.some(q => q === '@eaDir' || q === '#recycle')) continue;   // Hilfsordner von Synology
    const t = new Date(f.lastModified), tag = /^(19|20)\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(ordner) ? ordner : t.getFullYear() + '-' + z(t.getMonth() + 1) + '-' + z(t.getDate());
    const s = nr + ':' + teile.slice(0, -1).join('/') + '/' + p[1];
    if (!m.has(s)) m.set(s, {s, name: p[1], tag, d: []});
    m.get(s).d.push({f, art: a, ext: p[2].toUpperCase()});
  }
  const vorher = gruppen.length;
  if (dazu) { gruppen.push(...m.values()); if (!still) meldung = m.size ? m.size.toLocaleString('de-DE') + (m.size === 1 ? ' Bild' : ' Bilder') + ' dazugekommen.' : 'In diesem Ordner sind keine weiteren Bilder.'; }
  else {
    for (const g of gruppen) { if (g.klein) URL.revokeObjectURL(g.klein); if (g.mini) URL.revokeObjectURL(g.mini); }
    blickfeld.clear(); zeiten = []; gruppen = [...m.values()]; wahl.clear(); meldung = ''; ab = 0; $('gfilter').value = '0'; $('gsort').value = sort;
  }
  stand = ''; lauf++;
  for (const g of m.values()) { const n = gemerkt(g); if (n !== null) g.sterne = n; }
  if (!vorher || !dazu) art = gruppen.some(g => g.d.some(x => x.art === 'jpg')) ? 'jpg' : 'alles';
  h.hidden = false; document.body.style.overflow = 'hidden';
  if (offen >= 0) veraltet = true; else if (dazu) neuOrdnen(); else { h.scrollTop = 0; malen(); }
  if (LOKAL || sort.startsWith('datum') || ab) alleLesen(); balken();
}

// Das groesste JPEG im vorderen Teil eines ORF ist die eingebettete Vorschau der Kamera.
function jpegIn(b) {
  const v = new DataView(b.buffer, b.byteOffset, b.length);
  let beste = null;
  for (let i = 0; i < b.length - 4; i++) {
    if (b[i] !== 0xFF || b[i + 1] !== 0xD8 || b[i + 2] !== 0xFF) continue;
    let p = i + 2, ok = false;
    while (p + 4 < b.length && b[p] === 0xFF) {
      const t = b[p + 1];
      if (t === 0xDA) { ok = true; break; }
      if (t < 0xC0 || t === 0xFF) break;
      p += 2 + v.getUint16(p + 2);
    }
    if (!ok) continue;
    let e = p;
    while (e < b.length - 1 && !(b[e] === 0xFF && b[e + 1] === 0xD9)) e++;
    if (e >= b.length - 1) break;
    if (!beste || e - i > beste[1] - beste[0]) beste = [i, e + 2];
    i = e + 1;
  }
  return beste && b.slice(beste[0], beste[1]);
}
async function rawVorschau(f) { const v = jpegIn(new Uint8Array(await f.slice(0, 6e6).arrayBuffer())); return v && new Blob([v], {type: 'image/jpeg'}); }
// JPEG-Daten mit eingesetzter Drehung (fuer Vorschauen ohne eigene Angabe)
const drehKopf = d => new Uint8Array([0xFF, 0xD8, 0xFF, 0xE1, 0, 34, 69, 120, 105, 102, 0, 0, 73, 73, 42, 0, 8, 0, 0, 0, 1, 0, 0x12, 1, 3, 0, 1, 0, 0, 0, d, 0, 0, 0, 0, 0, 0, 0]);
function mitDrehung(v, d) {
  if (!(d > 1 && d < 9) || exifLesen(v.slice(0, 70000).buffer).dreh) return [v];
  const s = teileVon(v).length ? (() => { let p = 2; while (p + 9 < v.length && v[p] === 0xFF) { if (v[p + 1] >= 0xC0 && v[p + 1] <= 0xC3) return [v[p + 7] * 256 + v[p + 8], v[p + 5] * 256 + v[p + 6]]; p += 2 + v[p + 2] * 256 + v[p + 3]; } return [1, 0]; })() : [1, 0];
  return s[1] > s[0] ? [v] : [drehKopf(d), v.subarray(2)];
}
// Die eingebettete Vorschau kennt die Drehung nicht: aus dem Kopf des ORF uebernehmen
async function drehen(vorschau, f) {
  if (!vorschau) return vorschau;
  const d = exifLesen(await f.slice(0, 262144).arrayBuffer()).dreh;
  if (!(d > 1 && d < 9)) return vorschau;
  if (exifLesen(await vorschau.slice(0, 70000).arrayBuffer()).dreh) return vorschau;
  const i = new Image(), u = URL.createObjectURL(vorschau); i.src = u;
  try { await i.decode(); if (i.naturalHeight > i.naturalWidth) return vorschau; } finally { URL.revokeObjectURL(u); }
  return new Blob([drehKopf(d), vorschau.slice(2)], {type: 'image/jpeg'});
}
async function bild(g, raw) {
  const j = g.d.find(x => x.art === 'jpg'), r = g.d.find(x => x.art === 'raw');
  if (j && !(raw && r)) return {blob: j.f, voll: true};
  if (r) return {blob: await drehen(await rawVorschau(r.f), r.f), voll: false};
  return {blob: null};
}
// Vorschaubilder: sofort das kleine aus dem Dateikopf, danach fuer sichtbare Bilder scharf aus dem Original.
// Nacheinander, damit der Speicher reicht. Ist das Laufwerk langsam, bleibt es beim kleinen Bild.
const blickfeld = new Set(); let zeiten = [], schaerft = false;
const langsam = () => zeiten.length >= 3 && zeiten.slice(-5).reduce((a, b) => a + b, 0) / Math.min(5, zeiten.length) > 1200;
function setzeBild(g, u) { const o = g.o; if (!o) return; if (u) { const i = document.createElement('img'); i.alt = ''; i.src = u; o.replaceChildren(i); } else { o.classList.add('leer'); o.textContent = g.d.some(x => x.art === 'film') ? '▶ Video' : 'Keine Vorschau'; } o.fertig = true; balken(); }
async function zeigeKlein(g) {
  if (g.klein) return setzeBild(g, g.klein);
  if (!haupt(g)) { g.ohneBild = true; return setzeBild(g, null); }
  try { await kopf(g); marke(g); } catch (e) {}
  if (g.klein || g.mini) setzeBild(g, g.klein || g.mini);
  schaerfen();
}
async function schaerfen() {
  if (schaerft) return; schaerft = true;
  try { for (;;) {
    const g = [...blickfeld].find(q => !q.klein && !q.ohneBild && !(q.mini && langsam())); if (!g || h.hidden || offen >= 0) break;
    const t = Date.now(); let u = null; try { u = await rechneKlein(g); } catch (e) {}
    zeiten.push(Date.now() - t); if (!u) g.ohneBild = true; if (blickfeld.has(g) && (u || !g.mini)) setzeBild(g, u);
  } } finally { schaerft = false; }
}
async function rechneKlein(g) {
  const {blob} = await bild(g); if (!blob) return null;
  const u = adr(blob), i = new Image();
  try {
    i.src = u; await i.decode();
    const c = document.createElement('canvas'), q = Math.min(1, 480 / i.naturalWidth);
    c.width = Math.round(i.naturalWidth * q); c.height = Math.round(i.naturalHeight * q);
    c.getContext('2d').drawImage(i, 0, 0, c.width, c.height);
    const k = await new Promise(f => c.toBlob(f, 'image/jpeg', .82));
    c.width = c.height = 0;
    if (k && gruppen.includes(g)) g.klein = URL.createObjectURL(k);
  } finally { i.src = ''; URL.revokeObjectURL(u); }
  return g.klein;
}

const marke = g => { if (g.stern) g.stern.textContent = '★'.repeat(g.sterne || 0); };
// Grosse Ordner stueckweise zeichnen: weitere Kacheln kommen beim Blaettern dazu
const STUFE = 300; let blick, wache, gezeichnet = 0, weiter = () => {};
function malen(anzahl = 0) {
  ordnen(); const nurName = sort.startsWith('name');
  for (const b of $('gart').children) b.setAttribute('aria-pressed', b.dataset.v === art);
  if (blick) blick.disconnect(); if (wache) wache.disconnect();
  blickfeld.clear(); for (const g of gruppen) g.o = null;
  blick = new IntersectionObserver(es => { for (const e of es) { const g = e.target.g; if (e.isIntersecting) { blickfeld.add(g); if (!e.target.fertig) zeigeKlein(g); else schaerfen(); } else blickfeld.delete(g); } balken(); }, {root: h, rootMargin: '200px'});
  const r = $('gin'), v = sichtbar(); r.replaceChildren();
  if (!v.length) { const p = document.createElement('p'); p.style.marginTop = '20px';
    p.textContent = gruppen.length ? (ab ? (stand ? 'Sterne werden gelesen …' : 'Keine Bilder mit so vielen Sternen.') : 'Keine passenden Bilder. Oben auf „Alles“ umschalten.') : 'In diesem Verzeichnis sind keine passenden Bilder (JPEG, ORF, ORI, MOV, MP4).'; r.append(p); }
  let tag = null, gr; const ende = document.createElement('div'); ende.style.height = '1px'; gezeichnet = 0;
  const kachel = (g, i) => {
    if (nurName) { if (!gr) { gr = document.createElement('div'); gr.className = 'gr'; gr.style.marginTop = '14px'; r.append(gr); } }
    else if (g.tag !== tag) {
      tag = g.tag; const t = tag, k = document.createElement('div'), x = document.createElement('h2'), b = document.createElement('button');
      k.className = 'tag'; x.textContent = datum(t); b.textContent = 'Tag auswählen';
      b.onclick = () => umschalten(sichtbar().filter(q => q.tag === t));
      k.append(x, b); gr = document.createElement('div'); gr.className = 'gr'; r.append(k, gr);
    }
    const e = document.createElement('div'), o = document.createElement('button'), w = document.createElement('button'), u = document.createElement('div');
    e.className = 'b'; e.dataset.s = g.s; o.className = 'o'; o.g = g; g.o = o; o.setAttribute('aria-label', g.name + ' groß ansehen'); o.onclick = () => auf(i);
    w.className = 'w'; w.innerHTML = '<i>✓</i>'; w.setAttribute('aria-label', g.name + ' auswählen'); w.onclick = () => umschalten([g]);
    u.className = 'u'; const n = document.createElement('span'), a = document.createElement('span'); n.textContent = g.name; a.textContent = g.d.map(q => q.ext).sort().join(' '); u.append(n, a);
    g.stern = document.createElement('div'); g.stern.className = 'st'; marke(g);
    e.append(o, w, g.stern, u); gr.append(e); blick.observe(o);
  };
  weiter = bis => { bis = Math.min(v.length, bis); for (; gezeichnet < bis; gezeichnet++) kachel(v[gezeichnet], gezeichnet); if (gezeichnet < v.length) r.append(ende); else ende.remove(); };
  weiter(Math.max(STUFE, anzahl));
  wache = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { weiter(gezeichnet + STUFE); wache.unobserve(ende); if (ende.isConnected) wache.observe(ende); zeigen(); } }, {root: h, rootMargin: '1500px'});
  if (ende.isConnected) wache.observe(ende);
  zeigen();
}
function umschalten(l) { const an = l.every(g => wahl.has(g.s)); l.forEach(g => an ? wahl.delete(g.s) : wahl.add(g.s)); meldung = ''; zeigen(); if (!an) vorsorgen(l); }
const gewaehlt = () => sichtbar().filter(g => wahl.has(g.s));
function zeigen() {
  for (const e of $('gin').querySelectorAll('.b')) { const an = wahl.has(e.dataset.s); e.classList.toggle('an', an); e.querySelector('.w').setAttribute('aria-pressed', an); }
  const v = sichtbar(), w = gewaehlt(), d = w.flatMap(dateien);
  $('galle').textContent = v.length && w.length === v.length ? 'Auswahl aufheben' : 'Alle auswählen'; $('galle').disabled = !v.length;
  const warten = !w.every(bereit); $('gteil').disabled = !d.length || warten; $('gteil').textContent = d.length && warten ? 'Moment …' : 'Teilen …';
  $('gfoto').disabled = !d.length || !!foto; $('gfoto').style.opacity = d.length && !foto ? 1 : .45; if (foto) meldung = foto;
  $('gstern').disabled = !w.length; $('gstern').style.opacity = w.length ? 1 : .45; if (!w.length) $('gsterne').hidden = true;
  const gleich = w.length && w.every(g => (g.sterne || 0) === (w[0].sterne || 0)) ? w[0].sterne || 0 : 0;
  [...$('gsterne').querySelector('.zeile').children].forEach((b, i) => b.classList.toggle('an', i < gleich)); v.forEach(marke);
  $('ginfo').textContent = meldung || (d.length ? w.length + ' von ' + v.length + ' ausgewählt · ' + d.length + (d.length === 1 ? ' Datei, ' : ' Dateien, ') + mb(d.reduce((a, x) => a + x.f.size, 0)) : v.length + (v.length === 1 ? ' Bild' : ' Bilder') + ' · über den Kreis auswählen');
  const g = v[offen]; if (g) { $('vw').classList.toggle('an', wahl.has(g.s)); $('vw').textContent = wahl.has(g.s) ? '✓ Ausgewählt' : 'Auswählen';
    [...$('vsterne').children].forEach((b, i) => { b.classList.toggle('an', i < (g.sterne || 0)); b.setAttribute('aria-pressed', i < (g.sterne || 0)); });
    $('vs').disabled = !bereit(g); $('vs').style.opacity = bereit(g) ? 1 : .45; }
}
// Direkt aus dem Tipp aufrufen: iOS erlaubt den Teilen-Dialog nur als Antwort darauf.
function teilen(d, sagen) {
  if (LOKAL) return teilenLokal(d, sagen);
  const files = d.map(x => sterneAn() && x.neu || x.f), ohne = sterneAn() && d.some(x => x.ohne);
  if (!navigator.share || !navigator.canShare || !navigator.canShare({files})) { sagen('Teilen geht hier nicht. Bitte die Seite in Safari oder über das Symbol auf dem Home-Bildschirm öffnen.'); return; }
  sagen(ohne ? 'Hinweis: Im RAW lassen sich die Sterne nicht speichern, nur im JPEG.' : '');
  navigator.share({files}).catch(e => {
    if (e.name === 'AbortError') return;
    sagen(e.name === 'InvalidStateError' ? 'Der Teilen-Dialog ist noch offen.' : 'Teilen hat nicht geklappt. Bitte weniger Bilder auf einmal versuchen oder den Ordner neu wählen.');
  });
}
// In a-Shell muessen die Dateien erst geholt werden. Dauert das zu lange, braucht iOS einen zweiten Tipp.
const ruf = (p, d) => fetch(p, d ? {method: 'POST', headers: {'X-Kamerabilder': '1'}, body: JSON.stringify(d)} : {cache: 'no-store'}).then(q => q.json());
let paket = null, packt = false;
async function teilenLokal(d, sagen) {
  if (packt) return;
  if (!navigator.share || !navigator.canShare || !navigator.canShare({files: [new File(['x'], 'x.jpg', {type: 'image/jpeg'})]})) { sagen('Der Teilen-Dialog geht hier nicht. Nimm „Fotos-App“ oder öffne den Ordner auf der Startseite im Browser.'); return; }
  const kenn = d.map(x => x.f.url + (sterneAn() && x.neu ? '*' + merkliste[schluessel(x)] : '')).join('|');
  if (!paket || paket.kenn !== kenn) {
    packt = true; paket = null; const files = [];
    try { for (const x of d) { sagen('Wird vorbereitet: ' + (files.length + 1) + ' von ' + d.length); files.push(await (sterneAn() && x.neu || x.f).holen()); } }
    catch (e) { sagen('Eine Datei ließ sich nicht lesen.'); return; } finally { packt = false; }
    paket = {kenn, files};
  }
  try { sagen(''); await navigator.share({files: paket.files}); paket = null; }
  catch (e) { if (e.name === 'AbortError') paket = null; else if (e.name === 'NotAllowedError') sagen('Vorbereitet. Bitte noch einmal auf „Teilen“ tippen.'); else { paket = null; sagen('Teilen hat nicht geklappt. Bitte weniger Bilder auf einmal versuchen.'); } }
}
// Umbenennen und Einsortieren macht FotoDownload (gleiche Adresse, eigener Ordner). Es bekommt die Dateien selbst, ohne Kopie.
if (!LOKAL && 'showDirectoryPicker' in window) {
  $('gfdl').hidden = false;
  $('gfdl').onclick = () => {
    const w = gewaehlt(), d = (w.length ? w : sichtbar()).flatMap(dateien); if (!d.length) return;
    const ort = new URL('../fotodownload/?von=omdphoto', location.href), f = window.open(ort.href, '_blank'); let da = false;
    if (!f) { meldung = 'Der Browser hat das neue Fenster blockiert. Bitte Pop-ups für diese Seite erlauben.'; zeigen(); return; }
    const hoer = e => {
      if (e.source !== f || e.origin !== location.origin || !e.data) return;
      if (e.data.fdl === 'bereit') f.postMessage({fdl: 'bilder', bilder: d.map(x => ({file: x.f, path: (x.f.webkitRelativePath || '').split('/').slice(0, -1).join('/')}))}, location.origin);
      if (e.data.fdl === 'angekommen') { da = true; removeEventListener('message', hoer); meldung = d.length + (d.length === 1 ? ' Datei' : ' Dateien') + ' an FotoDownload übergeben.'; zeigen(); }
    };
    addEventListener('message', hoer);
    setTimeout(() => { if (!da) { removeEventListener('message', hoer); meldung = 'FotoDownload hat die Bilder nicht angenommen. Bitte dort die neue Version laden (grüne Leiste) und noch einmal versuchen.'; zeigen(); } }, 15000);
  };
}
$('gteil').onclick = () => teilen(gewaehlt().flatMap(dateien), t => { meldung = t; zeigen(); });
$('vs').onclick = () => teilen(dateien(sichtbar()[offen]), t => { $('vt').textContent = t; });
$('galle').onclick = () => umschalten(sichtbar());
$('gart').onclick = e => { const v = e.target.dataset.v; if (v) { art = v; meldung = ''; malen(); } };
$('gsort').onchange = e => { sort = e.target.value; try { localStorage.setItem('omdphoto-sort', sort); } catch (x) {} meldung = ''; malen(); h.scrollTop = 0; if (sort.startsWith('datum')) alleLesen(); };
$('gfilter').onchange = e => { ab = +e.target.value; meldung = ''; h.scrollTop = 0; malen(); if (ab) { alleLesen(); malen(); } };
sternzeile($('vsterne'), n => { const g = sichtbar()[offen]; bewerten([g], g.sterne === n ? 0 : n); });
sternzeile($('gsterne').querySelector('.zeile'), n => { bewerten(gewaehlt(), n); $('gsterne').hidden = true; });
$('gkeine').onclick = () => { bewerten(gewaehlt(), 0); $('gsterne').hidden = true; };
$('gstern').onclick = () => { $('gsterne').hidden = !$('gsterne').hidden; };
$('gzurueck').onclick = () => { lauf++; kommt = false; h.hidden = true; document.body.style.overflow = ''; if (blick) blick.disconnect(); };

// ---- Vollbild: k = Vergroesserung (1 = eingepasst), cx/cy = Bildpunkt in der Mitte (0..1) ----
let rawAn = false, k = 1, cx = .5, cy = .5, adresse = '', finger = new Map(), start = null, tipp = 0, tippzeit = 0;
const G = $('vf'), I = $('vi'), V = $('vv');
const pass = () => { const w = I.naturalWidth || 4, y = I.naturalHeight || 3, z = Math.min(G.clientWidth / w, G.clientHeight / y); return [w * z, y * z]; };
const eins = () => Math.max(1.02, (I.naturalWidth || 1) / (devicePixelRatio || 1) / pass()[0]);
const grenze = x => Math.min(Math.max(4, eins() * 3), Math.max(1, x));
// Die Bildflaeche liegt zwischen den Leisten, damit nichts das Bild verdeckt. Antippen blendet sie aus: ganze Flaeche.
function platz() {
  const V0 = $('voll'), H = V0.clientHeight, pur = V0.classList.contains('pur'); let o = 0, u = 0;
  if (!pur) for (const e of [V0.querySelector('.oben'), V0.querySelector('.unten'), ...(H >= 500 && !V0.classList.contains('ganz') ? [$('vart'), $('vsterne')] : [])]) {
    const b = e.getBoundingClientRect(); if (!b.height) continue;
    if (e.classList.contains('oben')) o = b.bottom; else u = Math.max(u, H - b.top + (e.classList.contains('unten') ? 0 : 4));
  }
  G.style.top = o + 'px'; G.style.bottom = u + 'px';
}
function setzen() {
  platz();
  const W = G.clientWidth, H = G.clientHeight, [fw, fh] = pass(); k = grenze(k);
  const w = fw * k, y = fh * k, m = (c, l, L) => l <= L ? .5 : Math.min(1 - L / 2 / l, Math.max(L / 2 / l, c));
  cx = m(cx, w, W); cy = m(cy, y, H);
  I.style.width = w + 'px'; I.style.height = y + 'px'; I.style.transform = 'translate(' + (W / 2 - cx * w) + 'px,' + (H / 2 - cy * y) + 'px)';
  $('v1').textContent = k > 1.01 ? 'Ganzes Bild' : '1:1';
}
function zoom(n, x, y) {   // x, y im Fenster
  y -= G.offsetTop;
  const W = G.clientWidth, H = G.clientHeight, [fw, fh] = pass(), px = cx + (x - W / 2) / (fw * k), py = cy + (y - H / 2) / (fh * k);
  k = grenze(n); cx = px - (x - W / 2) / (fw * k); cy = py - (y - H / 2) / (fh * k); setzen();
}
const einszu = (x, y) => { if (!I.naturalWidth) return; if (k > 1.01) { k = 1; setzen(); } else zoom(eins(), x, y); };
function leeren() { V.pause(); V.hidden = true; V.removeAttribute('src'); V.load(); if (adresse) { URL.revokeObjectURL(adresse); adresse = ''; } }
const beides = g => g.d.some(x => x.art === 'jpg') && g.d.some(x => x.art === 'raw');
async function auf(i) {
  const v = sichtbar(); if (i < 0 || i >= v.length) return;
  if (offen < 0) rawAn = art === 'raw';
  const g = v[i]; offen = i; leeren(); $('voll').hidden = false; k = 1; cx = cy = .5; $('vt').textContent = '';
  $('vn').textContent = g.name + ' · ' + (i + 1) + ' von ' + v.length; $('vz').disabled = i === 0; $('vm').disabled = i === v.length - 1; zeigen();
  I.style.visibility = 'hidden'; I.onload = () => { I.style.visibility = ''; setzen(); };
  if (g.klein || g.mini) I.src = g.klein || g.mini; else I.removeAttribute('src');
  await laden(g, i);
}
// Bild der offenen Kachel laden; beim Umschalten JPEG/RAW bleiben Ausschnitt und Zoom stehen
let ladung = 0;
async function laden(g, i) {
  const nr = ++ladung, raw = rawAn && beides(g);
  $('vart').hidden = !beides(g); for (const b of $('vart').children) b.setAttribute('aria-pressed', (b.dataset.v === 'raw') === raw);
  const spaet = setTimeout(() => { if (nr === ladung && da()) $('vt').textContent = 'Bild wird geladen (' + mb(((raw && g.d.find(x => x.art === 'raw')) || haupt(g) || g.d[0]).f.size) + ') …'; }, 500);
  const film = g.d.find(x => x.art === 'film'), da = () => nr === ladung && sichtbar()[offen] === g && !$('voll').hidden;
  $('v1').hidden = !!film; exif(); kopf(g).then(() => { if (da()) zeigen(); }).catch(() => {}); vorsorgen([g]);
  if (film) { clearTimeout(spaet); adresse = adr(film.f); V.src = adresse; V.hidden = false; return; }
  let q; try { q = await bild(g, raw); } catch (e) { q = null; }
  if (!q || !q.blob) clearTimeout(spaet);
  if (!da()) return;
  if (!q || !q.blob) { $('vt').textContent = q ? 'Dieses RAW enthält keine Vorschau.' : 'Bild nicht mehr lesbar. Bitte den Ordner neu wählen.'; return; }
  const u = adr(q.blob), n = new Image(); n.src = u;
  try { await n.decode(); } catch (e) { clearTimeout(spaet); URL.revokeObjectURL(u); if (da()) $('vt').textContent = 'Bild lässt sich nicht anzeigen.'; return; }
  clearTimeout(spaet); if (!da()) { URL.revokeObjectURL(u); return; }
  if (adresse) URL.revokeObjectURL(adresse);
  adresse = u; I.src = u; $('vt').textContent = q.voll ? '' : raw ? 'RAW: eingebettete Vorschau' : 'Nur RAW vorhanden: eingebettete Vorschau';
  const t = $('vt').textContent; if (t) setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 2500); }
$('vart').onclick = e => { const w = e.target.dataset.v; if (!w || (w === 'raw') === rawAn) return; rawAn = w === 'raw'; $('vt').textContent = ''; laden(sichtbar()[offen], offen); };
// ---- Aufnahmedaten ----
let exifAn = false;
try { exifAn = localStorage.getItem('omdphoto-exif-an') === '1'; } catch (e) {}
async function exif() {
  const g = sichtbar()[offen], K = $('vx'); $('ve').setAttribute('aria-pressed', exifAn); K.hidden = !exifAn; if (!g || !exifAn) return;
  let r; K.textContent = 'Wird gelesen …';
  try { r = await kopf(g); } catch (e) { if (sichtbar()[offen] === g) K.textContent = 'Aufnahmedaten nicht lesbar.'; return; }
  if (sichtbar()[offen] === g && exifAn) exifZeigen(K, exifFelder(), r, g.d.map(q => q.art));
}
$('ve').onclick = () => { exifAn = !exifAn; try { localStorage.setItem('omdphoto-exif-an', exifAn ? '1' : '0'); } catch (e) {} exif(); };
$('geinst').onclick = () => einstellungen();
// Sterne nach den Einstellungen ein- oder ausblenden
window.sterneAnwenden = () => { h.classList.toggle('ohne', !sterneAn()); if (!sterneAn() && ab) { ab = 0; $('gfilter').value = '0'; if (!h.hidden) neuOrdnen(); } if (!h.hidden) { zeigen(); if (sterneAn()) vorsorgen(gewaehlt()); } };
sterneAnwenden();
// ---- Vollbild: nur Bild, Sterne, Aufnahmedaten und eine duenne Leiste; verdeckt auch die Leiste von a-Shell ----
const F = $('voll'), echt = () => document.fullscreenElement || document.webkitFullscreenElement;
let beruehrt = 0, wieder = false;   // iPadOS beendet Vollbild beim Wischen nach unten, auch wenn man nur den 1:1-Ausschnitt verschiebt
const ganzAus = () => { wieder = false; F.classList.remove('ganz', 'pur'); if (echt()) { const p = (document.exitFullscreen || document.webkitExitFullscreen).call(document); if (p) p.catch(() => {}); } if (offen >= 0) setzen(); };
$('vgross').onclick = async () => {
  F.classList.remove('pur'); F.classList.add('ganz'); setzen(); const f = F.requestFullscreen || F.webkitRequestFullscreen;
  try { if (!f) throw 0; await f.call(F); } catch (e) { if (LOKAL) { const t = 'Die Leiste oben lässt sich auf diesem Gerät nicht ausblenden.'; $('vt').textContent = t; setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 4000); } }
};
$('vaus').onclick = ganzAus;
for (const n of ['touchstart', 'touchmove']) G.addEventListener(n, e => { if (k > 1.01 && F.classList.contains('ganz') && e.cancelable) e.preventDefault(); }, {passive: false});
for (const n of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']) G.addEventListener(n, () => { beruehrt = Date.now(); });
// Hat iPadOS es trotzdem beendet: beim naechsten Loslassen (braucht eine Beruehrung) wieder einschalten
G.addEventListener('pointerup', () => { if (!wieder || echt()) return; wieder = false; const f = F.requestFullscreen || F.webkitRequestFullscreen; try { const p = f.call(F); if (p) p.catch(() => {}); } catch (e) {} });
for (const n of ['fullscreenchange', 'webkitfullscreenchange']) document.addEventListener(n, () => { if (echt()) wieder = false; else if (F.classList.contains('ganz') && k > 1.01 && Date.now() - beruehrt < 1500) wieder = true; else F.classList.remove('ganz', 'pur'); if (offen >= 0) requestAnimationFrame(() => { if (offen >= 0) setzen(); }); });
function zu() { ganzAus(); leeren(); $('voll').hidden = true; $('voll').classList.remove('pur'); I.onload = null; I.removeAttribute('src'); offen = -1; finger.clear(); if (veraltet) neuOrdnen(); else schaerfen(); }
$('vzu').onclick = zu; $('vz').onclick = () => auf(offen - 1); $('vm').onclick = () => auf(offen + 1); $('vw').onclick = () => umschalten([sichtbar()[offen]]);
$('v1').onclick = () => einszu(G.clientWidth / 2, G.offsetTop + G.clientHeight / 2);
const mitte = p => [p.reduce((a, b) => a + b.x, 0) / p.length, p.reduce((a, b) => a + b.y, 0) / p.length];
const merk = () => { const p = [...finger.values()], [x, y] = mitte(p); start = {n: p.length, k, cx, cy, x, y, d: p.length > 1 ? Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) : 0, weit: start && start.weit}; };
G.onpointerdown = e => { try { G.setPointerCapture(e.pointerId); } catch (x) {} if (!finger.size) start = null; finger.set(e.pointerId, {x: e.clientX, y: e.clientY}); if (finger.size < 3) { merk(); if (finger.size > 1) start.weit = true; } };
G.onpointermove = e => {
  if (!finger.has(e.pointerId) || !start) return; finger.set(e.pointerId, {x: e.clientX, y: e.clientY});
  const p = [...finger.values()], [x, y] = mitte(p), [fw, fh] = pass(); if (Math.hypot(x - start.x, y - start.y) > 10) start.weit = true;
  if (p.length === 2 && start.d) { k = start.k; cx = start.cx; cy = start.cy; zoom(start.k * Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) / start.d, start.x, start.y); cx -= (x - start.x) / (fw * k); cy -= (y - start.y) / (fh * k); setzen(); }
  else if (p.length === 1 && start.k > 1.01) { cx = start.cx - (x - start.x) / (fw * k); cy = start.cy - (y - start.y) / (fh * k); setzen(); }
};
const hoch = e => {
  if (!finger.has(e.pointerId)) return; finger.delete(e.pointerId); if (finger.size) { merk(); return; }
  const s = start; start = null; if (!s || e.type === 'pointercancel') return; const dx = e.clientX - s.x, dy = e.clientY - s.y;
  if (s.weit) { if (s.n === 1 && s.k <= 1.01 && k <= 1.01 && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy)) auf(offen + (dx < 0 ? 1 : -1)); return; }
  const j = Date.now(); if (j - tippzeit < 320) { clearTimeout(tipp); tippzeit = 0; einszu(e.clientX, e.clientY); } else { tippzeit = j; tipp = setTimeout(() => { $('voll').classList.toggle('pur'); setzen(); }, 330); }
};
G.onpointerup = hoch; G.onpointercancel = hoch;
addEventListener('resize', () => { if (offen >= 0) setzen(); });
addEventListener('keydown', e => { if (offen < 0) return; if (sterneAn() && /^[0-5]$/.test(e.key)) bewerten([sichtbar()[offen]], +e.key); if (e.key === 'Escape') { if (F.classList.contains('ganz')) ganzAus(); else zu(); } if (e.key === 'ArrowLeft') auf(offen - 1); if (e.key === 'ArrowRight') auf(offen + 1); });
if (LOKAL) {   // ---- Betrieb in a-Shell ----
  $('mehrl').hidden = $('mehr').hidden = $('geinst').hidden = true; $('gfoto').hidden = false; $('gzurueck').textContent = '✕ Beenden'; $('gzurueck').style.color = '#ff6b5e';
  $('gal').querySelector('h1').textContent = window.OMD_ORDNER; let aus = false, eilig = false;
  $('gheim').hidden = $('gwechsel').hidden = false; h.querySelector('.kopf').classList.add('lokal'); let wechselt = false;
  const D = document.createElement('div'); D.hidden = true; D.setAttribute('role', 'status'); D.style.cssText = 'position:fixed;inset:0;z-index:40;background:var(--bg);display:grid;place-items:center;padding:24px';
  D.innerHTML = '<div style="width:100%;max-width:420px"><h2 style="font-size:22px"></h2><div id="wbar" style="height:6px;border-radius:3px;background:var(--li);margin:10px 0 14px;overflow:hidden"><b style="display:block;height:100%;width:30%;background:var(--ak);border-radius:3px;animation:lauf 1.5s linear infinite"></b></div><p style="color:var(--ls);margin:0"></p><button class="kn" hidden style="width:100%;margin-top:18px;background:var(--li)">Zurück zu den Bildern</button></div>'; h.append(D);
  const sag = (t, p) => { D.querySelector('h2').textContent = t; D.querySelector('p').textContent = p; };
  $('gwechsel').onclick = async () => {
    await abwarten(); if (aus || wechselt) return; wechselt = true; const seit = Date.now(), knopf = D.querySelector('button'); let zurueck = false;
    sag('Verzeichnis auswählen', 'Es öffnet sich die Dateien-Auswahl. Zum Ordner gehen und „Öffnen“ antippen.'); knopf.hidden = true; knopf.onclick = () => { zurueck = true; }; D.hidden = false;
    try {
      await ruf('/api/waehlen', {art: 'neu'});
      for (;;) {
        const l = await ruf('/api/lage');
        if (l.phase === 'bereit') { aus = true; sag('Verzeichnis wird geöffnet …', ''); location.reload(); return; }
        if (l.phase === 'aus' || zurueck) { if (l.text) meldung = l.text; break; }
        if (Date.now() - seit > 15000) knopf.hidden = false;
        await new Promise(f => setTimeout(f, 300));
      }
    } catch (e) { meldung = 'Das Programm antwortet nicht. Bitte über das omdphoto-Symbol neu starten.'; }
    D.hidden = true; wechselt = false; eilig = false; zeigen();
  };
  const abwarten = async () => {   // auf das Schreiben der Sterne warten, solange es vorangeht; ein zweiter Tipp geht sofort weiter
    if (!offenGesamt || eilig) return; eilig = true; meldung = 'Sterne werden noch gespeichert …'; zeigen(); let stand0 = offenFertig, t = Date.now();
    while (offenGesamt && !aus && Date.now() - t < 10000) { await new Promise(f => setTimeout(f, 200)); if (offenFertig !== stand0) { stand0 = offenFertig; t = Date.now(); } }
  };
  $('gheim').onclick = async () => { await abwarten(); if (aus) return; aus = true; location.href = '/'; };
  $('gzurueck').onclick = async () => { await abwarten(); if (aus) return; aus = true; try { await ruf('/api/ende', {heim: true}); } catch (e) {} lauf++; h.hidden = true; if (blick) blick.disconnect(); if (wache) wache.disconnect(); const n = document.createElement('p'); n.style.padding = '40px 24px'; n.textContent = 'omdphoto ist beendet. Bleibt dieses Fenster stehen, kannst du es schließen.'; document.body.append(n); };
  $('gfoto').onclick = async () => {
    const p = gewaehlt().flatMap(dateien).map(x => x.f.webkitRelativePath); foto = 'Wird an die Fotos-App übergeben …'; zeigen(); let a = null;
    try { await ruf('/api/ordner-fotos', {pfade: p}); for (;;) { a = await ruf('/api/status'); if (!a.laeuft) break; foto = 'Fotos-App: ' + a.nr + ' von ' + a.anzahl; zeigen(); await new Promise(f => setTimeout(f, 400)); } } catch (e) {}
    foto = ''; meldung = a ? a.fertig.length + (a.fertig.length === 1 ? ' Datei' : ' Dateien') + ' in der Fotos-App.' + (a.fehler.length ? ' ' + a.fehler.slice(0, 3).join(' · ') : '') : 'Das Programm antwortet nicht.'; zeigen();
  };
  (async () => {   // Ordner schrittweise uebernehmen, waehrend Python noch sucht
    let ab = 0, erst = true, pause = 150; kommt = true; h.hidden = false; $('galle').disabled = $('gteil').disabled = $('gfoto').disabled = $('gstern').disabled = true;
    for (const b of $('gart').children) b.setAttribute('aria-pressed', b.dataset.v === art); $('gsort').value = sort;
    const p = document.createElement('p'); p.id = 'gwarte'; p.style.cssText = 'margin:40px 0;text-align:center;color:var(--ls)'; p.textContent = 'Verzeichnis wird geöffnet. Die ersten Bilder erscheinen gleich.'; $('gin').append(p); balken();
    const spaet = setTimeout(() => { p.textContent = 'Das Laufwerk antwortet langsam. Bitte noch etwas Geduld.'; }, 8000);
    while (!aus) {
      if (wechselt) { await new Promise(f => setTimeout(f, 300)); continue; }
      let a; try { a = await ruf('/api/dateien?ab=' + ab); } catch (e) { kommt = false; meldung = 'Das Programm antwortet nicht. Bitte über das omdphoto-Symbol neu starten.'; zeigen(); return; }
      if (wechselt) continue;   // Antwort koennte schon zum neuen Verzeichnis gehoeren
      if (a.eintraege.length) { ab += a.eintraege.length; einlesen(a.eintraege.map(e => new NetzDatei(...e)), !erst, true); erst = false; clearTimeout(spaet); }
      if (a.fertig && ab >= a.anzahl) break;
      if (ab >= a.anzahl) { await new Promise(f => setTimeout(f, pause)); pause = Math.min(4000, pause * 1.6); }
    }
    kommt = false; clearTimeout(spaet); if (erst) einlesen([]); balken();
  })();
  setInterval(() => { if (!aus) ruf('/api/status').catch(() => {}); }, 2000);
  return;
}
// Solange iOS nach der Auswahl die Dateiliste zusammenstellt, erfaehrt die Seite nichts. Darum liegt der Hinweis
// schon hinter der Dateien-Auswahl und ist zu sehen, sobald sie zugeht.
const W = document.createElement('div'); W.id = 'warte'; W.hidden = true; W.setAttribute('role', 'status');
W.innerHTML = '<style>#warte{position:fixed;inset:0;z-index:29;background:var(--bg);display:grid;place-items:center;padding:24px}#warte>div{width:100%;max-width:420px}#warte h2{margin:0 0 8px;font-size:22px}#warte p{color:var(--ls);margin:14px 0 0}#warte button{font:inherit;color:inherit;border:0;margin-top:20px;width:100%;min-height:50px;border-radius:12px;background:var(--li)}@keyframes lauf{from{transform:translateX(-100%)}to{transform:translateX(330%)}}#warte.offen b{width:30%;animation:lauf 1.5s linear infinite}</style><div><h2></h2><i><b></b></i><p></p><button>Ausblenden</button></div>';
document.body.append(W);
const warte = (t, p) => { W.querySelector('h2').textContent = t; W.querySelector('p').textContent = p; W.classList.add('offen'); W.hidden = false; };
W.querySelector('button').onclick = () => { W.hidden = true; };
for (const i of ['ordner', 'einzeln']) {
  $(i).onclick = () => setTimeout(() => warte('Verzeichnis wird geöffnet …', 'Dein Gerät stellt die Dateiliste zusammen. Bei Netzlaufwerken und großen Ordnern kann das dauern, und das Gerät verrät nicht, wie weit es ist. Danach öffnen sich die Bilder von selbst. Schneller geht es, wenn du zuerst einen kleinen Unterordner öffnest und den Rest danach mit „＋ Ordner“ dazulädst.'), 250);
  $(i).addEventListener('cancel', () => setTimeout(() => { W.hidden = true; }, 300));
  $(i).onchange = e => {
    const l = [...e.target.files]; e.target.value = '';
    warte(l.length.toLocaleString('de-DE') + (l.length === 1 ? ' Datei gefunden' : ' Dateien gefunden'), 'Die Übersicht wird aufgebaut …');
    setTimeout(() => { einlesen(l); W.hidden = true; }, 60);
  };
}
$('mehr').onclick = () => setTimeout(() => { kommt = true; balken(); }, 250);
$('mehr').addEventListener('cancel', () => setTimeout(() => { kommt = false; balken(); }, 300));
$('mehr').onchange = e => { const l = [...e.target.files]; e.target.value = ''; kommt = false; if (!h.hidden) einlesen(l, true); };
})();
/*GALERIE-ENDE*/
</script></body></html>"""
MEDIEN = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "orf": "application/octet-stream", "ori": "application/octet-stream",
          "mov": "video/quicktime", "mp4": "video/mp4"}
STERNE_DATEI = os.path.join(ABLAGE, ".sterne.json")
STERNE_AN = "sterne=0" not in sys.argv[1:]


def neuer_ordner(wurzel):
    return {"wurzel": wurzel, "liste": [], "index": {}, "fertig": wurzel is None}


ordner = neuer_ordner(None)
lage = {"phase": "", "text": "", "seit": 0}   # Stand der Ordnerauswahl fuer die Uebersicht
gleich = [None]   # "neu"/"letzter": Verzeichnis sofort oeffnen, sobald die Uebersicht zu sehen ist
auftraege = []   # Befehle, die nur der Hauptfaden an a-Shell geben darf
EINST_DATEI = os.path.join(ABLAGE, ".einstellungen.json")
EINST_FELDER = ("brennweite", "belichtung", "blende", "iso", "kamera", "objektiv", "datum", "uhrzeit", "format")


SCHREIBEN = "schreiben=1" in sys.argv[1:] and STERNE_AN   # Sterne in die Originale, nur auf Wunsch


def einstellungen_setzen(d):
    global EXIF, STERNE_AN, SCHREIBEN
    EXIF = ",".join(f for f in EINST_FELDER if f in str(d.get("felder", EXIF)).split(","))
    STERNE_AN = d.get("sterne", STERNE_AN) is True
    SCHREIBEN = STERNE_AN and d.get("schreiben", SCHREIBEN) is True


def einstellungen_lesen():
    """Eigene Datei geht vor; beim ersten Start gelten die Angaben der Startseite."""
    try:
        with open(EINST_DATEI, encoding="utf-8") as f:
            einstellungen_setzen(json.load(f))
    except (OSError, ValueError, AttributeError):
        pass


def einstellungen_merken(d):
    einstellungen_setzen(d)
    os.makedirs(ABLAGE, exist_ok=True)
    with open(EINST_DATEI + ".neu", "w", encoding="utf-8") as f:
        json.dump({"felder": EXIF, "sterne": STERNE_AN, "schreiben": SCHREIBEN}, f)
    os.replace(EINST_DATEI + ".neu", EINST_DATEI)


NAMEN_DATEI = os.path.join(ABLAGE, ".namen.json")   # Regeln fuer Ordner und Dateinamen samt Voreinstellungen


def namen_lesen():
    try:
        with open(NAMEN_DATEI, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def namen_merken(d):
    os.makedirs(ABLAGE, exist_ok=True)
    with open(NAMEN_DATEI + ".neu", "w", encoding="utf-8") as f:
        json.dump({"S": d.get("S") or {}, "profile": d.get("profile") or {}, "profil": str(d.get("profil") or "")}, f, ensure_ascii=False)
    os.replace(NAMEN_DATEI + ".neu", NAMEN_DATEI)


def ordner_oeffnen(wurzel):
    global ordner
    ordner = neuer_ordner(os.path.abspath(wurzel))
    threading.Thread(target=ordner_suchen, args=(ordner,), daemon=True).start()


def zeile_merken(name, text):
    with open(os.path.join(EIGEN, name), "w", encoding="utf-8") as f:
        f.write(text)


def waehlen_mac(art):
    """Auswahlfenster von macOS; "letzter" und der Zielordner stehen als Text neben dem Programm."""
    global ZIEL, GEAENDERT, GELADEN
    if art == "letzter":
        wo = zeile_lesen("letzter.txt")
        if not wo or not os.path.isdir(wo):
            lage.update(phase="aus", text="Es wurde noch kein Verzeichnis geöffnet." if not wo else
                        "Das zuletzt geöffnete Verzeichnis ist nicht erreichbar. Ist das Netzlaufwerk verbunden? Sonst bitte neu auswählen.")
            return
    else:
        frage = "Wohin sollen die Bilder von der Kamera?" if art == "ziel" else "Welches Verzeichnis möchtest du ansehen?"
        a = subprocess.run(["osascript", "-e", "activate", "-e", 'POSIX path of (choose folder with prompt "%s")' % frage],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        wo = a.stdout.decode("utf-8").rstrip("\n")
        if a.returncode or not os.path.isdir(wo):
            abgebrochen = b"-128" in a.stderr
            lage.update(phase="aus", text="" if abgebrochen else "Das Verzeichnis ließ sich nicht öffnen.")
            return
        wo = wo.rstrip("/") or "/"
    if art == "ziel":
        if job["laeuft"]:
            lage.update(phase="aus", text="Es wird gerade geladen. Den Zielordner bitte danach ändern.")
            return
        zeile_merken("ziel.txt", wo)
        ZIEL, GEAENDERT = wo, os.path.join(wo, ".geaendert.json")
        GELADEN = os.path.join(wo, ".geladen.json")
        geaendert_lesen()
        geladen_lesen()
        lage.update(phase="neu", text="")
        return
    zeile_merken("letzter.txt", wo)
    ordner_oeffnen(wo)
    sicht["pfad"] = "/ordner"
    lage.update(phase="bereit", text="")


# Am Mac heisst manches anders. Links steht der Text fuer iPhone und iPad.
MAC_TEXTE = [
    ("dieses Gerät in den Einstellungen damit verbinden", "den Mac über das WLAN-Symbol oben am Bildschirm damit verbinden"),
    ("Ordner der Dateien-App und Netzlaufwerke.", "Ordner auf dem Mac und Netzlaufwerke."),
    ("Es öffnet sich die Dateien-Auswahl. Zum Ordner gehen und „Öffnen“ antippen.",
     "Es öffnet sich ein Auswahlfenster. Es kann hinter dem Browser liegen."),
    ("Keine Auswahl zu sehen? Dann omdphoto beenden und auf der Startseite unter „Hilfe“ den Ersatzweg nehmen.",
     "Keine Auswahl zu sehen? Sie liegt vielleicht hinter dem Browserfenster."),
    ("Bitte über das omdphoto-Symbol neu starten.", "Bitte auf der omdphoto-Startseite neu starten."),
    ("Bleibt dieses Fenster stehen, kannst du es schließen.", "Du kannst dieses Fenster schließen."),
]


def geraetetext(seite):
    if MAC:
        for a, b in MAC_TEXTE:
            seite = seite.replace(a, b)
        seite = seite.replace("</head>", "<style>.nurmac{display:block!important}label:has(>[value=fotos]),#gfoto{display:none!important}</style></head>", 1)
    return seite


def ziel_kurz():
    heim = os.path.expanduser("~")
    return "~" + ZIEL[len(heim):] if ZIEL.startswith(heim + "/") else ZIEL


def waehlen(art):
    """Laeuft im Hauptfaden: Dateien-Auswahl von a-Shell zeigen oder zum gemerkten Ordner springen."""
    if MAC:
        try:
            waehlen_mac(art)
        except Exception as e:
            lage.update(phase="aus", text="Das hat nicht geklappt: %s" % e)
        return
    eigen = os.path.dirname(os.path.abspath(__file__))
    try:
        os.system("cd")
        os.chdir(eigen)
        vorher = os.path.realpath(os.getcwd())
        os.system("pickFolder" if art == "neu" else "jump omdphoto")
        wo = os.getcwd()
        if os.path.realpath(wo) == vorher or not os.path.isdir(wo):
            lage.update(phase="aus", text="" if art == "neu" else
                        "Das zuletzt geöffnete Verzeichnis ist nicht erreichbar. Ist das Netzlaufwerk verbunden? Sonst bitte neu auswählen.")
            return
        if art == "neu":
            os.system("deletemark omdphoto")
            os.system("bookmark omdphoto")
        ordner_oeffnen(wo)
        sicht["pfad"] = "/ordner"   # falls die Anzeige neu geoeffnet werden muss
        lage.update(phase="bereit", text="")
    except Exception as e:
        lage.update(phase="aus", text="Das Verzeichnis ließ sich nicht öffnen: %s" % e)
    finally:   # nicht auf dem Laufwerk stehen bleiben, falls es verschwindet
        os.system("cd")
        os.chdir(eigen)


XMP_KOPF = b"http://ns.adobe.com/xap/1.0/\0"
XMP_WERT = re.compile(rb"(xmp:Rating\s*(?:=\s*[\"']|>)\s*)(-?\d)")


class SterneFehler(Exception):
    pass


def tiff_sterne_ort(t):
    """Stelle und Byte-Reihenfolge des EXIF-Feldes Rating in IFD0; None = kein Feld."""
    e = {b"II": "<", b"MM": ">"}.get(t[:2])
    if not e or len(t) < 8:
        return None
    pos = struct.unpack(e + "I", t[4:8])[0]
    if pos + 2 > len(t):
        return None
    for i in range(struct.unpack(e + "H", t[pos:pos + 2])[0]):
        p = pos + 2 + 12 * i
        if p + 12 > len(t):
            break
        tag, typ, n = struct.unpack(e + "HHI", t[p:p + 8])
        if tag == 0x4746 and typ == 3 and n == 1:
            return p + 8, e
    return None


def kopf_mit_sternen(kopf, n):
    """Dateikopf mit neuer Bewertung. SterneFehler, wenn die Datei das nicht sicher zulaesst."""
    neu = bytearray(kopf)
    if kopf[:2] != b"\xff\xd8":   # ORF: nur ein vorhandenes Feld aendern, nie etwas einfuegen
        ort = tiff_sterne_ort(kopf)
        if not ort:
            raise SterneFehler("RAW ohne Feld für Sterne")
        neu[ort[0]:ort[0] + 2] = struct.pack(ort[1] + "H", n)
        return bytes(neu)
    teile, p = [], 2
    while p + 4 <= len(kopf) and kopf[p] == 0xFF and kopf[p + 1] != 0xDA:
        q = p + 2 + struct.unpack(">H", kopf[p + 2:p + 4])[0]
        teile.append((kopf[p + 1], p, q))
        p = q
    if p + 2 > len(kopf) or kopf[p] != 0xFF or kopf[p + 1] != 0xDA:
        raise SterneFehler("Aufbau des JPEG nicht erkannt")
    exif = next((t for t in teile if t[0] == 0xE1 and kopf[t[1] + 4:t[1] + 10] == b"Exif\0\0"), None)
    ort = tiff_sterne_ort(kopf[exif[1] + 10:exif[2]]) if exif else None
    if ort:
        o = exif[1] + 10 + ort[0]
        neu[o:o + 2] = struct.pack(ort[1] + "H", n)
    xmp = next((t for t in teile if t[0] == 0xE1 and kopf[t[1] + 4:].startswith(XMP_KOPF)), None)
    if not xmp:
        if n == 0:
            return bytes(neu)
        jfif = next((t for t in teile if t[0] == 0xE0), None)
        ab = exif[2] if exif else jfif[2] if jfif else 2
        x = (XMP_KOPF + b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
             b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
             b'xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="%d"/></rdf:RDF></x:xmpmeta><?xpacket end="w"?>' % n)
        return bytes(neu[:ab]) + b"\xff\xe1" + struct.pack(">H", len(x) + 2) + x + bytes(neu[ab:])
    alt = kopf[xmp[1] + 4:xmp[2]]
    if XMP_WERT.search(alt):
        x = XMP_WERT.sub(lambda m: m.group(1) + b"%d" % n, alt, count=1)
    elif n == 0:
        return bytes(neu)
    else:
        m = re.search(rb"<rdf:Description[^>]*?(?=/?>)", alt)
        if not m:
            raise SterneFehler("XMP-Daten nicht erkannt")
        dazu = (b"" if b"xmlns:xmp=" in m.group(0) else b' xmlns:xmp="http://ns.adobe.com/xap/1.0/"') + b' xmp:Rating="%d"' % n
        x = alt[:m.end()] + dazu + alt[m.end():]
    mehr = len(x) - len(alt)   # vorhandenen Leerraum am Ende nutzen, damit die Laenge gleich bleibt
    m = re.search(rb"\s+(?=<\?xpacket end)", x)
    if mehr > 0 and m and len(m.group(0)) > mehr:
        x = x[:m.start()] + x[m.start() + mehr:]
    elif mehr < 0 and m:
        x = x[:m.start()] + b" " * -mehr + x[m.start():]
    if len(x) != len(alt) and any(t[0] == 0xE2 and kopf[t[1] + 4:t[1] + 8] == b"MPF\0" and t[1] < xmp[1] for t in teile):
        raise SterneFehler("Aufbau des JPEG lässt keine Änderung zu")
    if len(x) + 2 > 65535:
        raise SterneFehler("XMP-Daten zu groß")
    return bytes(neu[:xmp[1]]) + b"\xff\xe1" + struct.pack(">H", len(x) + 2) + x + bytes(neu[xmp[2]:])


def sterne_schreiben(pfad, n):
    """Bewertung ins Original schreiben. True = geaendert, False = stand schon so drin."""
    pfad = os.path.realpath(pfad)
    if not os.access(pfad, os.W_OK):
        raise SterneFehler("schreibgeschützt")
    vorher = os.stat(pfad)
    with open(pfad, "rb") as f:
        kopf = f.read(1048576)
    if (lies_sterne(kopf) or 0) == n:
        return False
    neu = kopf_mit_sternen(kopf, n)
    if (lies_sterne(neu) or 0) != n:
        raise SterneFehler("Prüfung fehlgeschlagen")
    if len(neu) == len(kopf):   # nur wenige Bytes aendern sich: direkt in der Datei
        stellen = [i for i in range(len(neu)) if neu[i] != kopf[i]]
        von, bis = stellen[0], stellen[-1] + 1
        with open(pfad, "r+b") as f:
            f.seek(von)
            f.write(neu[von:bis])
            f.flush()
            os.fsync(f.fileno())
        with open(pfad, "rb") as f:
            gut = f.read(len(neu)) == neu
        if not gut or os.path.getsize(pfad) != vorher.st_size:
            with open(pfad, "r+b") as f:
                f.seek(von)
                f.write(kopf[von:bis])
            raise SterneFehler("Prüfung nach dem Schreiben fehlgeschlagen")
        return True
    # Datei wird laenger: vollstaendige Kopie daneben anlegen, pruefen und erst dann austauschen
    teil = os.path.join(os.path.dirname(pfad), ".omdphoto-" + os.path.basename(pfad) + ".teil")
    try:
        with open(pfad, "rb") as a, open(teil, "wb") as z:
            a.seek(len(kopf))
            z.write(neu)
            shutil.copyfileobj(a, z, 1048576)
            z.flush()
            os.fsync(z.fileno())
        with open(pfad, "rb") as a, open(teil, "rb") as z:
            a.seek(len(kopf))
            gleich = z.read(len(neu)) == neu
            while gleich:
                x, y = a.read(1048576), z.read(1048576)
                gleich = x == y
                if not x:
                    break
        jetzt = os.stat(pfad)
        if not gleich or (jetzt.st_size, jetzt.st_mtime) != (vorher.st_size, vorher.st_mtime):
            raise SterneFehler("Prüfung der Kopie fehlgeschlagen")
        try:
            shutil.copymode(pfad, teil)
        except OSError:
            pass
        os.replace(teil, pfad)
    finally:
        try:
            os.remove(teil)
        except OSError:
            pass
    geaendert_merken(pfad, vorher.st_size)
    return True


def sterne_auftrag(pfade, n):
    """Schreibt nacheinander; meldet je Datei den neuen Stand oder den Grund, warum es nicht ging."""
    fertig, fehler = [], []
    for p in pfade:
        echt = ordner["index"].get(p)
        if not echt or p.lower().endswith((".mov", ".mp4")):
            continue
        try:
            with schreib_sperre:
                sterne_schreiben(echt, n)
                st = os.stat(echt)
            e = [p, st.st_size, int(st.st_mtime * 1000)]
            fertig.append(e)
            for i, x in enumerate(ordner["liste"]):
                if x[0] == p:
                    ordner["liste"][i] = e
                    break
        except SterneFehler as e:
            fehler.append([p, str(e)])
        except OSError as e:
            fehler.append([p, "nicht beschreibbar (%s)" % (e.strerror or e)])
    return {"fertig": fertig, "fehler": fehler}


schreib_sperre = threading.Lock()


def nebeneinander(f, werte):
    """Wie map() mit 8 Faeden, haelt aber das Beenden nie auf, auch wenn ein Laufwerk nicht mehr antwortet."""
    ergebnis, stellen, sperre = [None] * len(werte), iter(range(len(werte))), threading.Lock()

    def faden():
        while not ende.is_set():
            with sperre:
                i = next(stellen, None)
            if i is None:
                return
            ergebnis[i] = f(werte[i])
    faeden = [threading.Thread(target=faden, daemon=True) for _ in range(min(8, len(werte)))]
    for t in faeden:
        t.start()
    for t in faeden:
        while t.is_alive() and not ende.is_set():
            t.join(0.2)
    return ergebnis


def ordner_suchen(ordner):
    """Dateien schrittweise sammeln, neueste Ordnernamen zuerst. Nur lesen."""
    alle, wurzel = globals(), ordner["wurzel"]
    name = os.path.basename(wurzel.rstrip("/")) or "Ordner"

    def eintrag(e):
        try:
            st = e.stat()
            return [name + e.path[len(wurzel):], st.st_size, int(st.st_mtime * 1000)], e.path
        except OSError:
            return None
    offen = [wurzel]
    try:
        while offen and not ende.is_set() and alle["ordner"] is ordner:
            d = offen.pop()
            dateien, unter = [], []
            try:
                with os.scandir(d) as es:
                    for e in es:
                        if e.name.startswith(".") or e.name in ("@eaDir", "#recycle"):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            unter.append(e.path)
                        elif e.name.rsplit(".", 1)[-1].lower() in MEDIEN:
                            dateien.append(e)
            except OSError:
                continue
            offen += sorted(unter)
            dateien.sort(key=lambda e: e.name, reverse=True)
            for i in range(0, len(dateien), 200):
                if ende.is_set() or alle["ordner"] is not ordner:   # beendet oder anderer Ordner gewaehlt
                    return
                # RAW und JPEG eines Bildes bleiben im selben Abruf: erst sammeln, dann auf einmal anhaengen
                neu = [x for x in nebeneinander(eintrag, dateien[i:i + 200]) if x]
                ordner["index"].update({x[0][0]: x[1] for x in neu})
                ordner["liste"] += [x[0] for x in neu]
    finally:
        ordner["fertig"] = True


UEBERSICHT = r"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>omdphoto</title>
<style>:root{--bg:#14161a;--fl:#20242b;--li:#343a44;--tx:#f1f3f6;--ls:#a4adba;--ak:#ff9f2e;--rt:#ff6b5e}*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--tx);font:17px/1.45 -apple-system,system-ui,sans-serif;padding:calc(16px + env(safe-area-inset-top)) 18px calc(28px + env(safe-area-inset-bottom))}
main{max-width:600px;margin:0 auto}header{display:flex;align-items:center;justify-content:space-between}h1{font-size:26px;margin:0}
button{font:inherit;color:inherit;border:0;cursor:pointer}button:focus-visible{outline:3px solid #fff;outline-offset:3px}
#ende{min-height:44px;padding:0 14px;border-radius:10px;background:var(--fl);color:var(--rt);box-shadow:inset 0 0 0 1px var(--rt)}
section{background:var(--fl);border-radius:18px;padding:18px;margin:16px 0}h2{font-size:20px;margin:0 0 4px}p{margin:0;color:var(--ls)}
.g,.k{display:block;width:100%;border-radius:14px;font-weight:700;margin-top:12px}.g{min-height:62px;font-size:19px;background:var(--ak);color:#14161a}.k{min-height:50px;background:var(--li)}
#meld{margin:16px 0 0;padding:14px;border-radius:12px;background:var(--fl);border-left:4px solid var(--rt);color:var(--tx)}#meld:empty,#lauf:empty{display:none}#lauf{margin-top:14px}
#warte{position:fixed;inset:0;background:var(--bg);display:grid;place-items:center;padding:24px}#warte>div{width:100%;max-width:420px}#warte i{display:block;height:6px;border-radius:3px;background:var(--li);margin:10px 0 14px;overflow:hidden}
#warte b{display:block;height:100%;width:30%;background:var(--ak);border-radius:3px;animation:l 1.5s linear infinite}@keyframes l{from{transform:translateX(-100%)}to{transform:translateX(330%)}}
dialog{border:0;border-radius:18px;background:var(--fl);color:var(--tx);padding:20px;width:min(440px,calc(100vw - 32px));max-height:calc(100dvh - 32px);overflow:auto}dialog::backdrop{background:#000a}
dialog label{display:flex;align-items:center;gap:12px;min-height:46px;padding:4px 12px;border-radius:10px}dialog label:has(:checked){background:var(--li)}dialog input{width:20px;height:20px;accent-color:var(--ak);flex:none}dialog p{margin:6px 0 12px;font-size:15px}
.nurmac{display:none}[hidden]{display:none!important}</style></head><body><main>
<header><h1>omdphoto</h1><button id="ende">✕ Beenden</button></header><div id="meld" role="alert"></div><p id="lauf" role="status"></p>
<section><h2>Bilder von der Kamera laden</h2><p>An der Kamera das WLAN starten und dieses Gerät in den Einstellungen damit verbinden.</p><button class="g" id="kamera">Kamera öffnen</button></section>
<section><h2>Bilder in einem Verzeichnis ansehen</h2><p>Ordner der Dateien-App und Netzlaufwerke.</p><button class="g" id="neu">Verzeichnis öffnen</button><button class="k" id="letzter">Zuletzt geöffnetes Verzeichnis</button><button class="k" id="eigene">Von der Kamera geladene Bilder</button></section>
<button class="k" id="einst" style="background:var(--fl)">Einstellungen</button><p style="text-align:center;margin-top:14px;font-size:14px">Version __VERSION__</p></main>
<div id="warte" role="status" hidden><div><h2 id="wt"></h2><i><b></b></i><p id="wp"></p><button class="k" id="wzu" hidden>Zurück zur Übersicht</button></div></div>
<dialog id="dlg"><h2>Einstellungen</h2><div class="nurmac" style="margin:8px 0 16px"><p style="margin:0;overflow-wrap:anywhere">Bilder von der Kamera kommen nach: <span id="zo" style="color:var(--tx)"></span></p><button class="k" id="ziel" style="margin-top:8px">Zielordner ändern …</button></div><label><input type="checkbox" id="es"><span>Sterne im Verzeichnis anzeigen und vergeben</span></label><label><input type="checkbox" id="eo"><span>Sterne in die Originaldateien schreiben</span></label><p>Auch auf Netzlaufwerken. Andere Programme sehen die Sterne dann auch. Bitte vorher ein Backup haben.</p><p>Was soll der Knopf „EXIF“ beim Ansehen zeigen?</p><div id="ef"></div><button class="g" id="ez">Fertig</button></dialog>
<script>
'use strict';
const E=__EINST__,$=i=>document.getElementById(i),ruf=(p,d)=>fetch(p,d?{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify(d)}:{cache:'no-store'}).then(r=>r.json());
let aus=false,wartet=0;
const NAMEN={brennweite:'Brennweite',belichtung:'Belichtungszeit',blende:'Blende',iso:'ISO',kamera:'Kameramodell',objektiv:'Objektivmodell',datum:'Aufnahmedatum',uhrzeit:'Uhrzeit der Aufnahme',format:'Dateiformat (JPEG oder JPEG + RAW)'};
for(const f in NAMEN){const l=document.createElement('label'),c=document.createElement('input'),s=document.createElement('span');c.type='checkbox';c.value=f;c.checked=E.felder.split(',').includes(f);s.textContent=NAMEN[f];l.append(c,s);$('ef').append(l)}
$('es').checked=E.sterne;$('eo').checked=E.schreiben;$('eo').disabled=!E.sterne;
$('dlg').onchange=()=>{$('eo').disabled=!$('es').checked;ruf('/api/einstellungen',{felder:[...$('ef').querySelectorAll(':checked')].map(c=>c.value).join(','),sterne:$('es').checked,schreiben:$('es').checked&&$('eo').checked}).catch(()=>weg())};
$('einst').onclick=()=>$('dlg').showModal();$('ez').onclick=()=>$('dlg').close();
const weg=()=>{$('meld').textContent='Das Programm antwortet nicht. Bitte über das omdphoto-Symbol neu starten.';$('warte').hidden=true;wartet=0};
$('kamera').onclick=()=>{location.href='/kamera'};
const T={neu:['Verzeichnis auswählen','Es öffnet sich die Dateien-Auswahl. Zum Ordner gehen und „Öffnen“ antippen.'],letzter:['Verzeichnis wird geöffnet …','Bei Netzlaufwerken kann das einen Moment dauern.'],eigene:['Verzeichnis wird geöffnet …',''],ziel:['Zielordner auswählen','Es öffnet sich ein Auswahlfenster. Es kann hinter dem Browser liegen.']};
$('zo').textContent=E.ziel;
for(const a in T)$(a).onclick=async()=>{$('dlg').close();$('meld').textContent='';[$('wt').textContent,$('wp').textContent]=T[a];$('wzu').hidden=true;$('warte').hidden=false;wartet=Date.now();try{await ruf('/api/waehlen',{art:a})}catch(e){weg();return}schau(a)};
if(E.gleich){[$('wt').textContent,$('wp').textContent]=T[E.gleich];$('warte').hidden=false;wartet=Date.now();setTimeout(()=>schau(E.gleich))}
async function schau(a){
 while(wartet&&!aus){let l;try{l=await ruf('/api/lage')}catch(e){weg();return}
  if(l.phase==='bereit'){$('wt').textContent='Verzeichnis wird geöffnet …';$('wp').textContent='';location.href='/ordner';return}
  if(l.phase==='neu'){location.reload();return}
  if(l.phase==='aus'){$('warte').hidden=true;wartet=0;$('meld').textContent=l.text;return}
  if(Date.now()-wartet>15000){$('wzu').hidden=false;$('wp').textContent=a!=='letzter'?'Keine Auswahl zu sehen? Dann omdphoto beenden und auf der Startseite unter „Hilfe“ den Ersatzweg nehmen.':'Das Laufwerk antwortet nicht. Ist das Gerät im richtigen WLAN?'}
  await new Promise(f=>setTimeout(f,300))}}
$('wzu').onclick=()=>{$('warte').hidden=true;wartet=0};
$('ende').onclick=async()=>{aus=true;try{await ruf('/api/ende',{heim:true})}catch(e){}document.body.innerHTML='<p style="padding:40px 24px">omdphoto ist beendet. Bleibt dieses Fenster stehen, kannst du es schließen.</p>'};
(async()=>{while(!aus){try{const j=await ruf('/api/status');if(aus)break;$('lauf').textContent=j.laeuft?'Es wird noch geladen: '+j.nr+' von '+j.anzahl+'. Die Anzeige findest du unter „Kamera öffnen“.':''}catch(e){if(!aus)weg()}await new Promise(f=>setTimeout(f,1500))}})();
addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
</script></body></html>"""


def kamera_seite():
    wo = "im Ordner „%s“" % ziel_kurz() if MAC else "Ordner „Kamerabilder“ in der Dateien-App"
    return geraetetext(SEITE.replace("__EXIF__", EXIF)).replace("__ZIEL__", json.dumps(wo).replace("<", "\\u003c"), 1).replace(
        "__NAMEN__", json.dumps(namen_lesen()).replace("<", "\\u003c"), 1)


def uebersicht_seite():
    e = json.dumps({"felder": EXIF, "sterne": STERNE_AN, "schreiben": SCHREIBEN,
                    "gleich": gleich[0], "ziel": ziel_kurz()}).replace("<", "\\u003c")
    return geraetetext(UEBERSICHT.replace("__EINST__", e, 1).replace("__VERSION__", VERSION, 1))


def galerie_seite():
    try:
        with open(STERNE_DATEI, encoding="utf-8") as f:
            gemerkt = json.load(f)
    except (OSError, ValueError):
        gemerkt = {}
    daten = json.dumps({"OMD_ORDNER": os.path.basename(ordner["wurzel"].rstrip("/")) or "Bilder", "OMD_FELDER": EXIF,
                        "OMD_STERNE_AN": STERNE_AN, "OMD_SCHREIBEN": SCHREIBEN, "OMD_STERNE": gemerkt}).replace("<", "\\u003c")
    exif = SEITE[SEITE.index("/*EXIF-" + "ANFANG*/"):SEITE.index("/*EXIF-" + "ENDE*/")]
    return geraetetext(GALERIE.replace("__EXIFJS__", exif, 1)).replace("__DATEN__", daten, 1)


def sterne_merken(daten):
    os.makedirs(ABLAGE, exist_ok=True)
    sauber = {str(k): int(v) for k, v in daten.items() if isinstance(v, int) and 0 <= v <= 5}
    with open(STERNE_DATEI + ".neu", "w", encoding="utf-8") as f:
        json.dump(sauber, f)
    os.replace(STERNE_DATEI + ".neu", STERNE_DATEI)


def ordner_fotos(pfade):
    """Dateien ueber eine Zwischenkopie an die Fotos-App geben; das Original bleibt unberuehrt."""
    zwischen = os.path.join(ZIEL, ".uebergabe")
    try:
        app = fotos_start()
        os.makedirs(zwischen, exist_ok=True)
        for i, p in enumerate(pfade):
            name = os.path.basename(p)
            job.update(nr=i + 1, name=name)
            if job["abbruch"]:
                break
            kopie = os.path.join(zwischen, name)
            try:
                shutil.copyfile(ordner["index"][p], kopie)
                app.sichern(kopie, name.rsplit(".", 1)[-1].lower() in ("mov", "mp4"))
                job["fertig"].append(p)
            except (FotosFehler, OSError) as e:
                job["fehler"].append("%s: %s" % (name, e))
            finally:
                fotos_marke_weg()
                try:
                    os.remove(kopie)
                except OSError:
                    pass
    except Abbruch:
        pass
    except FotosFehler as e:
        fotos_marke_weg() if "abgestürzt" not in str(e) else None
        job["fehler"].append("Fotos-App geht nicht: %s" % e)
    except Exception as e:
        job["fehler"].append("Unerwarteter Fehler: %r" % e)
    finally:
        shutil.rmtree(zwischen, ignore_errors=True)
        job.update(laeuft=False)


class Seite(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def senden(self, daten, typ="application/json", code=200, cache="no-store"):
        if not isinstance(daten, bytes):
            daten = json.dumps(daten).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(daten)
        except OSError:
            pass

    def erlaubt(self):
        return self.headers.get("Host", "") in ("localhost:%d" % PORT, "127.0.0.1:%d" % PORT)

    def ordner_get(self, u):
        q = parse_qs(u.query)
        if u.path == "/ordner":
            if not ordner["wurzel"]:
                return self.senden(uebersicht_seite().encode(), "text/html; charset=utf-8")
            return self.senden(galerie_seite().encode(), "text/html; charset=utf-8")
        if u.path == "/api/dateien":
            kontakt[0] = time.time()
            fertig = ordner["fertig"]   # vor der Laenge lesen, sonst koennten Eintraege fehlen
            ab, n = int(q.get("ab", ["0"])[0]), len(ordner["liste"])
            return self.senden({"fertig": fertig, "anzahl": n, "eintraege": ordner["liste"][ab:min(n, ab + 2000)]})
        pfad = ordner["index"].get(q.get("p", [""])[0]) if u.path == "/datei" else None
        if not pfad:
            return self.senden({}, code=404)
        try:
            with open(pfad, "rb") as f:
                groesse = os.fstat(f.fileno()).st_size
                m = re.match(r"^bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
                von = int(m.group(1)) if m else 0
                bis = min(int(m.group(2)) if m and m.group(2) else groesse - 1, groesse - 1)
                if m and von > bis:
                    return self.senden({}, code=416)
                self.send_response(206 if m else 200)
                self.send_header("Content-Type", MEDIEN[pfad.rsplit(".", 1)[-1].lower()])
                self.send_header("Content-Length", str(bis - von + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "max-age=3600")
                if m:
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (von, bis, groesse))
                self.end_headers()
                f.seek(von)
                rest = bis - von + 1
                while rest > 0:
                    x = f.read(min(262144, rest))
                    if not x:
                        break
                    self.wfile.write(x)
                    rest -= len(x)
        except OSError:
            self.close_connection = True

    def do_GET(self):
        if not self.erlaubt():
            return self.senden({}, code=403)
        u = urlsplit(self.path)
        if u.path in ("/", "/kamera", "/ordner"):
            sicht.update(pfad=u.path, geholt=time.time())
        elif u.path in ("/api/status", "/api/lage", "/api/dateien") and self.headers.get("X-Kamerabilder") != "1":
            sicht["lebt"] = time.time()
        if u.path in ("/ordner", "/api/dateien", "/datei"):
            return self.ordner_get(u)
        if u.path == "/":
            return self.senden(uebersicht_seite().encode(), "text/html; charset=utf-8")
        if u.path == "/api/lage":
            kontakt[0] = time.time()
            return self.senden(lage)
        if u.path == "/kamera":
            return self.senden(kamera_seite().encode(), "text/html; charset=utf-8")
        if u.path == "/api/status":
            if self.headers.get("X-Kamerabilder") != "1":   # Abfrage der Oberflaeche
                kontakt[0] = time.time()
            return self.senden(job)
        if u.path == "/api/liste":
            try:
                return self.senden(liste())
            except (KeineKamera, KameraFehler) as e:
                return self.senden({"fehler": str(e)})
        if u.path == "/api/sterne":
            return self.senden({k: v if k != "werte" else dict(v) for k, v in sterne.items()})
        if u.path == "/api/exif":   # Angaben fuer den Dateinamen
            b = bilder.get(parse_qs(u.query).get("p", [""])[0])
            try:
                return self.senden(exif_kamera(b) if b else {}, code=200 if b else 404)
            except (KeineKamera, KameraFehler, OSError):
                return self.senden({}, code=502)
        if u.path == "/kopf":   # Dateianfang fuer die Aufnahmedaten
            b = bilder.get(parse_qs(u.query).get("p", [""])[0])
            if b:
                try:
                    da, datei = vorhanden(b)
                    if da:
                        with open(datei, "rb") as f:
                            return self.senden(f.read(262144), "application/octet-stream")
                    return self.senden(hol_kopf(b, 262144), "application/octet-stream")
                except (KeineKamera, KameraFehler, OSError):
                    return self.senden({}, code=502)
        if u.path in ("/klein", "/gross", "/original", "/raw"):
            p = parse_qs(u.query).get("p", [""])[0]
            if PFAD.match(p):
                try:
                    return self.senden(vorschau(u.path[1:], p), "image/jpeg", cache="max-age=3600")
                except (KeineKamera, KameraFehler):
                    return self.senden({}, code=502)
        self.senden({}, code=404)

    def do_POST(self):
        if not self.erlaubt() or self.headers.get("X-Kamerabilder") != "1":
            return self.senden({}, code=403)
        daten = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/waehlen":
            art = daten.get("art")
            if art == "eigene":
                if os.path.isdir(ZIEL):
                    ordner_oeffnen(ZIEL)
                    lage.update(phase="bereit", text="")
                else:
                    lage.update(phase="aus", text="Es sind noch keine Bilder von der Kamera geladen.")
            elif art in ("neu", "letzter") or art == "ziel" and MAC:
                if lage["phase"] != "waehlt":
                    lage.update(phase="waehlt", text="", seit=time.time())
                    auftraege.append(art)
            return self.senden({"ok": True})
        if self.path == "/api/einstellungen":
            einstellungen_merken(daten)
            return self.senden({"ok": True})
        if self.path == "/api/merken":
            sterne_merken(daten)
            return self.senden({"ok": True})
        if self.path == "/api/sterne-schreiben" and SCHREIBEN:
            n = daten.get("n")
            if n not in (0, 1, 2, 3, 4, 5):
                return self.senden({}, code=400)
            return self.senden(sterne_auftrag(daten.get("pfade", []), n))
        if self.path == "/api/ordner-fotos":
            pfade = [p for p in daten.get("pfade", []) if p in ordner["index"]]
            with job_sperre:
                if job["laeuft"] or not pfade:
                    return self.senden({"ok": False})
                job.update(laeuft=True, warten=False, abbruch=False, nr=0, anzahl=len(pfade), fertig=[], behalten=[], fehler=[])
            threading.Thread(target=ordner_fotos, args=(pfade,), daemon=True).start()
            return self.senden({"ok": True})
        if self.path == "/api/laden":
            return self.senden({"ok": starte(daten.get("pfade", []), "fotos" if daten.get("ziel") == "fotos" else "ordner",
                                              daten.get("ersetzen") is True, daten.get("einheiten") or [])})
        if self.path == "/api/namen":
            namen_merken(daten)
            return self.senden({"ok": True})
        if self.path == "/api/sterne":
            sterne_start()
            return self.senden({"ok": True})
        if self.path == "/api/ende":
            job["abbruch"] = True
            heimweg[0] = daten.get("heim") is True   # nur beim Knopf "Beenden", nicht wenn ein neues Fenster uebernimmt
            self.senden({"ok": True})
            ende.set()
            if lage["phase"] == "waehlt":   # Hauptfaden wartet auf a-Shell: Anschluss hier freigeben
                threading.Thread(target=zumachen, args=(aktuell[0],), daemon=True).start()
            return
        if self.path == "/api/abbruch":
            job["abbruch"] = True
            return self.senden({"ok": True})
        self.senden({}, code=404)


ende = threading.Event()
# Welche Aufnahmedaten gezeigt werden, stellt die Startseite ein und gibt es im Link mit (exif=...).
EXIF = "brennweite,belichtung,blende"
for _a in sys.argv[1:]:
    if re.match(r"^exif=[a-z,]*$", _a):
        EXIF = _a[5:]
kontakt = [time.time()]   # letzte Meldung der Oberflaeche
sicht = {"pfad": "/", "geholt": 0, "lebt": 0, "gezeigt": 0, "bis": 0}   # Seite im eingebauten Browser
RUHE = int(os.environ.get("RUHE", "600" if MAC else "120"))   # Safari am Mac bremst Seiten im Hintergrund
ADRESSE = "http://localhost:%d" % PORT


def eigener(pfad, daten=None):
    """Fragt ein schon laufendes omdphoto auf diesem Geraet."""
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, pfad), data=daten,
                                 headers={"X-Kamerabilder": "1"})
    with opener.open(req, timeout=3) as r:
        return json.loads(r.read())


aktuell = [None]   # laufender Server


def neuer_server():
    s = ThreadingHTTPServer(("127.0.0.1", PORT), Seite)
    aktuell[0] = s
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def zumachen(s):
    try:
        s.shutdown()
        s.server_close()
    except Exception:
        pass


def anzeigen():
    if "innen" in sys.argv[1:]:
        sicht["gezeigt"] = time.time()
        os.system("internalbrowser " + ADRESSE + sicht["pfad"])
    elif MAC:
        subprocess.run(["open", ADRESSE + sicht["pfad"]])


def beobachten(dauer=30):
    sicht.update(bis=time.time() + dauer, lebt=time.time())


def weiss():
    """a-Shell laedt beim Oeffnen eines Fensters verspaetet eine eigene leere Seite in denselben Browser und
    verdraengt damit manchmal omdphoto. Meldet sich die Oberflaeche nicht, wird sie noch einmal geoeffnet."""
    jetzt = time.time()
    if jetzt > sicht["bis"] or jetzt - sicht["gezeigt"] < 3:
        return False
    return sicht["geholt"] < sicht["gezeigt"] and sicht["lebt"] < jetzt - 3 or sicht["lebt"] < jetzt - 5


heimweg = [False]
STARTSEITE = "webapp://app-laden.github.io/omdphoto/"


def zur_startseite():
    """Beim Beenden die omdphoto-Startseite nach vorn holen und den Browser von a-Shell ausblenden.
    webapp:// ist nicht offiziell dokumentiert (oeffnet Web-Apps vom Home-Bildschirm). Klappt es auf dem
    iPhone nicht, geht es zum Home-Bildschirm; auf dem iPad schliesst "exit" ohnehin das Fenster."""
    ipad = "iPad" in os.uname().machine
    if not ipad:   # iPadOS lehnt webapp:// ab (am iPad M1 geprueft, 27.12.2026)
        os.system("openurl " + STARTSEITE)
        time.sleep(1.2)
    try:
        c = ctypes.CDLL(None)
        c.objc_getClass.restype = c.sel_registerName.restype = ctypes.c_void_p
        c.objc_getClass.argtypes = c.sel_registerName.argtypes = [ctypes.c_char_p]
        adresse = ctypes.cast(c.objc_msgSend, ctypes.c_void_p).value
        sel = lambda n: c.sel_registerName(n.encode())

        def ruf(obj, name, *args, typen=(), res=ctypes.c_void_p):
            return ctypes.CFUNCTYPE(res, ctypes.c_void_p, ctypes.c_void_p, *typen)(adresse)(obj, sel(name), *args)

        def im_hauptfaden(obj, name, arg=None):
            ruf(obj, "performSelectorOnMainThread:withObject:waitUntilDone:", sel(name), arg, False,
                typen=(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool), res=None)

        app = c.objc_getClass(b"UIApplication")
        app = app and ruf(app, "sharedApplication")
        vorn = app and ruf(app, "applicationState", res=ctypes.c_long) == 0
        if vorn and not ipad and ruf(app, "respondsToSelector:", sel("suspend"), typen=(ctypes.c_void_p,), res=ctypes.c_bool):
            im_hauptfaden(app, "suspend")
            time.sleep(0.7)
        name = ruf(c.objc_getClass(b"NSString"), "stringWithUTF8String:", b"hideWebView", typen=(ctypes.c_char_p,))
        nachricht = ruf(c.objc_getClass(b"NSNotification"), "notificationWithName:object:", name, None,
                        typen=(ctypes.c_void_p, ctypes.c_void_p))
        im_hauptfaden(ruf(c.objc_getClass(b"NSNotificationCenter"), "defaultCenter"), "postNotification:", nachricht)
        time.sleep(0.2)
    except (AttributeError, OSError):
        pass   # kein iPhone/iPad


def main():
    # Der Startlink haengt "exit" an: Endet dieses Programm, schliesst sich das a-Shell-Fenster.
    args = sys.argv[1:]
    if "geladen" in args:
        print("omdphoto %s ist in a-Shell mini vorhanden." % VERSION)
        print("Steht oben ein Fehler von curl, hat das Laden nicht geklappt.")
        print("Dieses Fenster schliesst sich gleich.")
        time.sleep(6)
        return
    if "ende" in args:
        try:
            eigener("/api/ende", b"{}")
            print("omdphoto wird beendet.")
            time.sleep(1)
        except Exception:
            print("omdphoto laeuft nicht mehr.")
        return
    # Auf dem iPhone reiht a-Shell weitere Starts hintereinander ein: veraltete ueberspringen.
    zeit = [int(a) for a in args if a.isdigit()]
    if zeit and time.time() - zeit[0] > (900 if "ordner" in args else 60):
        return
    if "ordner" in args:
        eigen = os.path.dirname(os.path.abspath(__file__))
        wurzel = ZIEL if "eigene" in args else os.getcwd()
        if "eigene" not in args and os.path.realpath(wurzel) in (os.path.realpath(eigen), os.path.realpath(os.path.dirname(eigen))):
            print("Es wurde kein Ordner gewaehlt.")
            time.sleep(3 if "letzter" not in args else 7)
            return
        if not os.path.isdir(wurzel):
            print("Es sind noch keine Bilder von der Kamera geladen.")
            time.sleep(7)
            return
        ordner.update(neuer_ordner(os.path.abspath(wurzel)))
        if "innen" in args and "eigene" not in args and "letzter" not in args:   # fuer "Zuletzt geoeffnet"
            os.system("deletemark omdphoto")
            os.system("bookmark omdphoto")
        os.chdir(eigen)   # nicht auf dem Laufwerk stehen bleiben, falls es verschwindet
    try:   # laeuft schon eines?
        alt = eigener("/api/status")
        if alt.get("laeuft") and alt.get("version") == VERSION:   # laufendes Herunterladen nicht stoeren
            print("omdphoto laedt gerade, Anzeige wird geoeffnet.")
            anzeigen()
            while True:
                time.sleep(2)
                eigener("/api/status")
        eigener("/api/ende", b"{}")   # sonst uebernimmt dieses Fenster, das alte schliesst sich
        time.sleep(1.5)
    except Exception:
        if "alt" in locals() and alt.get("laeuft") and alt.get("version") == VERSION:
            return
    for n in range(8):
        try:
            server = neuer_server()
            break
        except OSError as e:
            if n == 7:
                print("Start nicht moeglich: %s" % e)
                print("Bitte den Mac neu starten." if MAC else "Bitte a-Shell mini ganz schliessen und noch einmal starten.")
                time.sleep(0 if MAC else 15)
                return
            time.sleep(1)
    print("omdphoto %s laeuft: %s" % (VERSION, ADRESSE))
    print("Bilder landen in: " + ZIEL)
    print("Beenden: Knopf in der App oder Strg+C")
    fotos_lesen()
    einstellungen_lesen()
    if ordner["wurzel"]:
        threading.Thread(target=ordner_suchen, args=(ordner,), daemon=True).start()
    kontakt[0] = time.time()
    sicht["pfad"] = "/ordner" if ordner["wurzel"] else "/kamera" if "seite=kamera" in args else "/"
    gleich[0] = next((a for a in ("neu", "letzter") if "seite=" + a in args), None)
    beobachten()
    anzeigen()
    zuletzt = time.time()
    takt = 0
    try:
        while not ende.wait(0.2):
            if gleich[0] and sicht["lebt"] > sicht["geholt"] >= sicht["gezeigt"]:
                lage.update(phase="waehlt", text="", seit=time.time())
                auftraege.append(gleich[0])
                gleich[0] = None
            if auftraege:
                waehlen(auftraege.pop(0))
                kontakt[0] = zuletzt = time.time()
                beobachten()
            jetzt = time.time()
            takt += 1
            pause = jetzt - zuletzt > 5   # iOS hatte das Programm angehalten
            if pause:
                kontakt[0] = jetzt
                beobachten()
            if pause or takt % 25 == 0:
                try:
                    if eigener("/api/status").get("id") != job["id"]:
                        break   # ein neueres Fenster hat uebernommen
                except Exception:
                    zumachen(server)
                    try:
                        server = neuer_server()
                    except OSError:
                        jetzt = 0   # gleich noch einmal versuchen
            if "innen" in args and not ende.is_set() and weiss():
                anzeigen()
            if ("innen" in args or MAC) and not job["laeuft"] and time.time() - kontakt[0] > RUHE:
                print("Anzeige geschlossen.")
                break
            zuletzt = jetzt
        time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    job["abbruch"] = True
    sterne["lauf"] += 1
    zumachen(server)
    if heimweg[0] and "innen" in args:
        zur_startseite()
    print("Beendet.")


if __name__ == "__main__":
    main()
