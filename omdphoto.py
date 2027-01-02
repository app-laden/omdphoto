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

VERSION = "0.35.0"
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


class Leitung:
    """Hoechstens 2 Anfragen gleichzeitig an die Kamera. Das grosse Bild (eilig.an) kommt vor allem anderen dran."""
    def __init__(self, plaetze):
        self.frei, self.wartend, self.c = plaetze, 0, threading.Condition()

    def __enter__(self):
        vor = getattr(eilig, "an", False)
        with self.c:
            self.wartend += vor
            try:
                while not self.frei or self.wartend and not vor:
                    self.c.wait()
                self.frei -= 1
            finally:
                self.wartend -= vor
                self.c.notify_all()

    def __exit__(self, *a):
        with self.c:
            self.frei += 1
            self.c.notify_all()


eilig = threading.local()
leitung = Leitung(2)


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
    eilig.an = art != "klein"
    try:
        return vorschau_holen(art, pfad)
    finally:
        eilig.an = False


def vorschau_holen(art, pfad):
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
            daten = holen(weg, 20) if art == "klein" else holen(weg, 8, 1)   # beim grossen Bild fragt die Oberflaeche selbst noch einmal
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
FOTOS_LISTE = os.path.join(EIGEN if MAC else ZIEL, ".in_fotos.json")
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


FOTOS_MAC = """on run argv
set l to {}
repeat with p in argv
set end of l to (POSIX file (contents of p)) as alias
end repeat
with timeout of 1800 seconds
tell application id "com.apple.Photos" to set r to import l skip check duplicates true
end timeout
return (count of r) as text
end run"""


def fotos_mac(auswahl, nochmal, weg):
    """Mac: geladene Dateien an die Fotos-App geben. Sie bleiben im Zielordner, denn Fotos kann so eingestellt
    sein, dass es nur auf sie verweist. Nur die in weg (Kamerapfade) kommen danach in den Papierkorb. RAW und JPEG gleichen Namens zusammen, damit Fotos ein Paar daraus macht."""
    paare = OrderedDict()
    for b in auswahl:
        da, p = vorhanden(b)
        if da and (nochmal or not b.get("fotos")):
            paare.setdefault(os.path.splitext(p)[0], []).append((b, p))
        elif b.get("fotos"):
            job["fertig"].append(b["path"])
    rest, n = list(paare.values()), 0
    while rest:
        if job["abbruch"]:
            raise Abbruch()
        teil = []
        while rest and (not teil or sum(map(len, teil)) + len(rest[0]) <= 20):
            teil.append(rest.pop(0))
        dateien = [x for t in teil for x in t]
        n += len(dateien)
        job.update(nr=n, name="Übergabe an die Fotos-App")
        a = subprocess.run(["osascript", "-e", FOTOS_MAC] + [p for _, p in dateien], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if a.returncode:
            t = a.stderr.decode("utf-8", "replace")
            raise FotosMacFehler("Die Fotos-App darf nicht gesteuert werden. Bitte in den Systemeinstellungen unter Datenschutz & Sicherheit → Automation bei „omdphoto Kamera“ die App „Fotos“ einschalten."
                                 if "-1743" in t else "Die Fotos-App hat die Bilder nicht angenommen (%s)." % t.strip()[-160:])
        zahl = a.stdout.decode().strip()
        if not zahl.isdigit() or int(zahl) < len(teil):
            job["fehler"].append("Die Fotos-App hat nur %s von %d Bildern übernommen" % (zahl or "0", len(teil)))
            continue
        for b, _ in dateien:
            b["fotos"] = True
            job["fertig"].append(b["path"])
            fotos_merken(b)
        alt = [(b, p) for b, p in dateien if b["path"] in weg]
        if alt:
            with schreib_sperre:
                papierkorb([p for _, p in alt])
            for b, p in alt:
                if not os.path.exists(p):
                    b["da"] = False
                    if b["path"] in job["behalten"]:
                        job["behalten"].remove(b["path"])
            for d in {os.path.dirname(p) for _, p in alt}:
                while d.startswith(ZIEL + os.sep):   # nur leere Unterordner
                    try:
                        os.rmdir(d)
                    except OSError:
                        break
                    d = os.path.dirname(d)


class FotosMacFehler(Exception):
    pass


# ---------- Herunterladen ----------
job = {"laeuft": False, "warten": False, "gesamt": 0, "bytes": 0, "nr": 0, "anzahl": 0, "name": "",
       "fertig": [], "behalten": [], "fehler": [], "abbruch": False, "sekunden": 0, "pausen": [], "version": VERSION, "id": "%d" % time.time_ns()}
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


def exif_datei(pfad):
    """Wie exif_angaben, aber fuer jede Datei auf der Platte. Fuji und Canon CR3 legen die Angaben anders ab."""
    with open(pfad, "rb") as f:
        kopf = f.read(131072)
        if kopf[:15] == b"FUJIFILMCCD-RAW":
            f.seek(struct.unpack(">I", kopf[84:88])[0])
            kopf = f.read(131072)
        elif kopf[4:11] == b"ftypcrx":
            kopf += f.read(917504)
            r = exif_angaben(b"\xff\xd8")
            for art in (b"CMT1", b"CMT2"):
                i = kopf.find(art)
                if i > 4:
                    for k, w in exif_angaben(kopf[i + 4:i - 4 + struct.unpack(">I", kopf[i - 4:i])[0]]).items():
                        r[k] = r[k] or w
            return r
    return exif_angaben(kopf)


def exif_kamera(b):
    if "exif" not in b and "datei" in b:   # aus einem Verzeichnis
        b["exif"] = exif_datei(b["datei"]) if b["art"] != "film" else exif_angaben(b"\xff\xd8")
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
            a = exif_datei(p)
            if e["dto"] and all(e[k] == a[k] for k in ("dto", "sub", "model")):
                return p
    return None


def teil_gut(t):
    """Namen kommen von der Oberflaeche: nichts darf aus dem Zielordner hinausfuehren."""
    return isinstance(t, str) and 0 < len(t) <= 210 and not t.startswith(".") and not re.search(r"[/\\:\x00-\x1f]", t)


def planen(einheiten, quelle=bilder):
    """Legt fuer jedes Kamerabild die Zieldatei fest (b["plan"]). Die Namen selbst kommen aus den Regeln von
    FotoDownload im Browser; hier wird nur gegen den Zielordner geprueft: _2, _3 ... bei Namensgleichheit,
    RAW und JPEG behalten denselben Namen, schon Vorhandenes wird erkannt."""
    vergeben, inhalt, gefunden, schon = set(), {}, [], 0
    for u in einheiten:
        if job["abbruch"]:
            raise Abbruch()
        ordner, basis = u["ordner"], u["base"]
        teile = [(quelle[p], x) for p, x in u["teile"] if p in quelle]
        if len(ordner) > 10 or not all(map(teil_gut, ordner + [basis] + [x for _, x in teile])):
            raise PlatteFehler("Name nicht erlaubt: %s" % basis)
        wo = os.path.join(ZIEL, *ordner)
        rest = []
        for b, x in teile:
            if b.get("um"):
                rest.append((b, x))
                continue
            if vorhanden(b)[0]:
                schon += "datei" in b
                continue
            p = gleiches_bild(b, wo, inhalt)
            if p:
                gefunden.append((b, p))
            else:
                rest.append((b, x))
        if not rest:
            continue
        namen = [basis] + ["%s_%d" % (basis, n) for n in range(2, 1000)]
        if u.get("paar") and not rest[0][0].get("um"):   # Partner (RAW oder JPEG) liegt schon da: dessen Nummer uebernehmen
            stamm = rest[0][0]["path"].rsplit(".", 1)[0]
            for b in list(quelle.values()):
                rel = geladen.get(bild_schluessel(b)) if b["path"].rsplit(".", 1)[0] == stamm else None
                n = os.path.splitext(os.path.basename(rel))[0] if rel and os.path.dirname(os.path.join(ZIEL, rel)) == wo else ""
                if n in namen:
                    namen = [n] + namen
        for n in namen:
            ziele = [(b, os.path.join(wo, n + "." + x)) for b, x in rest]
            if not any(z.lower() in vergeben or os.path.exists(z) and not (b.get("um") and os.path.samefile(z, b["datei"])) for b, z in ziele):
                break
        else:
            raise PlatteFehler("kein freier Name fuer %s" % basis)
        for b, z in ziele:
            b["plan"] = z
            vergeben.add(z.lower())
    geladen_merken(gefunden)
    job["schon"] = len(gefunden) + schon


umbenannt = []   # (alter Pfad, neuer Pfad, Groesse) des laufenden Auftrags


def benenne_um(b):
    """Im Zielordner selbst: Datei umbenennen und einsortieren, nichts kopieren und nie etwas ueberschreiben."""
    alt, neu = b["datei"], b.pop("plan", None)
    if not neu:
        raise KameraFehler("kein Name")
    if os.path.realpath(alt) == os.path.realpath(neu) and os.path.basename(alt) == os.path.basename(neu):
        job["schon"] += 1
        return
    try:
        if os.path.exists(neu) and not os.path.samefile(alt, neu):
            raise KameraFehler("Name ist schon vergeben")
        os.makedirs(os.path.dirname(neu), exist_ok=True)
        os.rename(alt, neu)
    except OSError as e:
        raise KameraFehler("lässt sich nicht umbenennen (%s)" % (e.strerror or e))
    umbenannt.append((alt, neu, b))


def namen_nachziehen():
    """Merklisten, Sterne und Markierungen zeigen danach auf die neuen Namen; leere Ordner verschwinden."""
    fertig, umbenannt[:] = list(umbenannt), []
    if not fertig:
        return
    ziel = os.path.realpath(ZIEL)
    bekannt = {v: k for k, v in geladen.items()}
    paare = []
    for a, n, b in fertig:
        r = os.path.normpath(os.path.relpath(os.path.realpath(os.path.dirname(a)), ziel) + "/" + os.path.basename(a))
        if r in bekannt:
            geladen[bekannt[r]] = os.path.relpath(n, ZIEL)
        else:
            paare.append((b, n))
        if r in geaendert:
            geaendert[os.path.relpath(n, ZIEL)] = geaendert.pop(r)
    for b, n in paare:
        geladen[bild_schluessel(b)] = os.path.relpath(n, ZIEL)
    json_schreiben(GELADEN, geladen)
    json_schreiben(GEAENDERT, geaendert)
    try:
        with open(STERNE_DATEI, encoding="utf-8") as f:
            sterne_alt = json.load(f)
    except (OSError, ValueError):
        sterne_alt = {}
    m = marken_lesen()
    vorn = os.path.basename(ordner["wurzel"].rstrip("/")) or "Ordner"
    for a, n, b in fertig:
        g = "|%d" % b["size"]
        if os.path.basename(a) + g in sterne_alt:
            sterne_alt[os.path.basename(n) + g] = sterne_alt.pop(os.path.basename(a) + g)
        k = marken_schluessel(b["path"])
        if k in m:
            w = m.pop(k)
            im = os.path.relpath(os.path.realpath(n), os.path.realpath(ordner["wurzel"]))
            if not im.startswith(".."):
                m[marken_schluessel(vorn + "/" + im)] = w
    json_schreiben(STERNE_DATEI, sterne_alt)
    json_schreiben(MARKEN_DATEI, m)
    for d in {os.path.dirname(a) for a, _, _ in fertig}:
        while os.path.realpath(d).startswith(ziel + "/"):
            try:
                os.rmdir(d)   # geht nur, wenn der Ordner leer ist
            except OSError:
                break
            d = os.path.dirname(d)


def json_schreiben(datei, inhalt):
    with open(datei + ".neu", "w", encoding="utf-8") as f:
        json.dump(inhalt, f, ensure_ascii=False)
    os.replace(datei + ".neu", datei)


def original_namen():
    """Fuer Bilder im Zielordner, die schon umbenannt sind: Pfad im Verzeichnis -> Name von der Kamera."""
    wurzel, ziel = os.path.realpath(ordner["wurzel"]), os.path.realpath(ZIEL)
    vorn = os.path.basename(ordner["wurzel"].rstrip("/")) or "Ordner"
    r = {}
    for k, v in geladen.items():
        im = os.path.relpath(os.path.join(ziel, v), wurzel)
        if not im.startswith("..") and os.path.basename(v) != k.split("|")[0]:
            r[vorn + "/" + im] = k.split("|")[0]
    return r


def lade_datei(b, vorher, ersetzen=False):
    if b.get("um"):
        benenne_um(b)
        job["bytes"] = vorher + b["size"]
        return
    schon, ziel = vorhanden(b)
    plan = b.pop("plan", None)
    if plan and not schon:
        ziel = plan
    if schon and not ersetzen:
        job["bytes"] = vorher + b["size"]
        return
    if "datei" in b:
        return kopiere_datei(b, ziel, vorher)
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
    zuletzt, grund = time.time(), "die Kamera schickte nichts"

    def pause(warum):   # fuer die Meldung am Ende: wo hing es?
        nonlocal zuletzt
        if time.time() - zuletzt > 3:
            job["pausen"].append([round(time.time() - zuletzt), warum])
        zuletzt = time.time()

    def platz_frei(seit):
        if time.time() - seit > 3:
            pause("andere Anfragen an die Kamera hatten Vorrang")

    try:
        with f:
            while True:
                da = f.tell()
                try:
                    an = time.time()
                    with leitung, oeffnen(platz_frei(an) or b["path"], 6, {"Range": "bytes=%d-" % da} if da else None) as r:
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
                            pause(grund)
                            grund = "die Kamera schickte nichts"
                            try:
                                f.write(stueck)
                            except OSError as e:
                                raise PlatteFehler(str(e))
                            pause("das Speichern im Zielordner dauerte")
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
                warte(0.5)
                while True:
                    try:
                        kamera_modell()
                        try:
                            holen("/switch_cammode.cgi?mode=play", 5, 1)
                        except KameraFehler:
                            pass
                        break
                    except KeineKamera:
                        grund = "die Kamera war nicht erreichbar"
                        warte(1)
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


def kopiere_datei(b, ziel, vorher):
    """Aus einem Verzeichnis (z. B. SD-Karte) in den Zielordner; das Original wird nur gelesen."""
    teil = ziel + ".teil"
    try:
        try:
            quelle = open(b["datei"], "rb")
        except OSError:
            raise KameraFehler("nicht lesbar")
        with quelle:
            try:
                os.makedirs(os.path.dirname(ziel), exist_ok=True)
                f = open(teil, "wb")
            except OSError as e:
                raise PlatteFehler(str(e))
            with f:
                da = 0
                while True:
                    if job["abbruch"]:
                        raise Abbruch()
                    try:
                        stueck = quelle.read(1048576)
                    except OSError:
                        raise KameraFehler("nicht lesbar")
                    if not stueck:
                        break
                    try:
                        f.write(stueck)
                    except OSError as e:
                        raise PlatteFehler(str(e))
                    da += len(stueck)
                    job["bytes"] = vorher + da
        if da != b["size"]:
            raise KameraFehler("hat sich inzwischen geändert")
        try:
            st = os.stat(b["datei"])
            os.utime(teil, (st.st_atime, st.st_mtime))
        except OSError:
            pass
        try:
            os.replace(teil, ziel)
        except OSError as e:
            raise PlatteFehler(str(e))
    finally:
        try:
            os.remove(teil)
        except OSError:
            pass
    geladen_merken([(b, ziel)])
    if b.get("sterne") is not None:   # Sterne, die bisher nur in der App stehen, kommen in die Kopie
        try:
            with schreib_sperre:
                sterne_schreiben(ziel, b["sterne"])
        except (SterneFehler, OSError):
            pass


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


laufend = [()]   # Auftrag in Arbeit


def umbenennt():
    return any(b.get("um") for b in laufend[0])


def arbeiter(auswahl, ziel, ersetzen, einheiten=(), quelle=bilder, behalten=True):
    vorher, weg = 0, set()
    wach = None
    start = time.time()
    try:
        mac_fotos = MAC and ziel == "fotos"
        if MAC:   # waehrend des Ladens nicht in den Ruhezustand
            try:
                wach = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            except OSError:
                pass
        app = fotos_start() if ziel == "fotos" and not MAC else None
        if not app and einheiten:
            planen(einheiten, quelle)
        for i, b in enumerate(auswahl):
            job.update(nr=i + 1, name=b["name"], warten=False)
            try:
                if app and (ersetzen or not b["fotos"]):
                    in_fotos(b, vorher, app)
                elif not app:
                    if mac_fotos and not behalten and not vorhanden(b)[0]:   # lag vorher nicht im Zielordner
                        weg.add(b["path"])
                    lade_datei(b, vorher, ersetzen and not mac_fotos)
                    b["da"] = True
                job["behalten" if mac_fotos else "fertig"].append(b["path"])
            except KameraFehler as e:
                job["fehler"].append("%s: %s" % (b["name"], e))
            vorher += b["size"]
            job["bytes"] = vorher
        if mac_fotos:
            job["warten"] = False
            fotos_mac(auswahl, ersetzen, weg)
    except FotosMacFehler as e:
        job["fehler"].append("%s Die Bilder liegen im Zielordner." % e)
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
        try:
            namen_nachziehen()
        except OSError as e:
            job["fehler"].append("Merkliste nicht gespeichert: %s" % e)
        if any(b.get("um") for b in auswahl) and ordner["wurzel"]:
            w = ordner["wurzel"] if os.path.isdir(ordner["wurzel"]) else ZIEL
            ordner_oeffnen(w, ordner["basis"] if unter(w, ordner["basis"]) else None)   # Pfade haben sich geaendert
        if wach:
            wach.terminate()
            wach.wait()
        job["sekunden"] = round(time.time() - start, 1)
        job.update(laeuft=False, warten=False)


def starte(auswahl, ziel, ersetzen, einheiten=(), quelle=bilder, behalten=True):
    with job_sperre:
        if job["laeuft"] or not auswahl:
            return False
        job.update(laeuft=True, warten=False, abbruch=False, ziel=ziel, gesamt=sum(b["size"] for b in auswahl), bytes=0,
                   nr=0, anzahl=len(auswahl), name="", fertig=[], behalten=[], fehler=[], sekunden=0, schon=0, pausen=[])
    laufend[0] = auswahl
    threading.Thread(target=arbeiter, args=(auswahl, ziel, ersetzen, einheiten, quelle, behalten), daemon=True).start()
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
.zk{font-size:18px;min-width:36px}@media(max-width:999px){.zk{display:none}}
#gtext{position:absolute;z-index:3;left:50%;bottom:calc(120px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#000b;border-radius:10px;padding:8px 14px;font-size:14px;white-space:nowrap}
#gtext:empty{display:none}
#gart{position:absolute;left:calc(14px + env(safe-area-inset-left));bottom:calc(66px + env(safe-area-inset-bottom));z-index:2;padding:2px;background:#0009;transition:opacity .15s}#gart button{min-height:36px;padding:0 12px;font-size:14px}#gross.pur #gart{opacity:0;pointer-events:none}
#gexif{position:absolute;z-index:3;top:calc(68px + env(safe-area-inset-top));left:14px;background:#000b;border-radius:12px;padding:10px 14px;font-size:14px;max-width:calc(100% - 28px);pointer-events:none;color:#fff}#gexif div{display:flex;justify-content:space-between;gap:18px}#gexif span{color:#b9c1cd}#gexif b{font-weight:600;text-align:right}#gx[aria-pressed=true]{background:var(--ak);color:#14161a;font-weight:700}
.sicon{display:grid;place-items:center;flex:none}.sicon svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linejoin:round;display:block}.sicon:disabled{opacity:.35;cursor:default}#szu,#gstap[aria-pressed=true],#gser2[aria-pressed=true]{background:var(--ak);color:#14161a;font-weight:700}.gk{display:flex;gap:8px}#szahl{font:inherit;font-size:15px;color:var(--tx);background:var(--fl);border:0;border-radius:10px;min-height:44px;padding:0 8px}#svor:disabled,#snach:disabled{opacity:.35}#serie .kn{white-space:nowrap}
.k{scroll-margin:var(--ko,110px) 0 110px}.k.hier{outline:3px solid #fff;outline-offset:1px}
.k.stapel{margin:7px 7px 0 0;overflow:visible;box-shadow:3px -3px 0 -1px var(--bg),3px -3px 0 0 #59636f,6px -6px 0 -1px var(--bg),6px -6px 0 0 #454e59}.k.stapel>.b{border-radius:8px 8px 0 0}.k.stapel .u span:first-child{color:var(--tx);font-weight:600}
#gw.an{background:var(--ak);color:#14161a;font-weight:700}
.t{position:absolute;bottom:38px;left:8px;background:#000b;color:#ffd34d;font-size:13px;border-radius:6px;padding:1px 7px}
#akt{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;min-height:44px;color:var(--ls);font-size:14px}
#akti{flex:1;min-width:0}#sort{font:inherit;font-size:15px;color:var(--tx);background:var(--fl);border:0;border-radius:10px;min-height:44px;padding:0 10px}#sort:focus-visible{outline:2px solid var(--ak);outline-offset:2px}
header #akt{flex:1 1 560px;margin-top:0}
@media(max-width:480px){#akt{flex-wrap:wrap}#akti{flex:1 0 100%}#sort{flex:1 1 200px;min-width:0}#gross .kn{white-space:nowrap}}
#frage{position:fixed;inset:0;z-index:20;background:var(--bg);display:grid;place-items:center;padding:24px;overflow:auto}
#frage>div{width:100%;max-width:420px}#frage h2{font-size:24px;margin:0 0 8px}#frage p{color:var(--ls);margin:0 0 20px}
#frage button{display:block;width:100%;min-height:60px;margin-top:12px;border-radius:14px;background:var(--fl);font-size:18px;font-weight:600}
#frage .haupt{background:var(--ak);color:#14161a}
@media(max-width:480px){h1{font-size:16px}header{gap:8px 6px}header .kn{padding:0 9px;font-size:15px}header h1{order:-1;flex:1 0 100%}.seg button{padding:0 9px;font-size:15px}.tag h2{font-size:15px}#gross .kn{padding:0 11px;font-size:15px}}

#dlg{position:fixed;inset:0;z-index:15;background:#000a;display:grid;place-items:center;padding:16px;overflow:auto}
#dlg>div{width:100%;max-width:460px;background:var(--fl);border-radius:18px;padding:20px}
#dlg h2{font-size:21px;margin:0 0 12px}#dlg fieldset{border:0;margin:0 0 16px;padding:0}#dlg legend{color:var(--ls);font-size:14px;padding:0 0 6px}
#dlg label{display:flex;align-items:center;gap:12px;min-height:48px;padding:6px 12px;border-radius:10px;cursor:pointer}
#dlg label:has(:checked){background:var(--li)}#dlg input{width:20px;height:20px;accent-color:var(--ak);flex:none}
#dlg small{display:block;color:var(--ls);font-size:13px}#dnote{color:var(--ls);font-size:14px;margin:0 0 14px}
#dlg .z{display:flex;gap:10px}#dlg .z button{flex:1;min-height:50px;border-radius:12px;background:var(--li);font-weight:600}
#dn{margin:4px 12px 0;font-size:14px;color:var(--ls);overflow-wrap:anywhere}#dn b{color:var(--tx);font-weight:600}#dna,#dzw{min-height:44px;color:var(--ak);font-weight:600}
/*NDCSS-ANFANG*/.nurmac{display:none}#nd{position:fixed;inset:0;z-index:16;background:var(--bg);overflow:auto;padding:calc(14px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom))}#nd>div{max-width:520px;margin:0 auto}
#nd h1{white-space:normal;font-size:21px;margin:0 0 12px}#nd .card{background:var(--fl);border-radius:14px;padding:14px;margin:0 0 12px}#nd .cardHead{display:flex;align-items:center;gap:10px;margin:0 0 10px}#nd .cardHead h2{font-size:17px;margin:0}#nd .cardHead .sub{margin-left:auto;color:var(--ls);font-size:13px}#nd .ic{color:var(--ak);display:flex}
#nd svg.i{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}#nd select,#nd textarea,#nd input[type=text],#nd input[type=number]{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--li);border-radius:10px;padding:10px;width:100%;min-height:44px}
#nd textarea{display:block;resize:none;overflow:hidden;overflow-wrap:anywhere;font:15px/1.45 ui-monospace,Menlo,monospace}#nd input[type=number]{width:74px;text-align:center}#nd .stack{display:flex;flex-direction:column;gap:8px}
#nd .tokens{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 4px}#nd .tokens button{min-height:38px;padding:0 12px;border-radius:19px;background:var(--li);font-size:14px}#nd .tokens button::before{content:"+ ";color:var(--ak);font-weight:700}
#nd .hint,#nd .lbl{color:var(--ls);font-size:13px}#nd .lbl{margin-bottom:4px}#nd .fmtRow,#nd .counter{display:flex;align-items:center;gap:10px;margin-top:10px;color:var(--ls);font-size:14px}#nd .fmtRow>span{width:58px;flex:none}#nd .seg2{display:flex;flex:1;background:var(--bg);border-radius:10px;padding:3px}#nd .seg2 button{flex:1;min-height:38px;border-radius:8px;font:13px ui-monospace,Menlo,monospace;color:var(--ls)}#nd .seg2 button.on{background:var(--ak);color:#14161a;font-weight:700}
#nd label{display:flex;align-items:center;gap:12px;min-height:46px}#nd label input{width:20px;height:20px;accent-color:var(--ak);flex:none}#nbsp{overflow-wrap:anywhere;font-weight:600}#nd .z{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}#nd .z input{flex:1 0 100%}#nd .z button{flex:1}#nd .z .kn{background:var(--li)}#nd .z .kn:disabled{opacity:.45}#nfertig{width:100%;min-height:52px;border-radius:12px;background:var(--ak);color:#14161a;font-weight:700}@media (hover:hover) and (pointer:fine){#nd h1{font-size:17px}#nd .cardHead h2{font-size:14px}#nd .cardHead .sub,#nd .hint,#nd .lbl{font-size:12px}#nd svg.i{width:17px;height:17px}#nd button{min-height:36px}#nd select,#nd textarea,#nd input[type=text],#nd input[type=number]{min-height:36px;padding:7px 9px}#nd textarea{font-size:13px}
#nd .tokens button{min-height:28px;font-size:12px;padding:0 10px}#nd .fmtRow,#nd .counter{font-size:12.5px}#nd .seg2 button{min-height:28px;font-size:12px}#nd label{min-height:36px}#nd label input{width:16px;height:16px}#nfertig{min-height:40px}}/*NDCSS-ENDE*/
#dlg #dja{flex:2;background:var(--ak);color:#14161a}#dlg #dja:disabled{background:var(--li);color:var(--ls)}
@media (hover:hover) and (pointer:fine){body{font-size:14px}h1{font-size:15px}header{padding:8px 14px;gap:8px}.kn{min-height:34px;padding:0 12px}.seg button{min-height:28px;padding:0 11px}.tag{margin:14px 0 6px}.tag h2{font-size:14.5px}.tag button{min-height:28px;font-size:13px}.w{width:40px;height:40px}.w i{width:22px;height:22px;font-size:13px;line-height:18px}
.m{font-size:11px}.u{font-size:12px;padding:5px 8px}.t{font-size:12px;bottom:32px}footer{padding:9px 14px}#info,#akt,#gname,#gtext,#gexif{font-size:12.5px}#los{min-height:36px;padding:0 16px;border-radius:10px}#akt{min-height:34px;margin-top:6px}header #akt{margin-top:0}#sort{font-size:13px;min-height:34px;padding:0 8px}
#gross .o,#gross .n{padding:8px 14px}#gart{bottom:54px}#gart button{min-height:26px;font-size:12.5px}#gtext{bottom:96px}#gexif{top:58px;padding:8px 12px}#frage h2{font-size:19px}#frage button{min-height:46px;font-size:15px}
#dlg h2{font-size:17px}#dlg legend,#dnote,#dn{font-size:12.5px}#dlg label{min-height:40px}#dlg input{width:16px;height:16px}#dlg small{font-size:12px}#dlg .z button{min-height:38px;border-radius:10px}#dna,#dzw{min-height:32px}}
</style></head><body>
<header><button class="kn" id="ende">✕ Schließen</button><h1 id="titel">omdphoto</h1><button class="kn" id="neu">Neu einlesen</button><button class="kn" id="geinst" aria-label="Einstellungen">⚙︎</button>
<div class="seg" id="fsicht"><button data-v="alle">Alle</button><button data-v="markiert">Markiert</button><button data-v="stern">Sterne</button></div>
<div class="seg" id="fart"><button data-v="markiert">Wie markiert</button><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button><button data-v="alles">Alles</button></div></header>
<div id="meld" role="status"></div><main><div id="akt" hidden><span id="akti"></span><select id="sort" aria-label="Sortieren"><option value="zeit-ab">Aufnahme: neueste zuerst</option><option value="zeit-auf">Aufnahme: älteste zuerst</option><option value="name-auf">Name: aufsteigend</option><option value="name-ab">Name: absteigend</option></select><button class="kn sicon" id="gser" disabled aria-label="Serienbildansicht"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><button class="kn" id="gstap" hidden title="Serien in der Übersicht als Stapel zeigen">Stapel</button><button class="kn" id="alle">Alle auswählen</button></div><div id="raster"></div></main>
<footer><div id="info"></div><button id="los" disabled>Laden</button></footer>
<div id="serie" role="region" aria-label="Serienbildansicht" hidden><div class="sob"><button class="kn sicon" id="szu" aria-label="Serienbildansicht beenden" title="Zurück zur normalen Ansicht (Taste S)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><select id="szahl" aria-label="Bilder auf dem Bildschirm" title="So viele Bilder passen ohne Scrollen auf den Bildschirm"></select><button class="kn" id="svor" aria-label="Vorige Serie">‹</button><div id="sname" role="status"></div><button class="kn" id="snach" aria-label="Nächste Serie">›</button><button class="kn" id="salle">Alle auswählen</button></div><div id="sm"></div></div>
<div id="gross" hidden><div id="gbild"><img id="gimg" alt=""></div><div id="gtext" role="status"></div><div id="gexif" hidden></div><div id="gart" class="seg" hidden><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button></div>
<div class="o"><button class="kn" id="gzu">Schließen</button><div id="gname"></div><span class="gk"><button class="kn sicon" id="gser2" disabled aria-label="Serienbildansicht"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><button class="kn" id="gw">Auswählen</button></span></div>
<div class="n"><button class="kn" id="gv">‹ Zurück</button><button class="kn zk" id="gminus" aria-label="Kleiner" title="Kleiner, in Schritten von 10 % (Taste −)">−</button><button class="kn" id="g1" title="Echte Pixel oder ganzes Bild (Taste Z)">1:1</button><button class="kn zk" id="gplus" aria-label="Größer" title="Größer, in Schritten von 10 % (Taste +)">+</button><button class="kn" id="gx" aria-pressed="false">EXIF</button><button class="kn" id="gn">Weiter ›</button></div></div>
<div id="frage"><div><h2 id="fh">Kamera wird gesucht …</h2><p id="fp"></p><div id="fk" hidden>
<button class="haupt" data-v="markiert"></button><button data-v="stern">Bilder mit Sternen</button><button data-v="alle"></button></div><button id="fende">✕ Schließen</button></div></div>
<div id="dlg" hidden role="dialog" aria-modal="true" aria-labelledby="dt"><div><h2 id="dt">Herunterladen</h2><fieldset><legend>Welche Bilder?</legend><div id="dq"></div></fieldset>
<fieldset id="dz"><legend>Wohin?</legend><label><input type="radio" name="dz" value="ordner"><span>Ordner<small id="dzo">Dateien-App → a-Shell mini → Kamerabilder</small></span></label><label><input type="radio" name="dz" value="fotos"><span>Fotos-App<small id="dfo">Direkt in deine Mediathek</small></span></label><label id="dbl" hidden><input type="checkbox" id="dbe" checked><span>Dateien zusätzlich im Zielordner behalten<small>Ohne Haken kommen sie nach der Übergabe in den Papierkorb. Dafür muss in Fotos unter Einstellungen → Allgemein „Objekte in die Fotos-Mediathek kopieren“ eingeschaltet sein.</small></span></label><div id="dn">So wird gespeichert, zum Beispiel: <b id="dnb"></b><br><button id="dna" type="button">Ordner und Namen ändern …</button></div><div class="nurmac" style="margin:0 12px"><button id="dzw" type="button">Anderen Zielordner wählen …</button> <span id="dzm" role="status"></span></div></fieldset>
<fieldset id="da" hidden><legend id="dal"></legend><label><input type="radio" name="da" value="nein"><span>Überspringen</span></label><label><input type="radio" name="da" value="ja"><span id="dat"></span></label></fieldset>
<p id="dnote"></p><div class="z"><button id="dnein">Abbrechen</button><button id="dja">Laden</button></div></div></div>
<!--ND-ANFANG--><div id="nd" hidden role="dialog" aria-modal="true" aria-labelledby="ndt"><div><h1 id="ndt">Ordner und Dateinamen</h1>
<section class="card nurmac"><div class="cardHead"><h2>Zielordner</h2></div><div id="zwo" style="overflow-wrap:anywhere"></div><div class="z"><button class="kn" id="zwahl">Anderen Ordner wählen …</button></div><p id="zmeld" role="status" style="margin:6px 0 0"></p></section>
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
<button id="nfertig">Fertig</button></div></div><!--ND-ENDE-->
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
let ZIELTEXT=__ZIEL__;if(ZIELTEXT.startsWith('im '))document.getElementById('dzo').textContent=ZIELTEXT.slice(11,-1);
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
  const zeiger = zahl(a.get(0x8769)), x = zeiger ? ifd(t + zeiger, t, le) : a.has(0x829A) || a.has(0x9003) ? a : new Map();
  r.kamera = wort(a.get(0x110)); r.dreh = zahl(a.get(0x112));
  const st = a.get(0x4746); if (st && st.typ === 3 && st.o + 2 <= n) { r.sterne = zahl(st); r.sterneOrt = st.o; r.le = le; } r.f = zahl(x.get(0x829D)); r.t = zahl(x.get(0x829A)); r.mm = zahl(x.get(0x920A)); r.iso = zahl(x.get(0x8827));
  r.wann = wort(x.get(0x9003)) || wort(a.get(0x132)); r.objektiv = wort(x.get(0xA434));
  const mk = x.get(0x927C);
  r.sub = wort(x.get(0x9291));
  if (mk) {   // Herstellerangaben von Olympus / OM System: Objektivname und Serienaufnahme
    const kopf = txt(mk.o, 10), weit = kopf === 'OM SYSTEM' ? 16 : kopf === 'OLYMPUS' ? 12 : 0;
    if (weit && mk.o + weit < n) {
      const ml = v.getUint16(mk.o + weit - 4) === 0x4949, m = ifd(mk.o + weit, mk.o, ml), q = m.get(0x2010), c = m.get(0x2020), unter = e => ifd(e.typ === 7 ? e.o : mk.o + zahl(e), mk.o, ml);
      if (c) { const d = unter(c).get(0x600); if (d && d.typ === 3 && d.l >= 2 && d.o + 2 * d.l <= n) r.reihe = [v.getUint16(d.o, ml), v.getUint16(d.o + 2, ml), d.l > 2 ? v.getUint16(d.o + 4, ml) : 0];
        const s = unter(c).get(0x804); if (s && s.typ === 4 && s.l === 2 && s.o + 8 <= n) r.verrechnet = [5, 6, 8, 9, 11].includes(v.getUint32(s.o, ml)); }   // HDR, High Res, Focus Stacking: fertiges Bild aus mehreren   // reihe: [0 = Einzelbild, 1 = Serie, mehr = Bracketing; Nummer in der Serie; Art des Bracketings]
      if (q && !r.objektiv) r.objektiv = wort(unter(q).get(0x203));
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

// ---- Serienbilder: gemeinsam fuer Verzeichnis und Kamera ----
// Liegen laut Dateinummer mehr Aufnahmen zwischen zwei Bildern als laut Seriennummer, sind es Reste zweier Serien
function serieDazwischen(a, b) { const q = n => n.match(/(?:^|[_\- ])([A-Z_][A-Z0-9]{3})(\d{4})$/i), x = q(a.name), y = q(b.name); return !!x && !!y && x[1] === y[1] && y[2] - x[2] > b.reihe[1] - a.reihe[1]; }
function serieName(r) {
  if (!r || r[0] < 2) return 'Serie';
  if (r[0] === 5) return r[2] & 64 ? 'Fokus-Reihe' : r[2] & 33 ? 'Belichtungsreihe' : r[2] & 2 ? 'Weißabgleich-Reihe' : r[2] & 4 ? 'Blitz-Reihe' : r[2] & 16 ? 'ISO-Reihe' : 'Aufnahmereihe';
  return r[0] === 2 ? 'Belichtungsreihe' : 'Aufnahmereihe';
}
// l: [{g, ordner, name, ms, fein, kam, reihe, fertig}] -> [{l: [g ...], name}]. Ohne Angaben der Kamera: ab 3 Bildern mit hoechstens 0,5 s Abstand.
function serienTeilen(l) {
  const ordnung = new Intl.Collator('de', {numeric: true}), sek = x => Math.floor(x.ms / 1000), aus = []; let s = [];
  l = l.filter(x => !x.fertig).sort((a, b) => a.ordner < b.ordner ? -1 : a.ordner > b.ordner ? 1 : sek(a) - sek(b) || ordnung.compare(a.name, b.name));
  const fertig = () => { if (s.length >= (s[0] && s[0].reihe ? 2 : 3)) aus.push({l: s.map(x => x.g), name: serieName(s[0].reihe)}); s = []; };
  for (const b of l) {
    const a = s[s.length - 1]; let dazu = false;
    if (a && a.ordner === b.ordner && a.kam === b.kam) {
      if (a.reihe && b.reihe) dazu = a.reihe[0] === b.reihe[0] && a.reihe[2] === b.reihe[2] && b.reihe[1] > a.reihe[1] && b.ms - a.ms <= (b.reihe[0] > 1 ? 30000 : 10000) && !serieDazwischen(a, b);   // faengt die Nummer neu an, ist es die naechste Serie
      else if (!a.reihe && !b.reihe) dazu = a.fein && b.fein && Math.abs(b.ms - a.ms) <= 500;
    }
    if (!dazu) fertig();
    if (!b.reihe || (b.reihe[0] > 0 && b.reihe[1] > 0)) s.push(b);
  }
  fertig(); return aus;
}
// Pfeiltasten in der Uebersicht: Nachbar einer Kachel. Zeilen erkennt man an der Unterkante, Tagesueberschriften zaehlen nicht mit.
function rasterNachbar(l, e, taste) {
  const i = l.indexOf(e), d = taste === 'arrowup' || taste === 'arrowleft' ? -1 : 1; if (taste === 'arrowleft' || taste === 'arrowright') return l[i + d] || null;
  const r = e.getBoundingClientRect(), m = r.left + r.width / 2; let zeile = null, gut = null, weit = 1e9;
  for (let j = i + d; l[j]; j += d) {
    const q = l[j].getBoundingClientRect(); if (Math.abs(q.bottom - r.bottom) < 10) continue;
    if (zeile === null) zeile = q.bottom; else if (Math.abs(q.bottom - zeile) > 10) break;
    const w = Math.abs(q.left + q.width / 2 - m); if (w < weit) { weit = w; gut = l[j]; }
  }
  return gut;
}
// Zoom mit + und -: naechste glatte 10 %. voll = Vergroesserung bei 100 % (ein Bildpunkt = ein Bildschirmpunkt), k = jetzige; 1 = ganzes Bild
function zoomStufe(k, voll, plus) {
  const p = k / voll * 100; let n = plus ? Math.floor(p / 10 + .001) * 10 + 10 : Math.ceil(p / 10 - .001) * 10 - 10;
  if (plus && n / 100 * voll <= 1.01) n += 10; const neu = Math.min(n / 100 * voll, Math.max(4, voll * 3));
  return neu <= 1.01 ? 1 : neu;
}
const zoomText = (k, voll) => k <= 1.01 ? 'Ganzes Bild' : Math.round(k / voll * 100) + ' %';
// Kurze Hilfe an Knoepfen: zeigt der Browser, wenn die Maus einen Moment darauf steht
function hilfen(h) { for (const i in h) for (const e of document.querySelectorAll(i)) e.title = h[i]; }
// Klick mit Umschalttaste: l = Bilder in der gezeigten Reihenfolge (Kennungen), anker = zuletzt angeklicktes Bild (oder Stapel), bis = jetzt angeklicktes
function bereichVon(l, anker, bis) { const q = [...anker, ...bis].map(s => l.indexOf(s)).filter(i => i >= 0); return q.length ? l.slice(Math.min(...q), Math.max(...q) + 1) : []; }
const SERIE_FELD = {4: [2, 2], 6: [3, 2], 8: [4, 2], 9: [3, 3], 12: [4, 3], 15: [5, 3], 16: [4, 4]};
// Genau anzahl Bilder passen ohne Scrollen; quer oder hoch, je nachdem, wobei die Bilder groesser werden
function matrixForm(W, H, anzahl, verhaeltnis, leiste) {
  const [a, b] = SERIE_FELD[anzahl]; let gut = null;
  for (const [s, z] of [[a, b], [b, a]]) { const w = (W - 6 * (s - 1)) / s, y = (H - 6 * (z - 1)) / z, g = Math.min((w - 4) / verhaeltnis, y - leiste); if (!gut || g > gut.g) gut = {g, spalten: s, hoehe: Math.floor(y), breite: w}; }
  return gut;
}
const SERIE_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg>', SERIE_HAKEN = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/></svg>';
const SERIE_CSS = `#serie{position:fixed;inset:0;z-index:4;background:var(--bg);display:flex;flex-direction:column;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)}#serie .sob{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:8px 10px;border-bottom:1px solid var(--li)}#sname{flex:1 1 120px;min-width:0;text-align:center;font-size:14px;color:var(--ls);overflow-wrap:anywhere}#sname b{color:var(--tx)}
#sm{flex:1;min-height:0;overflow:auto;display:grid;gap:6px;padding:6px;align-content:start;-webkit-overflow-scrolling:touch}#sm .sb{display:flex;flex-direction:column;min-width:0;min-height:0;background:var(--fl);border-radius:8px;border:2px solid transparent;overflow:hidden}#sm .sb.an{border-color:var(--ak)}#sm .sb.weg{border-color:#ff6b5e}#sm .sb.weg .su{background:#5a231f}#sm .sb.hier{outline:2px solid #fff;outline-offset:1px}
#sm .so{flex:1;min-height:0;min-width:0;display:block;position:relative;width:100%}#sm .so img,#sm .so canvas{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}#sm .su{flex:none;height:36px;display:flex;align-items:center;gap:6px;padding:0 4px 0 8px;font-size:13px;color:var(--ls);white-space:nowrap;overflow:hidden}#sm .su b{color:var(--tx)}#sm .sn{flex:1 1 0;min-width:0;overflow:hidden;text-overflow:ellipsis}#sm .ss{color:#ffd34d;letter-spacing:-1px;flex:none}
#sm .su button{flex:none;width:36px;height:36px;display:grid;place-items:center;color:var(--ls)}#sm .su button svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}#sm .sb.an .sh{color:var(--ak)}#sm .sb.weg .sk{color:#fff}#sm.eng .sn{display:none}#sm.eng .su{justify-content:space-between;padding-left:5px;gap:0}#sm.eng .su button{width:28px}
@media (hover:hover) and (pointer:fine){.sicon svg{width:18px;height:18px}#serie .sob{padding:6px 10px}#sname{font-size:12.5px}#sm .su{height:28px;font-size:12px}#sm .su button{width:28px;height:28px}#sm .su button svg{width:15px;height:15px}}
@media(max-width:619px){#sname{order:9;flex-basis:100%;font-size:13px}#serie #szahl{flex:1 1 90px;min-width:0}#sname .sd{display:none}#serie .sob{gap:6px;padding:6px}}`;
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
let hierR='',rahmenAn=false;   // Bild mit dem Rahmen in der Uebersicht (Tastatur)
let reihe=null;   // gezeigte Serie: dann gehoert auch das Blaettern nur zu ihr
const sichtbar=()=>reihe?reihe.l:normal(),normal=()=>gruppen.filter(g=>dateien(g).length&&(sicht==='alle'||(sicht==='stern'?g.sterne>0:g.markiert)));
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
   gruppen=[...m.values()];ordnen();if(reihe)serieWeg();serienFinden();serienLesen();
   for(const s of wahl)if(!m.has(s))wahl.delete(s);if(!gefragt)fragen();else{if(sicht==='stern')sterneholen();malen()}}
 }catch(e){verbunden=false;$('meld').textContent='Das Programm antwortet nicht. Bitte über das omdphoto-Symbol auf dem Home-Bildschirm neu starten.'}
 if(!verbunden&&!gefragt){$('fh').textContent='Keine Kamera gefunden';$('fp').textContent=$('meld').textContent;$('fk').hidden=true}
 liest=false;$('neu').disabled=false;leiste()}
function fragen(){const n=gruppen.filter(g=>g.markiert).length,k=$('fk').children;
 $('fh').textContent=$('titel').textContent.split(' · ')[1]+' ist verbunden';$('fp').textContent='Was möchtest du sehen?';
 k[0].textContent='Markierte Bilder ('+n+')';k[0].disabled=!n;k[0].className=n?'haupt':'';k[0].style.opacity=n?1:.45;k[2].textContent='Alle Bilder ('+gruppen.length+')';k[2].className=n?'':'haupt';$('fk').hidden=false}
$('geinst').onclick=()=>omdEinst();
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
 $('akti').textContent=sicht==='stern'&&st&&st.laeuft?'Sterne werden gelesen: '+st.nr+' von '+st.anzahl:n||wahl.size?n+' von '+v.length+' ausgewählt'+(wahl.size>n?' · '+wahl.size+' in allen Ansichten':''):v.length+(v.length===1?' Bild':' Bilder')+(reihenText?' · '+reihenText:'');
 $('alle').hidden=!v.length;$('alle').textContent=v.length&&n===v.length?'Auswahl aufheben':'Alle auswählen'}
$('alle').onclick=()=>{const v=sichtbar(),an=v.every(g=>wahl.has(g.s));v.forEach(g=>an?wahl.delete(g.s):wahl.add(g.s));zeigen()};
function malen(){if(reihe){malNoetig=true;return}malNoetig=false;
 for(const[i,w]of[['fsicht',sicht],['fart',A()]])for(const b of $(i).children)b.setAttribute('aria-pressed',b.dataset.v===w);
 $('fsicht').children[1].textContent='Markiert ('+gruppen.filter(g=>g.markiert).length+')';$('fart').children[0].hidden=sicht!=='markiert';
 const r=$('raster');r.textContent='';let tag='',gr;const v=sichtbar(),nachName=sort.startsWith('name');
 if(nachName){gr=document.createElement('div');gr.className='gr';gr.style.marginTop='12px';r.append(gr)}
 if(!v.length&&verbunden&&!(sicht==='stern'&&(!st||st.laeuft))){const p=document.createElement('p');p.textContent=sicht==='markiert'?'In der Kamera sind keine passenden Bilder markiert.':sicht==='stern'?'Keine passenden Bilder mit Sternen gefunden. Geprüft: '+st.anzahl+', davon mit Sterne-Feld: '+st.feld+(st.fehler?', nicht lesbar: '+st.fehler:'')+'.':'Keine passenden Bilder auf der Karte.';r.append(p)}
 const stapel=new Map();if(stapelAn&&sicht==='alle')for(const g of v)if(g.serie){const l=stapel.get(g.serie);if(l)l.push(g);else stapel.set(g.serie,[g])}
 v.forEach((g,i)=>{const viele=stapel.get(g.serie);if(viele&&viele.length>1){if(viele[0]!==g)return}
  if(!nachName&&g.tag!==tag){tag=g.tag;const t=tag,k=document.createElement('div');k.className='tag';const h=document.createElement('h2');h.textContent=datum(t);
   const b=document.createElement('button');b.textContent='Tag auswählen';b.onclick=()=>{const x=sichtbar().filter(q=>q.tag===t),an=x.every(q=>wahl.has(q.s));x.forEach(q=>an?wahl.delete(q.s):wahl.add(q.s));zeigen()};
   k.append(h,b);gr=document.createElement('div');gr.className='gr';r.append(k,gr)}
  const e=document.createElement('div');e.className='k';e.dataset.s=g.s;
  const b=document.createElement('button');b.className='b';b.setAttribute('aria-label',bildvon(g).name+' groß ansehen');b.onclick=()=>auf(i);
  const im=document.createElement('img');im.loading='lazy';im.alt='';im.src=url('klein',g);b.append(im);e.append(b);
  if(g.markiert){const m=document.createElement('span');m.className='m';m.textContent='Markiert '+g.d.filter(b=>b.markiert).map(b=>b.ext).join('+');e.append(m)}
  if(g.sterne){const t=document.createElement('span');t.className='t';t.textContent='★'.repeat(g.sterne);e.append(t)}
  const w=document.createElement('button');w.className='w';w.setAttribute('aria-label',bildvon(g).name+' auswählen');w.innerHTML='<i>✓</i>';w.title='Auswählen (Leertaste). Mit gedrückter Umschalttaste ⇧: für alle bis hierher';w.onclick=()=>um(g);e.append(w);
  const u=document.createElement('div');u.className='u';const n=document.createElement('span');n.textContent=g.s.split('/').pop();
  const x=document.createElement('span');for(const d of g.d){const y=document.createElement('b');y.dataset.p=d.path;y.textContent=' '+d.ext;x.append(y)}
  u.append(n,x);e.append(u);gr.append(e);
  if(viele&&viele.length>1){e.classList.add('stapel');e.viele=viele;b.setAttribute('aria-label','Serie mit '+viele.length+' Bildern ansehen');b.onclick=()=>serieAuf(g.serie);w.setAttribute('aria-label','Ganze Serie auswählen');w.onclick=()=>{const an=viele.every(q=>wahl.has(q.s));viele.forEach(q=>an?wahl.delete(q.s):wahl.add(q.s));zeigen()};n.textContent=g.serie.name+' · '+viele.length;x.replaceChildren()}});
 zeigen()}
hilfen({'#geinst':'Einstellungen','#neu':'Liste der Bilder neu von der Kamera holen','#ende,#fende':'Fenster schließen, zurück zur omdphoto-Startseite','#fsicht [data-v=alle]':'Alle Bilder auf der Kamera','#fsicht [data-v=markiert]':'Bilder, die du in der Kamera zum Teilen markiert hast','#fsicht [data-v=stern]':'Bilder, die in der Kamera Sterne bekommen haben',
 '#fart [data-v=markiert]':'Genau die in der Kamera markierten Dateien','#fart [data-v=jpg]':'Nur JPEG zeigen und laden','#fart [data-v=raw]':'Nur RAW zeigen und laden','#fart [data-v=alles]':'JPEG, RAW und Filme zeigen und laden','#sort':'Reihenfolge der Bilder','#alle,#salle':'Alle gezeigten Bilder auswählen oder die Auswahl aufheben','#los':'Ausgewählte Bilder von der Kamera herunterladen',
 '#svor':'Vorige Serie (Taste Bild auf)','#snach':'Nächste Serie (Taste Bild ab)','#gzu':'Großes Bild schließen (Enter oder Esc)','#gw':'Bild auswählen oder Auswahl aufheben (Leertaste)','#gv':'Voriges Bild (Taste ←)','#gn':'Nächstes Bild (Taste →)','#gx':'Aufnahmedaten ein- und ausblenden (Taste I)','#gart button':'JPEG oder RAW zeigen (Taste R)',
 '#dna':'Unterordner, Dateinamen und Freitext einstellen','#dzw':'Festlegen, in welchen Ordner geladen wird'});
// Sortierung, Serien und „Alle auswaehlen“ stehen in der festen Kopfzeile; auf dem iPhone wuerde sie zu hoch, dort scrollen sie mit
{const schmal=matchMedia('(max-width:600px)'),setz=()=>{if(schmal.matches)$('raster').before($('akt'));else document.querySelector('header').append($('akt'))};schmal.addEventListener('change',setz);setz()}
// Umschalttaste + Klick: alle Bilder vom zuletzt angeklickten bis hierher auswaehlen
let anker=[],ankerAn=true;   // ankerAn = false: beim letzten Bild wurde die Auswahl weggenommen, dann auch im Bereich
for(const [i,was] of [['raster','.k'],['sm','.sb']]){$(i).addEventListener('mousedown',e=>{if(e.shiftKey)e.preventDefault()});
 $(i).addEventListener('click',e=>{const k=e.target.closest(was);if(!k)return;const m=k.viele?k.viele.map(g=>g.s):[k.g?k.g.s:k.dataset.s];if(!e.shiftKey){anker=m;ankerAn=!e.target.closest('.w,.sh')||!m.every(s=>wahl.has(s));return}
  e.preventDefault();e.stopPropagation();const l=sichtbar().map(g=>g.s);if(!anker.some(s=>l.includes(s))){anker=m;ankerAn=true}for(const s of bereichVon(l,anker,m))ankerAn?wahl.add(s):wahl.delete(s);if(k.g)hierS=k.g;zeigen()},true)}
function um(g){wahl.has(g.s)?wahl.delete(g.s):wahl.add(g.s);zeigen()}
function zeigen(){
 const da=new Map(gruppen.flatMap(g=>g.d.map(b=>[b.path,b.da||b.fotos])));
 for(const e of document.querySelectorAll('.stapel')){const m=e.viele.filter(g=>wahl.has(g.s)).length;e.querySelector('.u span:last-child').textContent=m?m+' ausgewählt':'';e.classList.toggle('an',m===e.viele.length);e.querySelector('.w').setAttribute('aria-pressed',m===e.viele.length)}
 if(reihe)matrixZeigen();else for(const e of document.querySelectorAll('.k'))e.classList.toggle('hier',rahmenAn&&!!hierR&&(e.viele?e.viele.some(g=>g.s===hierR):e.dataset.s===hierR));
 for(const e of document.querySelectorAll('.k:not(.stapel)')){const an=wahl.has(e.dataset.s);e.classList.toggle('an',an);e.querySelector('.w').setAttribute('aria-pressed',an);
  for(const y of e.querySelectorAll('[data-p]')){y.className=da.get(y.dataset.p)?'da':'';y.title=y.className?'schon geladen':''}}
 const g=sichtbar()[offen];if(g){$('gw').classList.toggle('an',wahl.has(g.s));$('gw').textContent=wahl.has(g.s)?(innerWidth<=480?'✓':'✓ Ausgewählt'):'Auswählen';$('gzu').textContent=reihe?'‹ Serie':'Schließen';$('gser2').disabled=!g.serie&&!reihe;$('gser2').setAttribute('aria-pressed',!!reihe);$('gser2').title=reihe?'Serienbildansicht beenden (Taste S)':g.serie?'Serienbildansicht (Taste S): '+g.serie.l.length+' Bilder':'Dieses Bild gehört zu keiner erkannten Serie'}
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
/*NDJS-ANFANG*/
// ---- Ordner und Dateinamen nach den Regeln von FotoDownload (FDN, beim Bauen von dort uebernommen) ----
const NG=__NAMEN__,NSTD=Object.assign({},FDN.DEFAULTS,{namePattern:'{Text}_{Original}_{Datum}'}),NFEST={'*standard':['Standard: Freitext_Original_Datum',{}],'*fotodownload':['Wie FotoDownload: Datum_Zeit_Original',{namePattern:FDN.DEFAULTS.namePattern}],'*kamera':['Kameraname behalten, ein Ordner je Tag',{folderPattern:'{Datum}',namePattern:'{Original}',dateFmt:'iso',lowerExt:false}]};
let nprofile=NG.profile||{},nprofil=NG.S?NG.profil||'':'*standard',S=Object.assign({},NSTD,nprofil==='*standard'?{}:NG.S||{});
// Zielordner am Mac: Auswahlfenster von macOS, sag() zeigt den Stand
async function nziel(sag,knopf){knopf.disabled=true;sag('Es öffnet sich ein Auswahlfenster. Es kann hinter dem Browser liegen.');
 try{await api('/api/waehlen',{art:'ziel'});for(;;){const l=await api('/api/lage');if(l.phase==='neu'){NG.ziel=l.ziel;$('zwo').textContent=l.ziel;sag('');await NHIER.zielneu(l);break}if(l.phase!=='waehlt'){sag(l.text||'');break}await new Promise(f=>setTimeout(f,300))}}
 catch(e){sag('Das Programm antwortet nicht.')}knopf.disabled=false}
$('zwahl').onclick=()=>nziel(t=>{$('zmeld').textContent=t},$('zwahl'));
const nsichern=()=>api('/api/namen',{S,profile:nprofile,profil:nprofil}).catch(()=>{});
const nteil=(b,x)=>{const n=b.name,p=n.lastIndexOf('.'),[Y,M,D]=b.tag.split('-').map(Number),[h,m,s]=b.zeit.split(':').map(Number);
 const r={id:b.path,path:b.path,name:n,base:n.slice(0,p),origExt:n.slice(p+1),ext:n.slice(p+1).toLowerCase(),kind:b.art==='jpg'?'jpg':b.art==='raw'?'raw':'video',pairKey:b.path.replace(/\.[^.]+$/,''),date:{Y,M,D,h,m,s,ms:'000'},dateSrc:'datei',make:'',model:NHIER.modell()};
 if(x){const d=FDN.parseExifDate(x.dto,x.sub)||FDN.parseExifDate(x.dt,x.sub);if(d){r.date=d;r.dateSrc='exif'}r.make=x.make;r.model=x.model||r.model}return r};
// Nur wenn der Name es braucht, vorher die Aufnahmedaten lesen: die Dateiliste der Kamera kennt die Zeit nur auf 2 s genau
const nexif=()=>NHIER.immer||/\{\s*(zeit|std|min|sek|ms|kamera|z[äa]e?hler)\s*\}/i.test(S.namePattern+S.folderPattern);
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
function nmuster(){const p=[...$('folderPreset').options].find(o=>o.value===S.folderPattern);$('folderPreset').value=p?p.value:'*';$('nbsp').textContent=nbeispiel(NHIER.erstes())}
function nneu(){S.namePattern=$('namePattern').value;S.folderPattern=$('folderPattern').value;S.text=$('freeText').value;S.counterStart=Math.max(0,parseInt($('counterStart').value)||0);S.counterDigits=Math.min(8,Math.max(1,parseInt($('counterDigits').value)||1));S.pairSameName=$('optPair').checked;S.lowerExt=$('optLower').checked;
 if(nprofil){nprofil='';$('nprof').value='';$('nweg').disabled=true}nmuster();nhoch()}
let nfeld=null;
for(const t of $('nd').querySelectorAll('textarea')){t.addEventListener('focus',()=>{nfeld=t});t.addEventListener('keydown',e=>{if(e.key==='Enter')e.preventDefault()})}
for(const t of FDN.TOKEN_LIST){const b=document.createElement('button');b.type='button';b.textContent=t;b.onpointerdown=e=>e.preventDefault();b.onclick=()=>{const f=nfeld||$('namePattern'),a=f.selectionStart,z=f.selectionEnd,x='{'+t+'}';f.value=f.value.slice(0,a)+x+f.value.slice(z);f.setSelectionRange(a+x.length,a+x.length);nneu()};$('tokens').append(b)}
$('nd').addEventListener('input',e=>{if(e.target.closest('#nprof,#nname,#folderPreset'))return;if(e.target.matches('textarea'))e.target.value=e.target.value.replace(/[\r\n]+/g,'');nneu()});
$('nd').addEventListener('click',e=>{const b=e.target.closest('.seg2 button');if(b){S[b.parentNode.dataset.key]=b.dataset.v;nneu();const p=nprofil;nzeigen();nprofil=p}});
$('folderPreset').onchange=e=>{if(e.target.value==='*')$('folderPattern').focus();else{$('folderPattern').value=e.target.value;nneu()}};
$('nprof').onchange=e=>{nprofil=e.target.value;const p=nprofil.startsWith('*')?NFEST[nprofil][1]:nprofile[nprofil.slice(1)];if(p)S=Object.assign({},NSTD,p);$('nname').value=nprofil.startsWith('=')?nprofil.slice(1):'';nzeigen()};
$('nsich').onclick=()=>{const n=$('nname').value.trim();if(!n){$('nname').focus();return}if(nprofile[n]&&nprofil!=='='+n&&!confirm('„'+n+'“ gibt es schon. Überschreiben?'))return;nprofile[n]=Object.assign({},S);nprofil='='+n;nzeigen();nsichern()};
$('nweg').onclick=()=>{delete nprofile[nprofil.slice(1)];nprofil='';$('nname').value='';nzeigen();nsichern()};
const noeffnen=()=>{$('zwo').textContent=NG.ziel||'';$('zmeld').textContent='';$('nd').hidden=false;$('nd').scrollTop=0;nzeigen()};
$('nfertig').onclick=()=>{nsichern();$('nd').hidden=true;NHIER.fertig()};
/*NDJS-ENDE*/
let dopt=[],dwahl=0,ersetzen=false;try{$('dbe').checked=localStorage.getItem('kb-behalten')!=='0'}catch(e){}
const NHIER={immer:false,modell:()=>$('titel').textContent.split(' · ')[1]||'',erstes:()=>dopt[dwahl]&&dopt[dwahl].d[0],fertig:()=>dialog(),zielneu:async()=>{ZIELTEXT='im Ordner „'+NG.ziel+'“';$('dzo').textContent=NG.ziel;while(liest)await new Promise(f=>setTimeout(f,100));await einlesen();if(!$('dlg').hidden)dialog()}};
$('dzw').onclick=()=>nziel(t=>{$('dzm').textContent=t},$('dzw'));
$('dna').onclick=()=>{$('dlg').hidden=true;noeffnen()};
function dialog(){dopt=umfang();if(!dopt.length)return;dwahl=Math.min(dwahl,dopt.length-1);const q=$('dq');q.textContent='';
 dopt.forEach((o,i)=>{const l=document.createElement('label'),r=document.createElement('input');r.type='radio';r.name='dq';r.checked=i===dwahl;r.onchange=()=>{dwahl=i;dialog()};
  const s=document.createElement('span'),k=document.createElement('small'),e={};for(const b of o.d)e[b.ext]=(e[b.ext]||0)+1;
  s.textContent=o.t;k.textContent=o.g+(o.g===1?' Bild':' Bilder')+' · '+Object.entries(e).map(([a,b])=>b+' '+a).join(', ')+' · '+mb(o.d.reduce((a,b)=>a+b.size,0));s.append(k);l.append(r,s);q.append(l)});
 for(const r of document.getElementsByName('dz'))r.checked=r.value===ziel;
 $('dn').hidden=ziel==='fotos'&&!NG.mac;$('dbl').hidden=!(NG.mac&&ziel==='fotos');$('dnb').textContent=nbeispiel(dopt[dwahl].d[0]);
 const o=dopt[dwahl],lad=ersetzen?o.d:o.neu,s=lad.reduce((a,b)=>a+b.size,0),alt=o.d.length-o.neu.length,n=[];
 $('da').hidden=!alt;$('dal').textContent=alt+(alt===1?' Datei wurde':' Dateien wurden')+' schon geladen. Was tun?';
 $('dat').textContent=ziel==='fotos'?'Erneut laden (liegt dann doppelt in der Fotos-App)':'Erneut laden und überschreiben';
 for(const r of document.getElementsByName('da'))r.checked=(r.value==='ja')===ersetzen;
 if(!st&&!wahl.size)n.push('Bilder mit Sternen sind erst dabei, wenn du einmal „Sterne“ geöffnet hast.');
 if(ziel==='fotos')n.push('Beim ersten Mal fragt das Gerät um Erlaubnis.');
 $('dnote').textContent=n.join(' ');$('dja').disabled=!lad.length;$('dja').textContent=lad.length?zahl(lad)+' laden, etwa '+Math.max(1,Math.round(s/5e6))+' s':'Alles schon geladen';$('dlg').hidden=false}
$('dz').onchange=e=>{if(e.target.id==='dbe'){try{localStorage.setItem('kb-behalten',e.target.checked?'1':'0')}catch(x){}return}ziel=e.target.value;try{localStorage.setItem('kb-ziel',ziel)}catch(x){}dialog()};
$('da').onchange=e=>{ersetzen=e.target.value==='ja';dialog()};
let nstopp=false;
$('dnein').onclick=()=>{nstopp=true;$('dlg').hidden=true;leiste()};
$('dlg').onclick=e=>{if(e.target===$('dlg'))$('dnein').click()};
$('dja').onclick=async()=>{const d=ersetzen?dopt[dwahl].d:dopt[dwahl].neu,p=d.map(b=>b.path);let einheiten=[];
 if(ziel!=='fotos'||NG.mac){nstopp=false;$('dja').disabled=true;$('dja').textContent='Namen werden vorbereitet …';
  try{einheiten=await nplan(d.filter(b=>!b.da),(a,n)=>{if(!nstopp)$('dja').textContent='Aufnahmedaten: '+a+' von '+n},()=>nstopp)}catch(e){if(!nstopp){$('dlg').hidden=true;$('meld').textContent='Die Aufnahmedaten ließen sich nicht lesen. Ist die Kamera noch verbunden?';leiste()}return}
  if(nstopp)return}
 $('dlg').hidden=true;schluss='';$('meld').textContent='';$('los').disabled=true;
 try{if(navigator.wakeLock)navigator.wakeLock.request('screen').catch(()=>{})}catch(e){}
 try{await api('/api/laden',{pfade:p,ziel,ersetzen,einheiten,behalten:$('dbe').checked});lief=true;job=await api('/api/status')}catch(e){$('meld').textContent='Das Programm antwortet nicht.'}leiste()};
const pausenText=p=>{if(!p||!p.length)return '';const l=p.reduce((a,b)=>b[0]>a[0]?b:a);return p.length===1?', dabei '+l[0]+' s Pause: '+l[1]:', dabei '+p.length+' Pausen, zusammen '+p.reduce((a,b)=>a+b[0],0)+' s, die längste: '+l[1]};
async function status(){
 if(beendet)return;
 try{job=await api('/api/status');
  if(job.laeuft)lief=true;
  else if(lief){lief=false;const f=new Set(job.fertig),h=new Set(job.behalten);for(const g of gruppen){for(const b of g.d)if(h.has(b.path))b.da=true;for(const b of g.d)if(f.has(b.path))b[job.ziel==='fotos'?'fotos':'da']=true;if(dateienX(g).some(b=>f.has(b.path))&&dateienX(g).every(b=>b.da||b.fotos))wahl.delete(g.s)}
   schluss=(job.abbruch?'Abgebrochen. ':'')+((job.ziel==='fotos'&&NG.mac?[...new Set([...job.behalten,...job.fertig])]:job.fertig).length-(job.schon||0))+' geladen in '+Math.round(job.sekunden)+' s'+(job.schon?', '+job.schon+' lagen schon im Zielordner':'')+(job.fehler.length?', '+job.fehler.length+' Fehler':'')+pausenText(job.pausen)+(job.ziel==='fotos'&&!(NG.mac&&!job.fertig.length)?'. In der Fotos-App'+(NG.mac&&job.behalten.length?' und '+ZIELTEXT:'')+'.':'. '+ZIELTEXT[0].toUpperCase()+ZIELTEXT.slice(1)+'.');
   $('meld').textContent=job.fehler.join(' · ');zeigen()}
  leiste()}catch(e){}
 setTimeout(status,job&&job.laeuft?400:2500)}
$('los').onclick=async()=>{if(job&&job.laeuft){await api('/api/abbruch',{});return}dwahl=0;ersetzen=false;dialog()};
$('fsicht').onclick=e=>{const v=e.target.dataset.v;if(v)zurSicht(v)};
$('fart').onclick=e=>{const v=e.target.dataset.v;if(!v)return;if(sicht==='markiert')artM=v;else{art=v;try{localStorage.setItem('kb-art',v)}catch(x){}}schluss='';malen()};
$('neu').onclick=()=>{schluss='';st=null;einlesen()};
$('ende').onclick=async()=>{if(job&&job.laeuft&&!confirm('Es wird noch geladen. Abbrechen und schließen?'))return;
 beendet=true;omdZu()};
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
let rawAn=false,rawLauf=0,bildLauf=0;
// Vorschau der Kamera gross zeigen. Dauert es, erscheint erst das kleine Bild; klappt es nicht, wird es von selbst noch zweimal versucht.
async function grossLaden(g,fertig){const l=++bildLauf,da=()=>l===bildLauf&&offen>=0,T=$('gtext'),warten='Bild wird geladen …',hole=(u,ms)=>new Promise((f,x)=>{const n=new Image(),t=setTimeout(()=>{x();n.src=''},ms);n.onload=()=>{clearTimeout(t);f(n)};n.onerror=()=>{clearTimeout(t);x()};n.src=u});
 const zeig=n=>{I.src=n.src;I.style.visibility='';setzen()};let gross=false;
 setTimeout(()=>{if(da()&&!gross)hole(url('klein',g),15000).then(n=>{if(da()&&!gross&&I.style.visibility==='hidden')zeig(n)}).catch(()=>{})},150);
 setTimeout(()=>{if(da()&&!gross&&!T.textContent)T.textContent=warten},700);
 for(let v=0;v<3;v++){try{const n=await hole(url('gross',g)+(v?'&n='+Date.now():''),9000);gross=true;if(!da())return;zeig(n);if(T.textContent===warten)T.textContent='';if(fertig)fertig();return}catch(e){if(!da())return;await new Promise(f=>setTimeout(f,500*(v+1)));if(!da())return}}
 if(!T.textContent||T.textContent===warten)T.textContent='Die Kamera liefert das Bild gerade nicht. Bitte noch einmal öffnen.'}
const rawVon=g=>g.d.find(b=>b.art==='raw'),alsRaw=g=>!!rawVon(g)&&(rawAn||!g.d.some(b=>b.art==='jpg'));
const rawUrl=g=>{const b=rawVon(g);return '/raw?p='+encodeURIComponent(b.path)+'&v='+b.size};
async function rawZeigen(g,warte){const l=++rawLauf,nur=!g.d.some(b=>b.art==='jpg');$('gtext').textContent='RAW-Vorschau wird geladen …';
 if(warte)await new Promise(f=>setTimeout(f,250));if(l!==rawLauf||offen<0)return;   // beim schnellen Blaettern nicht jedes RAW holen
 const n=new Image();n.src=rawUrl(g);try{await n.decode()}catch(e){if(l===rawLauf)$('gtext').textContent='RAW-Vorschau konnte nicht geladen werden.'+(nur?'':' Zu sehen ist das JPEG.');return}
 if(l!==rawLauf||offen<0)return;bildLauf++;I.src=n.src;try{await I.decode()}catch(e){}if(l!==rawLauf||offen<0)return;
 I.style.visibility='';orig=n.naturalWidth;const t=$('gtext').textContent=nur?'Nur RAW vorhanden: eingebettete Vorschau':'RAW: eingebettete Vorschau';setTimeout(()=>{if($('gtext').textContent===t)$('gtext').textContent=''},2500);setzen()}
function artKnoepfe(g){$('gart').hidden=!rawVon(g)||!g.d.some(b=>b.art==='jpg');for(const b of $('gart').children)b.setAttribute('aria-pressed',(b.dataset.v==='raw')===rawAn)}
$('gart').onclick=e=>{const v=e.target.dataset.v,g=sichtbar()[offen];if(!v||!g||(v==='raw')===rawAn)return;rawAn=v==='raw';artKnoepfe(g);
 if(rawAn){lade=0;rawZeigen(g);return}   // Ausschnitt und Zoom bleiben
 rawLauf++;orig=0;lade=0;$('gtext').textContent='';grossLaden(g);if(k>1.01)original()};
async function original(){const g=sichtbar()[offen],b=g&&bildvon(g);if(!g||orig||lade===g.s)return!!orig;
 if(alsRaw(g))return false;if(b.art!=='jpg')return false;
 lade=g.s;$('gtext').textContent='Original wird geladen ('+mb(b.size)+') …';const n=new Image();n.src=url('original',g);
 try{await n.decode()}catch(e){if(lade===g.s&&!alsRaw(g)){lade=0;$('gtext').textContent='Original konnte nicht geladen werden.'}return false}
 if(lade!==g.s||alsRaw(g))return false;lade=0;bildLauf++;I.style.visibility='';I.src=n.src;try{await I.decode()}catch(e){}if(sichtbar()[offen]!==g||alsRaw(g))return false;
 orig=n.naturalWidth;$('gtext').textContent='';setzen();return true}
let stufenUhr=0;
async function stufe(plus){const i=offen;if(k<=1.01&&!plus||lade)return;await original();if(i!==offen||offen<0)return;const voll=orig?orig/(devicePixelRatio||1)/pass()[0]:4,T=$('gtext');k=zoomStufe(k,voll,plus);setzen();
 if(!orig||!/^(\d+ %|Ganzes Bild|)$/.test(T.textContent))return;const t=T.textContent=zoomText(k,voll);clearTimeout(stufenUhr);stufenUhr=setTimeout(()=>{if(T.textContent===t)T.textContent=''},1000)}
$('gplus').onclick=()=>stufe(true);$('gminus').onclick=()=>stufe(false);
async function einszu(x,y){if(k>1.01){k=1;setzen();return}const i=offen;await original();if(i===offen)zoom(eins(),x,y)}
function auf(i){const v=sichtbar();if(i<0||i>=v.length)return;offen=i;const g=v[i];if($('gross').hidden)rawAn=A()==='raw';$('gross').hidden=false;document.body.style.overflow='hidden';
 rawLauf++;k=1;cx=cy=.5;orig=0;lade=0;$('gtext').textContent='';I.style.visibility='hidden';grossLaden(g,()=>{if(!alsRaw(g)&&v[i+1])new Image().src=url('gross',v[i+1])});
 name();zeigen();artKnoepfe(g);if(alsRaw(g))rawZeigen(g,true);exif()}
function name(){const v=sichtbar(),g=v[offen];$('gname').textContent=g.s.split('/').pop()+(g.sterne?' '+'★'.repeat(g.sterne):'')+' · '+g.zeit.slice(0,5)+' · '+(offen+1)+' von '+v.length;$('gv').disabled=!offen;$('gn').disabled=offen===v.length-1}
let exifAn=false;const exifDaten=new Map();try{exifAn=localStorage.getItem('kb-exif')==='1'}catch(e){}
async function exif(){const g=sichtbar()[offen],K=$('gexif');$('gx').setAttribute('aria-pressed',exifAn);K.hidden=!exifAn;if(!g||!exifAn)return;
 const b=bildvon(g),arten=g.d.map(x=>x.art);let r=exifDaten.get(b.path);
 if(!r&&b.art!=='film'){K.textContent='Wird gelesen …';try{const a=await fetch('/kopf?p='+encodeURIComponent(b.path));if(!a.ok)throw 0;r=exifLesen(await a.arrayBuffer());exifDaten.set(b.path,r)}
  catch(e){if(sichtbar()[offen]===g)K.textContent='Aufnahmedaten nicht lesbar.';return}}
 if(sichtbar()[offen]===g&&exifAn)exifZeigen(K,EXIF_FELDER,r||{},arten)}
$('gx').onclick=()=>{exifAn=!exifAn;try{localStorage.setItem('kb-exif',exifAn?'1':'0')}catch(e){}exif()};
function zu(){const zuletzt=reihe&&reihe.l[offen];if(!reihe&&sichtbar()[offen])hierR=sichtbar()[offen].s;rawLauf++;$('gross').hidden=true;$('gross').classList.remove('pur');bildLauf++;I.removeAttribute('src');document.body.style.overflow='';offen=-1;lade=0;finger.clear();if(reihe){if(zuletzt)hierS=zuletzt;matrixMalen();return}if(malNoetig||sicht==='stern')malen();else zeigen();if(rahmenAn)rahmenZeigen()}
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
// ---- Serienbilder ----
// Die Dateiliste nennt nur Name und Zeit. Fortlaufende Nummern mit kurzem Abstand sind verdaechtig: nur deren Anfang wird gelesen, einer nach dem anderen.
let serien=[],hierS=null,herkunft='',spalten=1,sbild=1.33,reihenLauf=0,malNoetig=false,reihenText='';var stapelAn=true;
const REIHEN=(()=>{try{return new Map(JSON.parse(localStorage.getItem('kb-reihen'))||[])}catch(e){return new Map()}})();
try{stapelAn=localStorage.getItem('omdphoto-stapel')!=='0'}catch(e){}
document.head.append(Object.assign(document.createElement('style'),{textContent:SERIE_CSS+'#serie{z-index:9}'}));
$('szahl').append(...Object.keys(SERIE_FELD).map(n=>new Option(n+' Bilder',n)));$('szahl').value='9';try{const n=localStorage.getItem('omdphoto-serie-zahl');if(SERIE_FELD[n])$('szahl').value=n}catch(e){}
const reiheKey=b=>b.path+'|'+b.size+'|'+b.tag+b.zeit,msVon=g=>Date.parse(g.tag+'T'+g.zeit)||0;
function serienFinden(){const l=[];for(const g of gruppen){g.serie=null;const r=REIHEN.get(reiheKey(bildvon(g)));if(r&&r.length)l.push({g,ordner:g.s.slice(0,g.s.lastIndexOf('/')),name:kurz(g),ms:msVon(g),kam:'',reihe:r.slice(0,3),fertig:!!r[3]})}
 serien=serienTeilen(l);for(const s of serien)for(const g of s.l)g.serie=s;
 if(reihe){const g=reihe.l.find(q=>q.serie);if(g)reihe=g.serie}
 const n=serien.length;$('gser').disabled=!n;$('gser').title=n?'Serienbildansicht (Taste S): '+n+(n===1?' Serie':' Serien')+' gefunden':'Keine Serienbilder gefunden';$('gstap').hidden=!n;$('gstap').setAttribute('aria-pressed',stapelAn)}
async function serienLesen(){const lauf=++reihenLauf,l=gruppen.filter(g=>g.d.some(b=>b.art!=='film')).sort((a,b)=>N.compare(a.s,b.s)),nr=g=>+(g.s.match(/(\d{4})$/)||[0,-9])[1],nah=(a,b)=>a&&b&&a.s.slice(0,a.s.lastIndexOf('/'))===b.s.slice(0,b.s.lastIndexOf('/'))&&nr(b)-nr(a)===1&&Math.abs(msVon(b)-msVon(a))<=6000;
 const offenL=l.filter((g,i)=>(nah(l[i-1],g)||nah(g,l[i+1]))&&!REIHEN.has(reiheKey(bildvon(g))));offenL.sort((a,b)=>gruppen.indexOf(a)-gruppen.indexOf(b));
 const vorher=serien.map(s=>s.l.length).join();let n=0,fehler=0,uhr=Date.now();
 for(const g of offenL){while(!beendet&&lauf===reihenLauf&&(job&&job.laeuft||st&&st.laeuft||!$('frage').hidden||offen>=0))await new Promise(f=>setTimeout(f,400));   // Laden, Sterne und das grosse Bild gehen vor
  if(beendet||lauf!==reihenLauf)return;const b=bildvon(g);
  try{const a=await fetch('/kopf?n=70000&p='+encodeURIComponent(b.path));if(!a.ok)throw 0;const r=exifLesen(await a.arrayBuffer());REIHEN.set(reiheKey(b),r.reihe?[...r.reihe,r.verrechnet?1:0]:[]);fehler=0}catch(e){if(++fehler>3)break;await new Promise(f=>setTimeout(f,1000))}
  n++;if(Date.now()-uhr>1200){uhr=Date.now();serienFinden();reihenText='Serien werden gesucht: '+n+' von '+offenL.length;zeigen()}}
 reihenText='';serienFinden();try{localStorage.setItem('kb-reihen',JSON.stringify([...REIHEN].slice(-6000)))}catch(e){}
 if(serien.map(s=>s.l.length).join()!==vorher||offenL.length){if(offen>=0||reihe||!$('dlg').hidden||!$('nd').hidden){malNoetig=true;zeigen()}else malen()}}
const serienFolge=()=>[...new Set(normal().map(g=>g.serie).filter(Boolean))];
function serieAuf(s,g,her='raster'){if(!s)return;reihe=s;hierS=g||s.l[0];herkunft=her;sbild=1.33;if(offen>=0){offen=s.l.indexOf(hierS);zu()}else matrixMalen()}
function serieWeg(){reihe=null;$('serie').hidden=true;$('sm').replaceChildren();document.body.style.overflow=offen>=0?'hidden':''}
function serieZu(){const g=hierS,s=reihe,her=herkunft;serieWeg();hierR=g.s;if(malNoetig)malen();else zeigen();const i=normal().indexOf(g);if(her==='gross'&&i>=0){auf(i);return}if(rahmenAn){rahmenZeigen();return}
 const e=[...document.querySelectorAll('.k')].find(q=>q.viele?q.viele[0].serie===s:q.dataset.s===g.s);if(e)e.scrollIntoView({block:'nearest'})}
function serieAus(){const g=reihe.l[offen];serieWeg();const i=normal().indexOf(g);if(i<0){zu();return}offen=i;document.body.style.overflow='hidden';malNoetig=true;name();zeigen()}
function matrixLegen(){const m=$('sm'),W=m.clientWidth-12,H=m.clientHeight-12;if(!reihe||W<50||H<50)return;const f=matrixForm(W,H,$('szahl').value,sbild,matchMedia('(hover:hover) and (pointer:fine)').matches?32:40);
 spalten=f.spalten;m.style.gridTemplateColumns='repeat('+spalten+',minmax(0,1fr))';m.style.gridAutoRows=f.hoehe+'px';m.classList.toggle('eng',f.breite<170)}
new ResizeObserver(matrixLegen).observe($('sm'));
let smBlick=null,smLaedt=0;
function matrixMalen(){const m=$('sm'),alt=m.erste===reihe.l[0],y=m.scrollTop;$('serie').hidden=false;document.body.style.overflow='hidden';if(!reihe.l.includes(hierS))hierS=reihe.l[0];
 if(smBlick)smBlick.disconnect();smBlick=new IntersectionObserver(es=>{for(const e of es)e.target.nah=e.isIntersecting;matrixLaden()},{root:m,rootMargin:'40%'});
 m.replaceChildren(...reihe.l.map((g,i)=>{const e=document.createElement('div'),o=document.createElement('button'),u=document.createElement('div'),z=document.createElement('b'),n=document.createElement('span'),s=document.createElement('span'),w=document.createElement('button'),im=new Image();
  e.className='sb';e.g=g;o.className='so';o.setAttribute('aria-label','Bild '+(i+1)+', '+kurz(g)+', groß ansehen');o.onclick=()=>{hierS=g;auf(reihe.l.indexOf(g))};im.alt='';im.src=url('klein',g);o.append(im);
  u.className='su';z.textContent=i+1;n.className='sn';n.textContent=kurz(g);s.className='ss';w.className='sh';w.innerHTML=SERIE_HAKEN;w.setAttribute('aria-label',kurz(g)+' auswählen');w.onclick=()=>{hierS=g;um(g)};u.append(z,n,s,w);e.append(o,u);smBlick.observe(e);return e}));
 m.erste=reihe.l[0];matrixLegen();m.scrollTop=alt?y:0;const f=serienFolge(),nr=f.indexOf(reihe);$('svor').disabled=nr<1;$('snach').disabled=nr<0||nr===f.length-1;m.titel=reihe.name+(nr>=0&&f.length>1?' '+(nr+1)+' von '+f.length:'');zeigen();zeigeHier()}
// Erst die kleine Vorschau, dann die groessere von der Kamera, hoechstens zwei gleichzeitig
async function matrixLaden(){while(smLaedt<2&&reihe&&offen<0){const e=[...$('sm').children].find(q=>q.nah&&!q.da);if(!e)return;e.da=true;smLaedt++;try{const i=new Image();i.src=url('gross',e.g);await i.decode();if(e.isConnected){i.alt='';e.firstChild.replaceChildren(i);const v=i.naturalWidth/i.naturalHeight;if(e.g===reihe?.l[0]&&Math.abs(v-sbild)>.1){sbild=v;matrixLegen()}}}catch(x){}finally{smLaedt--}}}
function zeigeHier(){const e=[...$('sm').children].find(q=>q.g===hierS);if(e)e.scrollIntoView({block:'nearest'})}
function matrixZeigen(){let m=0;for(const e of $('sm').children){const a=wahl.has(e.g.s);m+=a;e.classList.toggle('an',a);e.classList.toggle('hier',e.g===hierS);e.querySelector('.ss').textContent='★'.repeat(e.g.sterne||0);e.querySelector('.sh').setAttribute('aria-pressed',a)}
 const b=document.createElement('b'),d=document.createElement('span'),g=reihe.l[0];b.textContent=$('sm').titel||reihe.name;d.className='sd';d.textContent=' · '+g.tag.split('-').reverse().join('.')+' '+g.zeit;$('sname').replaceChildren(b,' · '+reihe.l.length+' Bilder',d,m?' · '+m+' ausgewählt':'');$('salle').textContent=m===reihe.l.length?'Auswahl aufheben':'Alle auswählen'}
$('salle').onclick=()=>{const an=reihe.l.every(g=>wahl.has(g.s));reihe.l.forEach(g=>an?wahl.delete(g.s):wahl.add(g.s));zeigen()};
const andere=d=>{const f=serienFolge(),s=f[f.indexOf(reihe)+d];if(s)serieAuf(s)};
$('svor').onclick=()=>andere(-1);$('snach').onclick=()=>andere(1);$('szu').onclick=serieZu;
$('szahl').onchange=e=>{try{localStorage.setItem('omdphoto-serie-zahl',e.target.value)}catch(x){}matrixLegen();e.target.blur();zeigeHier()};
$('gstap').onclick=()=>{stapelAn=!stapelAn;try{localStorage.setItem('omdphoto-stapel',stapelAn?'1':'0')}catch(e){}$('gstap').setAttribute('aria-pressed',stapelAn);
 // dasselbe Bild bleibt oben stehen
 const K=()=>[...document.querySelectorAll('.k')],oben=document.querySelector('header').offsetHeight,e=scrollY>10&&K().find(q=>q.getBoundingClientRect().bottom>oben+40),s=e&&(e.viele?e.viele[0].s:e.dataset.s),y=e&&e.getBoundingClientRect().top;
 malen();if(s){const n=K().find(q=>q.viele?q.viele.some(g=>g.s===s):q.dataset.s===s);if(n)scrollBy(0,n.getBoundingClientRect().top-y)}};
let zeigtAuf=null;$('raster').addEventListener('pointerover',e=>{const b=e.target.closest('.k');zeigtAuf=b&&e.pointerType==='mouse'?b:null});$('raster').addEventListener('pointerleave',()=>{zeigtAuf=null});
$('gser').onclick=()=>{const von=e=>{if(e.viele)return e.viele[0].serie.l[0];const g=gruppen.find(q=>q.s===e.dataset.s);return g&&g.serie?g:null},oben=document.querySelector('header').offsetHeight;const kk=rahmenAn?rahmenKachel():zeigtAuf&&zeigtAuf.isConnected?zeigtAuf:null;let g=kk&&von(kk);
 if(!g)for(const e of document.querySelectorAll('.k')){const r=e.getBoundingClientRect();if(r.bottom<oben+20)continue;if(r.top>innerHeight)break;if(g=von(e))break}
 if(!g){const s=serienFolge()[0]||serien[0];g=s&&s.l[0]}if(g)serieAuf(g.serie,g)};
$('gser2').onclick=()=>{if(reihe){serieAus();return}const g=sichtbar()[offen];if(g&&g.serie)serieAuf(g.serie,g,'gross')};
const rahmenKachel=()=>hierR?[...document.querySelectorAll('.k')].find(e=>e.viele?e.viele.some(g=>g.s===hierR):e.dataset.s===hierR)||null:null;
function rahmenZeigen(){const e=rahmenKachel();if(!e)return;document.documentElement.style.setProperty('--ko',document.querySelector('header').offsetHeight+46+'px');e.scrollIntoView({block:'nearest'})}
function rasterTaste(e){const t=e.key.toLowerCase(),a=document.activeElement;if(a&&/^(SELECT|INPUT|TEXTAREA)$/.test(a.tagName))return false;let k=rahmenKachel();
 if(/^arrow/.test(t)){e.preventDefault();if(a&&a!==document.body)a.blur();const l=[...document.querySelectorAll('.k')];if(!l.length)return true;
  if(!k||!rahmenAn){const oben=document.querySelector('header').offsetHeight,sieht=q=>{const r=q.getBoundingClientRect();return r.bottom>oben+30&&r.top<innerHeight-90};if(!k||!sieht(k))k=l.find(sieht)||l[0]}
  else{const n=rasterNachbar(l,k,t);if(!n)return true;k=n}
  hierR=k.dataset.s;anker=k.viele?k.viele.map(g=>g.s):[hierR];ankerAn=true;rahmenAn=true;zeigen();rahmenZeigen();return true}
 if(!rahmenAn||!k)return false;
 if(t==='enter'||t===' '){if(a&&a.tagName==='BUTTON'&&a.matches(':focus-visible'))return false;e.preventDefault();if(e.repeat)return true;if(a)a.blur();k.querySelector(t===' '?'.w':'.b').click();return true}
 if(t==='escape'){rahmenAn=false;zeigen();return true}return false}
$('raster').addEventListener('pointerdown',()=>{if(rahmenAn){rahmenAn=false;zeigen()}});$('sort').addEventListener('change',e=>e.target.blur());
function serieTaste(e){const t=e.key.toLowerCase(),l=reihe.l,i=l.indexOf(hierS),geh={arrowleft:-1,arrowright:1,arrowup:-spalten,arrowdown:spalten}[t],a=document.activeElement;
 if(a&&a.tagName==='SELECT'){if(t==='s'||t==='escape')a.blur();else if(geh||t===' '||t==='enter')return}
 if(geh){e.preventDefault();let n=i+geh;if(n>=l.length&&t==='arrowdown'&&Math.floor(i/spalten)<Math.floor((l.length-1)/spalten))n=l.length-1;if(n>=0&&n<l.length){hierS=l[n];if(a&&a!==document.body)a.blur();zeigen();zeigeHier()}return}
 if(t==='pageup'||t==='pagedown'){e.preventDefault();$(t==='pageup'?'svor':'snach').click();return}
 if(t===' '){e.preventDefault();if(!e.repeat){if(a)a.blur();um(hierS)}return}if(e.repeat)return;
 if(t==='s'||t==='escape'){e.preventDefault();serieZu()}else if(t==='enter'&&!(a&&a.tagName==='BUTTON')){e.preventDefault();auf(i)}}
addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('dlg').hidden){$('dnein').click();return}
 if(!e.metaKey&&!e.ctrlKey&&!e.altKey&&$('dlg').hidden&&$('nd').hidden&&$('frage').hidden){const t=e.key.toLowerCase(),a=document.activeElement;
  if(reihe&&offen<0){serieTaste(e);return}
  if(offen<0&&rasterTaste(e))return;
  if(offen<0&&t==='s'&&!e.repeat){e.preventDefault();$('gser').click();return}
  if(offen>=0&&t==='s'&&!e.repeat){if($('gser2').disabled){const x=$('gtext').textContent='Dieses Bild gehört zu keiner erkannten Serie.';setTimeout(()=>{if($('gtext').textContent===x)$('gtext').textContent=''},1800)}else $('gser2').click();return}
  if(offen>=0&&t==='enter'&&!(a&&a.tagName==='BUTTON'&&a.matches(':focus-visible'))){e.preventDefault();if(!e.repeat){rahmenAn=true;zu()}return}}
 if(offen<0)return;if(e.key==='Escape')zu();if(e.key==='ArrowLeft')auf(offen-1);if(e.key==='ArrowRight')auf(offen+1);
 if(e.key===' '&&!e.repeat){e.preventDefault();if(document.activeElement)document.activeElement.blur();$('gw').click()}
 if((e.key==='+'||e.key==='='||e.key==='-')&&!e.metaKey&&!e.ctrlKey){e.preventDefault();stufe(e.key!=='-')}
 if(e.key.toLowerCase()==='z'&&!e.repeat&&!e.metaKey&&!e.ctrlKey)$('g1').click();
 if(e.key.toLowerCase()==='i'&&!e.repeat&&!e.metaKey&&!e.ctrlKey)$('gx').click();
 if(e.key.toLowerCase()==='r'&&!e.repeat&&!e.metaKey&&!e.ctrlKey&&!$('gart').hidden)$('gart').querySelector('[aria-pressed=false]').click()});
setInterval(()=>{if(!verbunden&&!liest&&!(job&&job.laeuft))einlesen()},3000);
malen();einlesen();status();
</script></body></html>"""


# ---------- Verzeichnis ansehen (ohne Kamera) ----------
GALERIE = r"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>omdphoto</title>
<style>:root{--bg:#14161a;--fl:#20242b;--li:#343a44;--tx:#f1f3f6;--ls:#a4adba;--ak:#ff9f2e}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:17px/1.45 -apple-system,system-ui,sans-serif}@media (hover:hover) and (pointer:fine){body{font-size:14px}}</style></head><body>
<script>__EXIFJS__</script>
<style>__NDCSS__
#nd{z-index:60}#nd button,.kn{font:inherit;color:inherit;border:0;cursor:pointer;padding:0 14px;min-height:44px;border-radius:10px}#nd .tokens button,#nd .seg2 button{background:none}#nd .tokens button{background:var(--li)}#nd .seg2 button.on{background:var(--ak)}</style>
__NDHTML__
<script>
const $=i=>document.getElementById(i),api=(p,d)=>fetch(p,d?{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify(d)}:{cache:'no-store'}).then(r=>r.json());
const NHIER={immer:true,modell:()=>'',erstes:()=>null,fertig:()=>{},zielneu:async l=>{if(l.eigen!==OMD_EIGEN||l.eigen){await nsichern();location.reload()}else OMD_ZIEL=l.ziel}};
__NDJS__
</script>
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
#gal.ohne #vsterne,#gal.ohne .st,#gal.ohne #gstern,#gal.ohne #gsterne{display:none}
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
#vgl{position:absolute;left:0;width:50%;display:flex;flex-direction:column;gap:6px;padding-right:3px;z-index:1}#vgl[hidden],#vru[hidden]{display:none}#vgl .vp{flex:1 1 0;min-height:0;display:flex;flex-direction:column}#vgl .vpb{flex:1;min-height:0;position:relative;overflow:hidden;touch-action:none}#vgl .vpb img{position:absolute;left:0;top:0;max-width:none;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;pointer-events:none}
#gal .vpu{flex:none;height:30px;display:flex;align-items:center;gap:8px;padding:0 8px;background:var(--fl);color:var(--ls);font-size:13px;white-space:nowrap;overflow:hidden;cursor:pointer;border-radius:6px;box-sizing:border-box}#gal .vpu b{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;color:var(--tx);font-weight:400}#gal .vpu .ss{color:#ffd34d;letter-spacing:-1px}#gal .vpu .sz{flex:1}#gal .vpu.dran{box-shadow:inset 0 0 0 2px var(--ak)}#gal .vpu.dran b{font-weight:700}#gal .vpu .hk{color:var(--ak);font-weight:700}#gal .vpu .lk{color:#ff6b5e}#gal .vpu button{flex:none;min-width:34px;height:26px;border-radius:6px;background:#3a4350;color:var(--tx);font-size:13px;padding:0 7px}
#vru{position:absolute;left:calc(50% + 3px);right:0;z-index:1}#voll.vgl video{left:50%;width:50%}@media(max-width:480px){#gal .vpu{padding:0 4px;gap:4px;font-size:12px}#gal .vpu button{min-width:28px;padding:0 4px}}
#vf{position:absolute;inset:0;overflow:hidden;touch-action:none}
#vf img{position:absolute;left:0;top:0;max-width:none;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;pointer-events:none}
#voll video{position:absolute;inset:80px 0;width:100%;height:calc(100% - 160px);z-index:1}
#vn{font-size:14px;color:#d5dae2;text-align:center}
#gal .zk{font-size:18px;min-width:36px}@media(max-width:999px){#gal .zk{display:none}}
#vt{position:absolute;z-index:3;left:50%;bottom:calc(120px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#000b;border-radius:10px;padding:8px 14px;font-size:14px;max-width:90%}
#vt:empty{display:none}
#vx{position:absolute;z-index:3;top:calc(68px + env(safe-area-inset-top));left:14px;background:#000b;border-radius:12px;padding:10px 14px;font-size:14px;max-width:calc(100% - 28px);pointer-events:none;color:#fff}#vx div{display:flex;justify-content:space-between;gap:18px}#vx span{color:#b9c1cd}#vx b{font-weight:600;text-align:right}
#zaehl{position:absolute;z-index:3;background:#000b;border-radius:12px;padding:10px 14px;font-size:14px;color:#fff;pointer-events:none;max-width:min(340px,calc(100% - 28px));top:calc(68px + env(safe-area-inset-top));right:14px}#gal>#zaehl{position:fixed;z-index:3;top:auto;bottom:calc(var(--bu,60px) + 10px);background:#000d;box-shadow:0 0 0 1px var(--li)}#voll.ganz #zaehl{right:auto;left:calc(12px + env(safe-area-inset-left));top:calc(12px + env(safe-area-inset-top));background:#0008}
#zaehl div{display:flex;justify-content:space-between;gap:18px}#zaehl span{color:#b9c1cd}#zaehl b{font-weight:600;text-align:right;white-space:nowrap}#gal:has(>#zaehl:not([hidden])) .in{margin-bottom:150px}#zaehl .t{display:block;text-align:left;font-weight:700;margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#zaehl .w{color:#ffd34d;font-size:.92em;margin-top:3px}#voll:has(#vx:not([hidden])):has(#zaehl:not([hidden])) :is(#vx,#zaehl){max-width:calc(50% - 18px)}
#gal .zb{font-weight:700;min-width:36px}#gal .fuss .zb{background:var(--li);flex:none}#gal .zb[aria-pressed=true]{background:var(--ak)!important;color:#14161a!important}
#ve[aria-pressed=true]{background:var(--ak)!important;color:#14161a!important;font-weight:700}
.nk{display:none}#vgross svg,#vaus svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;display:block}
#voll .nur{display:none}#voll.ganz .oben,#voll.ganz #vz,#voll.ganz #vm,#voll.ganz #vs,#voll.ganz #vb,#voll.ganz #vl,#voll.ganz #vgross,#voll.ganz #vart{display:none}
#voll.ganz .unten{justify-content:flex-start;gap:6px;padding:2px calc(10px + env(safe-area-inset-left)) calc(2px + env(safe-area-inset-bottom));background:#000}#voll.ganz .unten .kn{min-height:40px;background:none;font-size:15px}
#voll.ganz .nur{display:flex;align-items:center;gap:7px}#gal #voll.ganz #vsterne{bottom:calc(2px + env(safe-area-inset-bottom));z-index:3}#gal #voll.ganz.pur #vsterne{opacity:1;pointer-events:auto}
#voll.ganz #vx{left:auto;right:calc(12px + env(safe-area-inset-right));top:calc(12px + env(safe-area-inset-top));background:#0008}#voll.ganz #vt{bottom:calc(56px + env(safe-area-inset-bottom))}#voll.ganz video{inset:0;height:calc(100% - 44px)}
#vw.an,#vw2.an{background:var(--ak)!important;color:#14161a!important;font-weight:700}
@media(max-width:480px){#voll.ganz .unten .nur{width:auto;min-width:34px;padding:0 5px}#gal #voll.ganz .unten .kn{min-width:34px;padding:0 6px;font-size:14px}#gal #voll.ganz #vsterne button{width:25px}#voll .unten{gap:4px;padding-left:8px;padding-right:8px}#vb,#voll:not(.tonne) #vl,#voll.tonne #vs{display:none}#voll .oben{padding-left:8px;padding-right:8px}#gal #frage .z button{flex:1 1 40%}.nb2{display:none}.nk{display:inline}#gal .kopf.lokal h1{order:-1;flex:1 0 100%}#voll.ganz #ve,#gal #vzahl{display:none}#gal .fuss .zb{order:1;flex:0 0 auto}#gal .kn,#gal .seg button{padding:0 9px;font-size:15px}#gal h1{font-size:16px}#gal .fuss{flex-wrap:wrap;gap:8px}#gal .fuss span{flex:1 0 100%}#gal .fuss button{flex:1 1 auto;white-space:nowrap;padding:0 10px}#gal .in{padding-bottom:calc(140px + env(safe-area-inset-bottom))}#gsterne{bottom:calc(112px + env(safe-area-inset-bottom))}#gal h2{font-size:15px}#gart{order:1}#galle{order:2}#gsort{order:3}#gfilter{order:4}#gal select{flex:1 1 45%;width:45%;min-width:0;padding:0 8px;font-size:14px}#voll .nb{display:none}#voll .unten .kn{min-width:44px}}
#gal .rt{background:#c93a2e!important;color:#fff!important;font-weight:700}#gal .korb svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;display:block}
#gal .b.weg{border-color:#ff6b5e}#gal .b.weg .u{background:#5a231f}#gal .u{align-items:center}#gal .u span{min-width:0;overflow-wrap:anywhere}#gal .u span+span{margin-left:auto}#gal .u .korb{flex:none;width:44px;height:40px;margin:-6px -8px -6px 0;display:grid;place-items:center;color:var(--ls)}#gal .weg .u .korb{color:#fff}
#gal.lok .u{height:48px;display:grid;grid-template-columns:minmax(0,1fr) 44px;grid-template-rows:auto auto;gap:0;align-content:center;line-height:1.3}#gal.lok .u span{grid-column:1;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#gal.lok .u .korb{grid-column:2;grid-row:1/3;align-self:center;margin:0 -8px 0 0}#gal.lok .st{bottom:54px}
/* JPEG/RAW: mit Platz als Umschalter neben EXIF, sonst im Vollbild nur "RAW" und in der grossen Ansicht #vart unten links */
#voll #vj span:first-child{display:none}#voll #vj:disabled{display:none!important}
@media(max-width:619px){#vj[aria-pressed=true]{background:var(--ak)!important;color:#14161a!important;font-weight:700}}
@media(min-width:620px){#voll.ganz #vj:not([hidden]){display:flex!important}#voll.ganz #vj{gap:2px!important;padding:3px!important;background:var(--fl)!important;opacity:1}#voll.ganz #vj span,#voll.ganz #vj span:first-child{display:block;padding:4px 10px;border-radius:7px;color:var(--ls);line-height:1.3}#voll.ganz #vj[aria-pressed=false] span:first-child,#voll.ganz #vj[aria-pressed=true] span:last-child{background:#59636f;color:#fff;font-weight:700}#voll.ganz #vj:disabled[aria-pressed=false] span:last-child,#voll.ganz #vj:disabled[aria-pressed=true] span:first-child{opacity:.35;text-decoration:line-through}}
@media(min-width:900px){#voll:not(.ganz) #vj:not([hidden]){display:flex!important;align-items:center}#gal #vart{display:none}#voll #vj{gap:2px!important;padding:3px!important;background:var(--fl)!important;opacity:1}#voll #vj span,#voll #vj span:first-child{display:block;padding:4px 10px;border-radius:7px;color:var(--ls);line-height:1.3}#voll #vj[aria-pressed=false] span:first-child,#voll #vj[aria-pressed=true] span:last-child{background:#59636f;color:#fff;font-weight:700}#voll #vj:disabled[aria-pressed=false] span:last-child,#voll #vj:disabled[aria-pressed=true] span:first-child{opacity:.35;text-decoration:line-through}}
#gbk{display:flex;align-items:center;gap:7px}#gbk svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}#gbk[aria-expanded=true]{background:var(--li)!important;box-shadow:inset 0 0 0 1px var(--ak)}
#gal{--bb:clamp(160px,var(--bw,min(320px,38vw)),min(600px,100vw - 340px))}
#gtrenn{position:fixed;left:calc(var(--bb) - 3px);top:var(--bo,60px);bottom:var(--bu,60px);width:11px;z-index:1;cursor:col-resize;touch-action:none;display:none}#gal.baum #gtrenn{display:block}#gtrenn::after{content:'';position:absolute;left:1px;top:0;bottom:0;width:3px;background:transparent;transition:background .12s}
#gtrenn:hover::after,#gtrenn:focus-visible::after,#gtrenn.zieht::after{background:var(--ak)}#gtrenn:focus{outline:0}#gal.zieht{cursor:col-resize;user-select:none;-webkit-user-select:none}@media(pointer:coarse){#gtrenn{width:22px;left:calc(var(--bb) - 6px)}#gtrenn::after{left:4px;background:var(--li)}}#gbaum{position:fixed;left:0;top:var(--bo,60px);bottom:var(--bu,60px);width:var(--bb);z-index:1;overflow:auto;background:var(--bg);border-right:1px solid var(--li);padding:8px 8px 24px calc(8px + env(safe-area-inset-left));overscroll-behavior:contain}
#gal.baum .in{padding-left:calc(var(--bb) + 14px)}#gbaum ul{list-style:none;margin:0;padding:0 0 0 16px}#gbaum>ul{padding:0}#gbaum .r{display:flex;align-items:center}#gbaum .p{flex:none;width:34px;min-height:42px;color:var(--ls);transition:transform .12s}#gbaum .p[aria-expanded=true]{transform:rotate(90deg)}#gbaum .p.leer{visibility:hidden}
#gbaum .n{flex:1;min-width:0;min-height:42px;padding:4px 10px;border-radius:8px;text-align:left;overflow-wrap:anywhere}#gbaum .n small{color:var(--ls);margin-left:6px}#gbaum .n[aria-current]{background:var(--ak);color:#14161a;font-weight:700}#gbaum .n[aria-current] small{color:inherit}#gbaum .hoch{min-height:42px;padding:4px 10px;color:var(--ls)}#gbaum p{margin:4px 10px;color:var(--ls);font-size:14px}
@media(max-width:619px){#gal.baum #gtrenn{display:none}#gal{--bb:100%}#gal.baum .in{padding-left:14px}}
@media(hover:hover){#gbaum .n:not([aria-current]):hover{background:var(--fl)}}
.sicon{display:grid;place-items:center}#gal .sicon{padding:0 11px}.sicon svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linejoin:round;display:block}#gal .sicon:disabled{opacity:.35;cursor:default}#gal #szu,#gstap[aria-pressed=true],#voll .sicon[aria-pressed=true]{background:var(--ak)!important;color:#14161a!important;font-weight:700}#voll:not(.ganz) #vser2{display:none}
#gal .b.stapel{margin:7px 7px 0 0;box-shadow:3px -3px 0 -1px var(--bg),3px -3px 0 0 #59636f,6px -6px 0 -1px var(--bg),6px -6px 0 0 #454e59}#gal:not(.lok) .b.stapel .u{display:block}#gal .b.stapel .u span{display:block;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#gal .b.stapel .u span:first-child{color:var(--tx);font-weight:600}
${SERIE_CSS}
@media(max-width:619px){#voll.ganz #vser2{display:none}}
#gal .b{scroll-margin:calc(var(--bo,60px) + 46px) 0 calc(var(--bu,60px) + 12px)}#gal .b.hier{outline:3px solid #fff;outline-offset:1px}
#gal .knr{display:flex;gap:8px}#gal .knr .kn{min-width:44px;display:grid;place-items:center}#voll .nur.korb,#voll .nur.haken{padding:0;width:44px;justify-content:center}
#frage{position:fixed;inset:0;z-index:50;background:#000b;display:grid;place-items:center;padding:16px;color:var(--tx)}#frage>div{background:var(--fl);border-radius:18px;padding:20px;width:100%;max-width:440px;max-height:100%;overflow:auto}#frage h2{font-size:20px;margin:0 0 8px}#frage p{margin:0 0 10px;color:var(--ls);white-space:pre-line;overflow-wrap:anywhere}#frage p.warn{color:#ffd34d}
#frage label{display:flex;align-items:center;gap:12px;min-height:48px;padding:4px 12px;border-radius:10px}#frage label:has(:checked){background:var(--li)}#frage label input{width:20px;height:20px;accent-color:var(--ak);flex:none}#frage label small{display:block;color:var(--ls)}
#frage .z{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}#frage .z button{flex:1 1 auto;min-height:50px;background:var(--li);padding:0 14px;border-radius:12px}#frage .z .ja{background:var(--ak);color:#14161a;font-weight:700}#frage button:focus-visible{outline:3px solid #fff;outline-offset:2px}#frage .breit{width:100%;margin-top:8px;background:var(--li)}
@media (hover:hover) and (pointer:fine){/* Maus und Trackpad: Groessen wie in FotoDownload */
#gal{font-size:14px}#gal h1{font-size:15px}#gal .kopf{padding:8px 14px}#gal .kn{min-height:34px;padding:0 12px}#gal .seg button{min-height:28px;padding:0 11px}#gal select{font-size:13px;min-height:34px;padding:0 8px}
#gal h2{font-size:14.5px}#gal .tag{margin:14px 0 6px}#gal .tag button{min-height:28px;font-size:13px}#gal .w{width:40px;height:40px}#gal .w i{width:22px;height:22px;font-size:13px;line-height:18px}
#gal .u{font-size:12px;padding:5px 8px}#gal:not(.lok) .u,#gal:not(.lok) .b.stapel .u{display:block;line-height:1.3}#gal:not(.lok) .u span{display:block;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#gal:not(.lok) .st{bottom:48px!important}#gal.lok .u{height:42px;grid-template-columns:minmax(0,1fr) 38px}#gal .u .korb{width:38px;height:34px}#gal .korb svg{width:17px;height:17px}#gal .st{font-size:12px;bottom:32px}#gal.lok .st{bottom:48px}
#gbk svg{width:16px;height:16px}#gbaum{font-size:13px}#gbaum .p,#gbaum .n,#gbaum .hoch{min-height:28px}#gbaum .p{width:24px}#gbaum .n{padding:3px 8px}#gbaum p{font-size:12px}
#gal .fuss{padding:9px 14px;gap:9px}#gal .fuss span,#gbar{font-size:12.5px}#gal .fuss button{min-height:36px!important}#gal .haupt{padding:0 16px;border-radius:10px}#gsterne{font-size:12.5px;bottom:64px}#gal .zeile button{width:36px;height:36px;font-size:21px;line-height:36px}
#voll .l{padding:8px 14px}#vn,#vx,#vt,#zaehl{font-size:12.5px}#gal .knr .kn{min-width:36px}#vgross svg,#vaus svg{width:17px;height:17px}#vx,#zaehl{top:58px;padding:8px 12px}#vt{bottom:96px}
#gal #vsterne{bottom:52px}#gal #vsterne button{width:26px;height:32px;font-size:15px;line-height:32px}#gal #vart{bottom:54px}#gal #vart button{min-height:26px;font-size:12.5px}
#voll.ganz .unten{padding-top:2px;padding-bottom:2px}#voll.ganz .unten .kn{min-height:32px;font-size:13px}#voll .nur.korb,#voll .nur.haken{width:36px}
#gal #frage h2{font-size:17px}#frage p{margin-bottom:8px}#frage label{min-height:40px}#frage label input{width:16px;height:16px}#frage label small{font-size:12px}#frage .z button{min-height:38px;border-radius:10px}#frage .breit{min-height:36px}
}
</style>
<div class="kopf"><button class="kn" id="gheim" hidden>‹ Übersicht</button><button class="kn" id="gbk" aria-expanded="false" aria-controls="gbaum" title="Verzeichnisbaum ein- und ausblenden (Taste T)" aria-label="Verzeichnisbaum"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4v14h6M4 9h6M13 6.5h7v5h-7zM13 15.5h7v5h-7z"/></svg><span class="nb2">Ordner</span></button><h1>Bilder</h1><button class="kn" id="gwechsel" aria-label="Verzeichnis wechseln" hidden><span class="nb2">Verzeichnis wechseln</span><span class="nk">Wechseln</span></button><input type="file" id="mehr" webkitdirectory multiple><label class="kn" for="mehr" id="mehrl">＋ Ordner</label><button class="kn" id="geinst" aria-label="Einstellungen">⚙︎</button><button class="kn" id="gzurueck">Schließen</button>
<button class="kn sicon" id="gser" disabled aria-label="Serienbildansicht" title="Keine Serienbilder gefunden"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><button class="kn" id="gstap" aria-pressed="true" title="Serien in der Übersicht als Stapel zeigen" hidden>Stapel</button>
<div class="seg" id="gart"><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button><button data-v="alles">Alles</button></div>
<select id="gsort" aria-label="Sortierung"><option value="datum-ab">Aufnahme: neueste zuerst</option><option value="datum-auf">Aufnahme: älteste zuerst</option><option value="name-auf">Name: aufsteigend</option><option value="name-ab">Name: absteigend</option></select>
<select id="gfilter" aria-label="Welche Bilder"></select>
<button class="kn" id="galle">Alle markieren</button><div id="gbar" role="status" style="order:9" hidden><span></span><i><b></b></i></div></div>
<nav id="gbaum" aria-label="Verzeichnisse" hidden></nav><div id="gtrenn" role="separator" aria-orientation="vertical" aria-label="Breite des Verzeichnisbaums" tabindex="0" title="Ziehen: Breite ändern. Doppelklick: zurücksetzen."></div><div class="in" id="gin"></div>
<div class="fuss"><button class="kn zb" id="gzahl" aria-pressed="false" aria-label="Bilder zählen">#</button><span id="ginfo" role="status"></span><button class="kn" id="gstern" style="background:var(--li);min-height:48px">★ Sterne</button><button class="kn" id="gfoto" style="background:var(--li);min-height:48px" hidden>Fotos-App</button><button class="kn" id="gfdl" style="background:var(--li);min-height:48px" hidden>Mit FotoDownload laden</button><button class="kn" id="gbearb" style="background:var(--li);min-height:48px" hidden>Bearbeiten</button><button class="kn" id="gladen" style="background:var(--li);min-height:48px" hidden>Laden …</button><button class="kn" id="gweg" style="background:var(--li);min-height:48px" hidden>Löschen …</button><button class="haupt" id="gteil">Teilen …</button></div>
<div id="gsterne" hidden>Sterne für die markierten Bilder<div class="zeile"></div><button class="kn" id="gkeine">Sterne entfernen</button></div>
<div id="serie" role="region" aria-label="Serienbildansicht" hidden><div class="sob"><button class="kn sicon" id="szu" aria-pressed="true" aria-label="Serienbildansicht beenden" title="Zurück zur normalen Ansicht (Taste S)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><select id="szahl" aria-label="Bilder auf dem Bildschirm" title="So viele Bilder passen ohne Scrollen auf den Bildschirm"></select>
<button class="kn" id="svor" aria-label="Vorige Serie">‹</button><div id="sname" role="status"></div><button class="kn" id="snach" aria-label="Nächste Serie">›</button><button class="kn" id="srest" hidden>Rest zum Löschen</button><button class="kn" id="sweg" hidden>Löschen …</button></div><div id="sm"></div></div>
<div id="voll" hidden><div id="vgl" hidden></div><div id="vf"><img id="vi" alt=""></div><div id="vru" class="vpu" hidden></div><video id="vv" controls playsinline hidden></video><div id="vt" role="status"></div><div id="vx" hidden></div><div id="vsterne" class="zeile"></div><div id="vart" class="seg" hidden><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button></div>
<div class="l oben"><button class="kn" id="vzu">Schließen</button><div id="vn"></div><div class="knr"><button class="kn sicon" id="vser" disabled aria-label="Serienbildansicht"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><button class="kn korb" id="vd" aria-label="Zum Löschen markieren" hidden><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/></svg></button><button class="kn" id="vw">Markieren</button></div></div>
<div class="l unten"><button class="kn" id="vz" aria-label="Zurück">‹<span class="nb"> Zurück</span></button><button class="kn nur" id="vaus" aria-label="Vollbild beenden"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg><span class="nb">Vollbild</span></button><button class="kn nur sicon" id="vser2" disabled aria-label="Serienbildansicht"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10h12v10H3zM6 10V7h12v10h-3M9 7V4h12v10h-3"/></svg></button><button class="kn nur haken" id="vw2" aria-label="Markieren">✓</button><button class="kn nur korb" id="vd2" aria-label="Zum Löschen markieren" hidden><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/></svg></button><button class="kn zk" id="vminus" aria-label="Kleiner">−</button><button class="kn" id="v1" title="Echte Pixel oder ganzes Bild (Taste Z)">1:1</button><button class="kn zk" id="vplus" aria-label="Größer">+</button><button class="kn" id="ve" aria-pressed="false">EXIF</button><button class="kn zb" id="vzahl" aria-pressed="false" aria-label="Bilder zählen">#</button><button class="kn nur" id="vj" aria-pressed="false" aria-label="RAW statt JPEG zeigen" hidden><span>JPEG</span><span>RAW</span></button><button class="kn sicon" id="vp" aria-pressed="false" aria-label="Vergleichen"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h8v6H3zM3 13h8v6H3zM13 5h8v14h-8z"/></svg></button><button class="kn" id="vgross" aria-label="Vollbild"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button><button class="kn" id="vb">Bearbeiten</button><button class="kn" id="vs">Teilen</button><button class="kn" id="vl" hidden>Löschen …</button><button class="kn" id="vm" aria-label="Weiter"><span class="nb">Weiter </span>›</button></div></div>`;
document.body.append(h);
const $ = i => document.getElementById(i);
const ARTEN = {JPG: 'jpg', JPEG: 'jpg', ORF: 'raw', ORI: 'raw', NEF: 'raw', NRW: 'raw', CR2: 'raw', CR3: 'raw', ARW: 'raw', SR2: 'raw', RAF: 'raw', RW2: 'raw', RWL: 'raw', PEF: 'raw', SRW: 'raw', DNG: 'raw', MOV: 'film', MP4: 'film'};
let pins = [], aktiv = -1;   // Vergleichen: [{g, ...}] links; aktiv = welches davon ausgewaehlt ist, -1 = das rechte
let gruppen = [], art = 'jpg', wahl = new Set(), tonne = new Set(), nur = '', offen = -1, meldung = '';
const mb = b => (b / 1e6).toLocaleString('de-DE', {maximumFractionDigits: b < 1e7 ? 1 : 0}) + ' MB';
const dateien = g => g.d.filter(x => art === 'alles' || x.art === art);
let foto = '', liste = [], sort = 'datum-ab', ab = 0, lauf = 0, stand = '', veraltet = false;
try { const w = localStorage.getItem('omdphoto-sort'); if (/^(datum|name)-(auf|ab)$/.test(w)) sort = w; } catch (e) {}
const sichtbar = () => liste;   // Reihenfolge bleibt stehen, bis neu gemalt wird
const nachName = (a, b) => a.name.localeCompare(b.name, 'de', {numeric: true}) || a.s.localeCompare(b.s);
let hierR = null, rahmenAn = false;   // Bild mit dem Rahmen in der Uebersicht; sichtbar nur beim Arbeiten mit der Tastatur
let reihe = null;   // gezeigte Serie
let zweig = '';   // nur beim direkten Oeffnen: gewaehlter Ordner aus dem Baum
const weg0 = g => g.s.slice(g.s.indexOf(':') + 1, g.s.lastIndexOf('/'));
function ordnen() {
  if (reihe) { liste = reihe.l.filter(g => g.d.length); return; }   // in der Serienansicht gehoert auch das Blaettern nur zur Serie
  const [was, wie] = sort.split('-'), v = wie === 'ab' ? -1 : 1;
  liste = gruppen.filter(g => dateien(g).length && (!zweig || (weg0(g) + '/').startsWith(zweig + '/')) && (!ab || (g.sterne || 0) >= ab) && (!nur || (nur === 'm' ? wahl : tonne).has(g.s)));
  liste.sort((a, b) => v * (was === 'name' ? nachName(a, b) : (a.tag < b.tag ? -1 : a.tag > b.tag ? 1 : a.zeit && b.zeit && a.zeit !== b.zeit ? (a.zeit < b.zeit ? -1 : 1) : nachName(a, b))));
}

// ---- Markieren: ein Bild ist markiert oder zum Loeschen markiert, nie beides. Das Programm merkt es sich. ----
const MARKEN = window.OMD_MARKEN || {};
const stand0 = x => [x.f.webkitRelativePath, x.f.size, x.f.lastModified];
function markeSenden(l) {
  if (!LOKAL || !l.length) return;
  ruf('/api/marken', {aend: l.flatMap(g => g.d.map(x => { const [p, n, ms] = stand0(x); return [p, tonne.has(g.s) ? 'l' : wahl.has(g.s) ? 'm' : null, n, ms]; }))}).catch(() => { meldung = 'Markierungen konnten nicht gespeichert werden.'; zeigen(); });
}
function markeHolen(g) {   // Loeschen gilt nur, wenn jede Datei des Bildes so markiert wurde
  const w = g.d.map(x => { const [p, n, ms] = stand0(x), m = MARKEN[p]; return m && m[1] === n && m[2] === ms ? m[0] : ''; });
  if (w.every(x => x === 'l')) tonne.add(g.s); else if (w.includes('m')) wahl.add(g.s);
}
function markieren(l, wie) {   // wie: 'm', 'l' oder '' (keine Markierung)
  for (const g of l) { wahl.delete(g.s); tonne.delete(g.s); if (wie) (wie === 'm' ? wahl : tonne).add(g.s); }
  if (nur) veraltet = true;
  meldung = ''; zeigen(); markeSenden(l);
}
const kurz = t => { if (reihe && offen < 0) { meldung = t; zeigen(); setTimeout(() => { if (meldung === t) { meldung = ''; zeigen(); } }, 3000); return; } $('vt').textContent = t; setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 1500); };
function tonneUm(g) {
  if (!LOKAL) { kurz('Löschen geht nur, wenn das Verzeichnis mit ' + (/Macintosh/.test(navigator.userAgent) && !(navigator.maxTouchPoints > 1) ? 'der Mac-App' : 'a-Shell') + ' geöffnet ist.'); return; }
  markieren([g], tonne.has(g.s) ? '' : 'l');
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
  const fremd = x.art === 'raw' && !OM_RAW.test(x.f.name), i = fremd ? await rawInfo(x.f) : null, b = fremd ? null : await lesen(x.f), r = fremd ? i.r : exifLesen(b.buffer), w = (r.wann || '').match(/^(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d)/);
  if (w && +w[1]) { g.zeit = w[1] + '-' + w[2] + '-' + w[3] + ' ' + w[4]; g.tag = g.zeit.slice(0, 10); }
  g.ms = w ? Date.parse(w[1] + '-' + w[2] + '-' + w[3] + 'T' + w[4]) + (r.sub ? Math.round(1000 * ('0.' + r.sub.replace(/\D/g, ''))) : 0) : 0; g.fein = !!r.sub; g.reihe = r.reihe; g.verrechnet = r.verrechnet; g.kam = r.kamera;   // fuer die Serienerkennung
  g.eigen = fremd ? Math.min(5, r.sterne || 0) : sterneAus(b, r); const m = gemerkt(g); if (g.sterne === undefined) g.sterne = m === null ? g.eigen : m;
  if (!g.mini) {
    const v = fremd ? i.klein && new Uint8Array(await x.f.slice(i.klein[0], i.klein[0] + i.klein[1]).arrayBuffer()) : r.mini ? b.slice(r.mini[0], r.mini[0] + r.mini[1]) : x.art === 'raw' ? jpegIn(b) : null;
    if (v) g.mini = URL.createObjectURL(new Blob(mitDrehung(v, r.dreh), {type: 'image/jpeg'}));
  }
  return r;
})().catch(e => { g.gelesen = null; throw e; }));
// Kopien mit den vergebenen Sternen vorbereiten, damit Teilen sofort aus dem Tipp heraus geht
async function vorbereiten(g) {
  const n = g.sterne || 0; if (g.kopieFuer === n) return;
  for (const x of g.d) {
    if (x.art === 'film') continue;
    if (x.art === 'raw' && !OM_RAW.test(x.f.name)) { x.neu = null; x.ohne = n !== (g.eigen || 0); continue; }   // RAW anderer Hersteller bleibt immer unveraendert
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
        if (wahl.has(g.s) || tonne.has(g.s)) markeSenden([g]);   // Groesse und Zeit haben sich geaendert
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
    const s = (Date.now() - t0) / 1000, rest = s / da * (l.length - da); stand = [da, l.length, s > 3 && rest > 5 ? ', noch etwa ' + (rest > 90 ? Math.round(rest / 60) + ' Minuten' : Math.ceil(rest / 5) * 5 + ' Sekunden') : '']; balken(); serienSpaeter(); } };
  stand = [0, l.length, '']; balken(); await Promise.all([arbeit(), arbeit(), arbeit(), arbeit()]);
  if (n !== lauf || h.hidden) return; stand = ''; balken(); serienFinden();
  if (offen >= 0 || reihe) veraltet = true; else if (sort.startsWith('datum') || ab || serien.length) neuOrdnen();
}
// Fortschritt: erst Aufnahmedaten aller Bilder, sonst die sichtbaren Vorschaubilder
let balkenBild = 0, kommt = false, nummer = 0;
function balken() {
  zaehlenBald(); if (balkenBild) return;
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
  const kennung = x => LOKAL ? x.webkitRelativePath : x.name + '|' + x.size + '|' + x.lastModified, schon = new Set(dazu ? gruppen.flatMap(g => g.d.map(x => kennung(x.f))) : []);
  const alt = new Map(LOKAL && dazu ? gruppen.map(g => [g.s, g]) : []), nr = LOKAL ? 1 : ++nummer, m = new Map(), z = n => String(n).padStart(2, '0');
  for (const f of neue) {
    const p = f.name.match(/^([^.].*)\.([^.]+)$/), a = p && ARTEN[p[2].toUpperCase()];
    if (!a || schon.has(kennung(f))) continue;
    const teile = (f.webkitRelativePath || '').split('/'), ordner = (teile.length > 1 ? teile[teile.length - 2] : '').replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3');
    if (teile.some(q => q === '@eaDir' || q === '#recycle')) continue;   // Hilfsordner von Synology
    const t = new Date(f.lastModified), tag = /^(19|20)\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(ordner) ? ordner : t.getFullYear() + '-' + z(t.getMonth() + 1) + '-' + z(t.getDate());
    const s = nr + ':' + teile.slice(0, -1).join('/') + '/' + p[1];
    const da = alt.get(s);
    if (da) {   // RAW und JPEG kamen in verschiedenen Abrufen: ein Bild, eine Kachel
      wahl.delete(s); tonne.delete(s); da.d.push({f, art: a, ext: p[2].toUpperCase()}); markeHolen(da);
      if (da.klein) URL.revokeObjectURL(da.klein); if (da.mini) URL.revokeObjectURL(da.mini);
      da.klein = da.mini = da.gelesen = null; da.fertig = da.ohneBild = false; continue;
    }
    if (!m.has(s)) m.set(s, {s, name: p[1], tag, d: []});
    m.get(s).d.push({f, art: a, ext: p[2].toUpperCase()});
  }
  const vorher = gruppen.length;
  if (dazu) { gruppen.push(...m.values()); if (!still) meldung = m.size ? m.size.toLocaleString('de-DE') + (m.size === 1 ? ' Bild' : ' Bilder') + ' dazugekommen.' : 'In diesem Ordner sind keine weiteren Bilder.'; }
  else {
    for (const g of gruppen) { if (g.klein) URL.revokeObjectURL(g.klein); if (g.mini) URL.revokeObjectURL(g.mini); }
    blickfeld.clear(); zeiten = []; gruppen = [...m.values()]; wahl.clear(); tonne.clear(); meldung = ''; ab = 0; nur = ''; zweig = ''; reihe = null; serien = []; $('serie').hidden = true; serienKnopf(); $('gfilter').value = '0'; $('gsort').value = sort;
  }
  stand = ''; lauf++;
  for (const g of m.values()) { const n = gemerkt(g); if (n !== null) g.sterne = n; if (LOKAL) markeHolen(g); }
  if (!vorher || !dazu) art = gruppen.some(g => g.d.some(x => x.art === 'jpg')) ? 'jpg' : 'alles';
  h.hidden = false; document.body.style.overflow = 'hidden';
  if (offen >= 0 || reihe) veraltet = true; else if (dazu) neuOrdnen(); else { h.scrollTop = 0; malen(); }
  alleLesen(); balken();   // auch fuer die Serienerkennung
  if (!LOKAL) { $('gbk').hidden = !baumOben().length; if (!$('gbk').hidden && baumAn()) baumZeigen(true); else baumZeigen(false, true); }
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
  jpegOrt = beste ? beste[0] : 0; return beste && b.slice(beste[0], beste[1]);
}
let jpegOrt = 0;   // wo jpegIn zuletzt fuendig wurde
/*RAW-ANFANG*/
// RAW anderer Hersteller: eingebettete Vorschau und Aufnahmedaten gezielt lesen, statt die ganze Datei zu durchsuchen.
// Ergebnis {r: Aufnahmedaten wie exifLesen, gross: [Anfang, Laenge], klein: [Anfang, Laenge]}; Stellen in der Datei, null = nichts gefunden.
const OM_RAW = /\.(orf|ori)$/i;
async function rawInfo(f) {
  const KOPF = 262144, lies = async (o, l) => o < 0 || o >= f.size || l <= 0 ? new Uint8Array(0) : o + l <= kopf.length ? kopf.subarray(o, o + l) : new Uint8Array(await f.slice(o, Math.min(f.size, o + l)).arrayBuffer());
  const kopf = new Uint8Array(await f.slice(0, KOPF).arrayBuffer()), sicht = b => new DataView(b.buffer, b.byteOffset, b.byteLength), v = sicht(kopf), wort = (b, o, l) => String.fromCharCode(...b.subarray(o, o + l)), funde = []; let r = {};
  const fund = (o, l) => { if (o > 0 && l > 1000 && o + l <= f.size && !funde.some(x => x[0] === o)) funde.push([o, l]); };
  const exifBei = async o => { const b = (await lies(o, KOPF)).slice(), e = exifLesen(b.buffer); if (e.mini) fund(o + e.mini[0], e.mini[1]); delete e.mini; delete e.sterneOrt; return e; };
  const dazu = e => { for (const k in e) if (r[k] === undefined || r[k] === null || r[k] === '') r[k] = e[k]; };
  if (kopf.length < 100) return {r, gross: null, klein: null};
  if (wort(kopf, 0, 15) === 'FUJIFILMCCD-RAW') { const o = v.getUint32(84), l = v.getUint32(88); fund(o, l); r = await exifBei(o); }
  else if (wort(kopf, 4, 7) === 'ftypcrx') {   // Canon CR3: Kaesten wie in einem Film
    const kaesten = async (von, bis, tu) => { for (let o = von; o + 8 <= bis;) { const k = await lies(o, 32); if (k.length < 8) return; const d = sicht(k); let l = d.getUint32(0), h = 8; if (l === 1 && k.length >= 16) { l = Number(d.getBigUint64(8)); h = 16; } if (!l) l = bis - o; if (l < h) return; await tu(wort(k, 4, 4), o + h, o + l, k.subarray(h)); o += l; } };
    const tiff = async (a, z) => { const b = (await lies(a, z - a)).slice(); return exifLesen(b.buffer); }; let spur = null;
    const tief = async (art, a, z, b) => {
      if (['moov', 'trak', 'mdia', 'minf', 'stbl'].includes(art)) { if (art === 'trak') spur = {}; await kaesten(a, z, tief); if (art === 'trak' && spur.o && spur.l && spur.jpg) fund(spur.o, spur.l); }
      else if (art === 'uuid') { const id = b[0]; if (id === 0x85) await kaesten(a + 16, z, tief); else if (id === 0xea) await kaesten(a + 24, z, tief); }
      else if (art === 'CMT1') dazu(await tiff(a, z)); else if (art === 'CMT2') { const e = await tiff(a, z); delete e.kamera; delete e.dreh; for (const k in e) if (e[k] !== null && e[k] !== '') r[k] = e[k]; }
      else if (art === 'PRVW') { const d = sicht(await lies(a, 16)); fund(a + 16, d.getUint32(12)); } else if (art === 'THMB') { const d = sicht(await lies(a, 16)); fund(a + 16, d.getUint32(8)); }
      else if (spur && art === 'stsz') { const d = sicht(await lies(a, 16)); spur.l = d.getUint32(4) || (d.byteLength >= 16 ? d.getUint32(12) : 0); }
      else if (spur && art === 'co64') { const d = sicht(await lies(a, 16)); spur.o = Number(d.getBigUint64(8)); }
      else if (spur && art === 'stsd') spur.jpg = true;
    };
    await kaesten(0, f.size, tief);
  } else if (v.getUint16(0) === 0x4949 || v.getUint16(0) === 0x4D4D) {   // alle uebrigen bauen auf TIFF auf
    r = await exifBei(0); const le = v.getUint16(0) === 0x4949, weite = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 13: 4}, gesehen = new Set(), offen = [v.getUint32(4, le)];
    while (offen.length && gesehen.size < 40) {
      const o = offen.shift(); if (!o || gesehen.has(o) || o + 6 > f.size) continue; gesehen.add(o);
      const z = await lies(o, 2); if (z.length < 2) continue; const n = sicht(z).getUint16(0, le); if (!n || n > 600) continue;
      const b = await lies(o + 2, 12 * n + 4), d = sicht(b), m = new Map(); if (b.length < 12 * n) continue;
      for (let i = 0; i < n; i++) m.set(d.getUint16(12 * i, le), {typ: d.getUint16(12 * i + 2, le), l: d.getUint32(12 * i + 4, le), p: 12 * i + 8});
      const werte = async t => { const e = m.get(t); if (!e || !weite[e.typ] || e.l > 64 && t !== 0x14A) return []; const g = weite[e.typ] * e.l, w = g <= 4 ? b.subarray(e.p, e.p + 4) : await lies(d.getUint32(e.p, le), Math.min(g, 256)), x = sicht(w), a = []; for (let i = 0; i < e.l && (i + 1) * weite[e.typ] <= w.length; i++) a.push(e.typ === 3 ? x.getUint16(2 * i, le) : x.getUint32(4 * i, le)); return a; };
      if (b.length >= 12 * n + 4) offen.push(d.getUint32(12 * n, le)); offen.push(...await werte(0x14A));
      const [jo] = await werte(0x201), [jl] = await werte(0x202); if (jo && jl) fund(jo, jl);
      const [druck] = await werte(0x103), so = await werte(0x111), sl = await werte(0x117); if ((druck === 6 || druck === 7) && so.length === 1 && sl.length === 1) fund(so[0], sl[0]);
      const pan = m.get(0x2E); if (pan && pan.l > 1000) { const p = d.getUint32(pan.p, le); fund(p, pan.l); dazu(await exifBei(p)); }   // Panasonic und Leica: JpgFromRaw
    }
  }
  // Was ist es wirklich? Verlustfreies JPEG (SOF3) sind Rohdaten, das kann kein Browser zeigen.
  const masse = async ([o, l]) => { let p = 2; const a = await lies(o, 2); if (a[0] !== 0xFF || a[1] !== 0xD8) return 0;
    for (let i = 0; i < 60 && p < l; i++) { const s = await lies(o + p, 10); if (s.length < 10 || s[0] !== 0xFF) return 0; if (s[1] === 0xFF) { p++; continue; } if (s[1] >= 0xC0 && s[1] <= 0xC2) return (s[5] * 256 + s[6]) * (s[7] * 256 + s[8]); if (s[1] >= 0xC3 && s[1] <= 0xCF && s[1] !== 0xC4 && s[1] !== 0xC8 && s[1] !== 0xCC || s[1] === 0xDA) return 0; p += 2 + s[2] * 256 + s[3]; } return 0; };
  const gut = []; for (const x of funde) { const g = await masse(x); if (g) gut.push([g, x]); } gut.sort((a, b) => b[0] - a[0]);
  if (!gut.length) { const b = new Uint8Array(await f.slice(0, 6e6).arrayBuffer()), j = jpegIn(b); if (j) { const o = jpegOrt; gut.push([1, [o, j.length]]); } }
  const gross = gut.length ? gut[0][1] : null, klein = (gut.filter(x => x[0] >= 15000 && x[1][1] < 400000).pop() || [])[1] || null;
  if (gross && !(r.wann && r.kamera)) dazu(await exifBei(gross[0]));
  return {r, gross, klein};
}
/*RAW-ENDE*/
async function rawVorschau(f) { const v = jpegIn(new Uint8Array(await f.slice(0, 6e6).arrayBuffer())); return v && new Blob([v], {type: 'image/jpeg'}); }
// JPEG-Daten mit eingesetzter Drehung (fuer Vorschauen ohne eigene Angabe)
const drehKopf = d => new Uint8Array([0xFF, 0xD8, 0xFF, 0xE1, 0, 34, 69, 120, 105, 102, 0, 0, 73, 73, 42, 0, 8, 0, 0, 0, 1, 0, 0x12, 1, 3, 0, 1, 0, 0, 0, d, 0, 0, 0, 0, 0, 0, 0]);
function mitDrehung(v, d) {
  if (!(d > 1 && d < 9) || exifLesen(v.slice(0, 70000).buffer).dreh) return [v];
  const s = teileVon(v).length ? (() => { let p = 2; while (p + 9 < v.length && v[p] === 0xFF) { if (v[p + 1] >= 0xC0 && v[p + 1] <= 0xC3) return [v[p + 7] * 256 + v[p + 8], v[p + 5] * 256 + v[p + 6]]; p += 2 + v[p + 2] * 256 + v[p + 3]; } return [1, 0]; })() : [1, 0];
  return s[1] > s[0] ? [v] : [drehKopf(d), v.subarray(2)];
}
// Die eingebettete Vorschau kennt die Drehung nicht: aus dem Kopf des ORF uebernehmen
async function drehen(vorschau, f, d) {
  if (!vorschau) return vorschau;
  if (d === undefined) d = exifLesen(await f.slice(0, 262144).arrayBuffer()).dreh;
  if (!(d > 1 && d < 9)) return vorschau;
  if (exifLesen(await vorschau.slice(0, 70000).arrayBuffer()).dreh) return vorschau;
  const i = new Image(), u = URL.createObjectURL(vorschau); i.src = u;
  try { await i.decode(); if (i.naturalHeight > i.naturalWidth) return vorschau; } finally { URL.revokeObjectURL(u); }
  return new Blob([drehKopf(d), vorschau.slice(2)], {type: 'image/jpeg'});
}
async function bild(g, raw) {
  const j = g.d.find(x => x.art === 'jpg'), r = g.d.find(x => x.art === 'raw');
  if (j && !(raw && r)) return {blob: j.f, voll: true};
  if (r && !OM_RAW.test(r.f.name)) { const i = await rawInfo(r.f); if (!i.gross) return {blob: null}; return {blob: await drehen(new Blob([await r.f.slice(i.gross[0], i.gross[0] + i.gross[1]).arrayBuffer()], {type: 'image/jpeg'}), r.f, i.r.dreh), voll: false}; }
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
    const g = [...blickfeld].find(q => !q.klein && !q.ohneBild && !(q.mini && langsam())); if (!g || h.hidden || offen >= 0 || reihe) break;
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
const KORB = $('vd').innerHTML, STUFE = 300; let blick, wache, gezeichnet = 0, weiter = () => {};
function malen(anzahl = 0) {
  if (reihe) { matrixMalen(); return; }
  ordnen(); const nurName = sort.startsWith('name');
  for (const b of $('gart').children) b.setAttribute('aria-pressed', b.dataset.v === art);
  if (blick) blick.disconnect(); if (wache) wache.disconnect();
  blickfeld.clear(); for (const g of gruppen) g.o = g.stern = null;
  const stapel = new Map();   // Serie -> ihre Bilder in dieser Ansicht; gefilterte Ansichten zeigen jedes Bild einzeln
  if (stapelAn && !nur && !ab) { for (const g of liste) if (g.serie) { const l = stapel.get(g.serie); if (l) l.push(g); else stapel.set(g.serie, [g]); } }
  blick = new IntersectionObserver(es => { for (const e of es) { const g = e.target.g; if (e.isIntersecting) { blickfeld.add(g); if (!e.target.fertig) zeigeKlein(g); else schaerfen(); } else blickfeld.delete(g); } balken(); }, {root: h, rootMargin: '200px'});
  const r = $('gin'), v = sichtbar(); r.replaceChildren();
  if (!v.length) { const p = document.createElement('p'); p.style.marginTop = '20px';
    p.textContent = gruppen.length ? (nur ? (nur === 'm' ? 'Keine markierten Bilder.' : 'Keine Bilder zum Löschen markiert.') + (art === 'alles' ? '' : ' Oben auf „Alles“ umschalten, um auch andere Dateiarten zu sehen.') : ab ? (stand ? 'Sterne werden gelesen …' : 'Keine Bilder mit so vielen Sternen.') : 'Keine passenden Bilder. Oben auf „Alles“ umschalten.') : 'In diesem Verzeichnis sind keine passenden Bilder (JPEG, ORF, ORI, MOV, MP4).'; r.append(p); }
  let tag = null, gr; const ende = document.createElement('div'); ende.style.height = '1px'; gezeichnet = 0;
  const kachel = (g, i) => {
    const st = stapel.get(g.serie), viele = st && st.length > 1 ? st : null; if (viele && viele[0] !== g) return;
    if (nurName) { if (!gr) { gr = document.createElement('div'); gr.className = 'gr'; gr.style.marginTop = '14px'; r.append(gr); } }
    else if (g.tag !== tag) {
      tag = g.tag; const t = tag, k = document.createElement('div'), x = document.createElement('h2'), b = document.createElement('button');
      k.className = 'tag'; x.textContent = datum(t); b.textContent = 'Tag markieren';
      b.onclick = () => umschalten(sichtbar().filter(q => q.tag === t));
      k.append(x, b); gr = document.createElement('div'); gr.className = 'gr'; r.append(k, gr);
    }
    const e = document.createElement('div'), o = document.createElement('button'), w = document.createElement('button'), u = document.createElement('div');
    e.className = 'b'; e.dataset.s = g.s; o.className = 'o'; o.g = g; g.o = o; o.setAttribute('aria-label', g.name + ' groß ansehen'); o.onclick = () => auf(i);
    w.className = 'w'; w.innerHTML = '<i>✓</i>'; w.setAttribute('aria-label', g.name + ' markieren'); w.title = 'Markieren (Leertaste). Mit gedrückter Umschalttaste ⇧: für alle bis hierher'; w.onclick = () => umschalten([g]);
    u.className = 'u'; const n = document.createElement('span'), a = document.createElement('span'); n.textContent = g.name; a.textContent = g.d.map(q => q.ext).sort().join(' '); u.append(n, a);
    if (LOKAL) { const k = document.createElement('button'); k.className = 'korb'; k.innerHTML = KORB; k.setAttribute('aria-label', g.name + ' zum Löschen markieren'); k.title = 'Zum Löschen markieren (Taste D). Mit gedrückter Umschalttaste ⇧: für alle bis hierher'; k.onclick = () => tonneUm(g); u.append(k); }
    if (viele) {
      e.classList.add('stapel'); e.viele = viele; o.setAttribute('aria-label', 'Serie mit ' + viele.length + ' Bildern ansehen'); o.onclick = () => serieAuf(g.serie); w.setAttribute('aria-label', 'Ganze Serie markieren'); w.onclick = () => umschalten(viele);
      const k = u.querySelector('.korb'); if (k) k.remove(); e.append(o, w, u); gr.append(e); blick.observe(o); return;
    }
    g.stern = document.createElement('div'); g.stern.className = 'st'; marke(g);
    e.append(o, w, g.stern, u); gr.append(e); blick.observe(o);
  };
  weiter = bis => { bis = Math.min(v.length, bis); for (; gezeichnet < bis; gezeichnet++) kachel(v[gezeichnet], gezeichnet); if (gezeichnet < v.length) r.append(ende); else ende.remove(); };
  weiter(Math.max(STUFE, anzahl));
  wache = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { weiter(gezeichnet + STUFE); wache.unobserve(ende); if (ende.isConnected) wache.observe(ende); zeigen(); } }, {root: h, rootMargin: '1500px'});
  if (ende.isConnected) wache.observe(ende);
  zeigen();
}
// Bei mehreren Bildern bleiben die zum Loeschen markierten, wie sie sind
function umschalten(l) { if (l.length > 1) l = l.filter(g => !tonne.has(g.s)); if (!l.length) return; const an = l.every(g => wahl.has(g.s)); markieren(l, an ? '' : 'm'); if (!an) vorsorgen(l); }
const gewaehlt = () => sichtbar().filter(g => wahl.has(g.s));
function zeigen() {
  zaehlenBald();
  for (const e of $('gin').querySelectorAll('.stapel')) {
    const m = e.viele.filter(g => wahl.has(g.s)).length, t = e.viele.filter(g => tonne.has(g.s)).length, x = e.querySelectorAll('.u span'), alle = e.viele.length;
    x[0].textContent = 'Serie · ' + alle + ' Bilder'; x[1].textContent = [m && m + ' markiert', t && t + ' zum Löschen'].filter(Boolean).join(' · ') || e.viele[0].name + ' …'; e.classList.toggle('an', m === alle); e.classList.toggle('weg', t === alle); e.querySelector('.w').setAttribute('aria-pressed', m === alle);
  }
  if (reihe) matrixZeigen(); else for (const e of $('gin').querySelectorAll('.b')) e.classList.toggle('hier', rahmenAn && !!hierR && (e.viele ? e.viele.includes(hierR) : e.dataset.s === hierR.s));
  for (const e of $('gin').querySelectorAll('.b:not(.stapel)')) { const an = wahl.has(e.dataset.s); e.classList.toggle('an', an); e.classList.toggle('weg', tonne.has(e.dataset.s)); e.querySelector('.w').setAttribute('aria-pressed', an); }
  const v = sichtbar(), w = gewaehlt(), d = w.flatMap(dateien);
  const frei = v.filter(g => !tonne.has(g.s)).length;
  $('galle').textContent = frei && w.length === frei ? 'Markierung aufheben' : 'Alle markieren'; $('galle').disabled = !frei;
  for (const o of $('gfilter').options) if (o.value === 'm' || o.value === 'l') o.textContent = (o.value === 'm' ? 'Markierte (' : 'Zum Löschen (') + (o.value === 'm' ? wahl : tonne).size.toLocaleString('de-DE') + ')';
  $('gweg').textContent = tonne.size ? tonne.size.toLocaleString('de-DE') + ' löschen …' : 'Löschen …'; $('gweg').style.opacity = tonne.size ? 1 : .45; $('gladen').disabled = !v.length;
  $('gbearb').hidden = w.length !== 1 || !haupt(w[0]);
  const warten = !w.every(bereit); $('gteil').disabled = !d.length || warten; $('gteil').textContent = d.length && warten ? 'Moment …' : KOPIE ? 'In Ordner kopieren …' : 'Teilen …';
  $('gfoto').disabled = !d.length || !!foto; $('gfoto').style.opacity = d.length && !foto ? 1 : .45; if (foto) meldung = foto;
  $('gstern').disabled = !w.length; $('gstern').style.opacity = w.length ? 1 : .45; if (!w.length) $('gsterne').hidden = true;
  const gleich = w.length && w.every(g => (g.sterne || 0) === (w[0].sterne || 0)) ? w[0].sterne || 0 : 0;
  [...$('gsterne').querySelector('.zeile').children].forEach((b, i) => b.classList.toggle('an', i < gleich)); v.forEach(marke);
  $('ginfo').textContent = (meldung || (d.length ? w.length + ' von ' + v.length + ' markiert · ' + d.length + (d.length === 1 ? ' Datei, ' : ' Dateien, ') + mb(d.reduce((a, x) => a + x.f.size, 0)) : v.length + (v.length === 1 ? ' Bild' : ' Bilder') + ' · über den Kreis markieren')) + (!meldung && tonne.size ? ' · ' + tonne.size.toLocaleString('de-DE') + ' zum Löschen' : '');
  if (v[offen]) { const q = v[offen], g = dran(); vglZeigen(); $('vzu').textContent = reihe ? '‹ Zur Serie' : 'Schließen'; for (const i of ['vser', 'vser2']) { $(i).disabled = !q.serie && !reihe; $(i).setAttribute('aria-pressed', !!reihe); $(i).title = reihe ? 'Serienbildansicht beenden (Taste S)' : q.serie ? 'Serienbildansicht (Taste S): ' + q.serie.l.length + ' Bilder' : 'Dieses Bild gehört zu keiner Serie'; } $('vw').classList.toggle('an', wahl.has(g.s)); $('vw').textContent = wahl.has(g.s) ? '✓ Markiert' : 'Markieren'; $('vw2').classList.toggle('an', wahl.has(g.s)); for (const i of ['vd', 'vd2']) { $(i).classList.toggle('rt', tonne.has(g.s)); $(i).setAttribute('aria-pressed', tonne.has(g.s)); } $('voll').classList.toggle('tonne', tonne.has(g.s));
    [...$('vsterne').children].forEach((b, i) => { b.classList.toggle('an', i < (g.sterne || 0)); b.setAttribute('aria-pressed', i < (g.sterne || 0)); });
    $('vs').disabled = !bereit(g); $('vs').style.opacity = bereit(g) ? 1 : .45; }
}
// Brave, Chrome und Edge zeigen am Mac in einer installierten Web-App eine leere Teilen-Liste (Brave, 01.01.2027). Dort wird stattdessen in einen Ordner kopiert.
const KOPIE = !LOKAL && 'showDirectoryPicker' in window && /Macintosh/.test(navigator.userAgent) && matchMedia('(display-mode: standalone)').matches;
let kopiert = false;
async function inOrdner(d, sagen) {
  if (kopiert) return; let o; try { o = await showDirectoryPicker({id: 'omdphoto-kopie', mode: 'readwrite'}); } catch (e) { if (e.name !== 'AbortError') sagen('In diesen Ordner darf der Browser nicht schreiben. Bitte einen Unterordner wählen.'); return; }
  kopiert = true; let n = 0, schon = 0;
  try {
    for (const x of d) {
      const f = sterneAn() && x.neu || x.f, i = f.name.lastIndexOf('.'), stamm = i > 0 ? f.name.slice(0, i) : f.name, endung = i > 0 ? f.name.slice(i) : ''; let name = f.name, k = 1, da = false;
      for (;;) { let alt = null; try { alt = await (await o.getFileHandle(name)).getFile(); } catch (e) { if (e.name !== 'NotFoundError') throw e; } if (!alt) break; if (alt.size === f.size && alt.size) { const [p, q] = (await Promise.all([alt.arrayBuffer(), f.arrayBuffer()])).map(y => new Uint8Array(y)); if (p.every((y, j) => y === q[j])) { da = true; break; } } name = stamm + '_' + ++k + endung; }   // nichts wird ueberschrieben
      if (da) { schon++; continue; }
      sagen('Wird kopiert: ' + (n + schon + 1) + ' von ' + d.length); const z = await o.getFileHandle(name, {create: true});
      try { const w = await z.createWritable(); await w.write(f); await w.close(); } catch (e) { try { await o.removeEntry(name); } catch (x) {} throw e; }
      n++;
    }
    sagen(zahl(n, 'Datei', 'Dateien') + ' nach „' + o.name + '“ kopiert' + (schon ? ', ' + schon + ' lagen schon dort' : '') + '.');
  } catch (e) { sagen('Kopieren nach ' + (n + schon) + ' von ' + d.length + ' Dateien abgebrochen. Ist noch Platz, und ist das Laufwerk noch verbunden?'); } finally { kopiert = false; }
}
// Direkt aus dem Tipp aufrufen: iOS erlaubt den Teilen-Dialog nur als Antwort darauf.
function teilen(d, sagen) {
  if (LOKAL) return teilenLokal(d, sagen);
  if (KOPIE) return inOrdner(d, sagen);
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
  if (!navigator.share || !navigator.canShare || !navigator.canShare({files: [new File(['x'], 'x.jpg', {type: 'image/jpeg'})]})) { sagen(window.OMD_MAC ? 'Teilen geht in diesem Browser nicht. „Laden …“ kopiert die Bilder, „Bearbeiten“ öffnet sie in deinem Programm.' : 'Der Teilen-Dialog geht hier nicht. Nimm „Fotos-App“ oder öffne den Ordner auf der Startseite im Browser.'); return; }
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
if (KOPIE) $('vs').textContent = 'Kopieren …';
$('vs').onclick = () => teilen(dateien(dran()), t => { $('vt').textContent = t; });
$('galle').onclick = () => umschalten(sichtbar());
$('gart').onclick = e => { const v = e.target.dataset.v; if (v) { art = v; meldung = ''; malen(); } };
$('gsort').onchange = e => { sort = e.target.value; try { localStorage.setItem('omdphoto-sort', sort); } catch (x) {} meldung = ''; malen(); h.scrollTop = 0; if (sort.startsWith('datum')) alleLesen(); };
$('gfilter').onchange = e => { const f = e.target.value; nur = f === 'm' || f === 'l' ? f : ''; ab = nur ? 0 : +f; meldung = ''; h.scrollTop = 0; malen(); if (ab) { alleLesen(); malen(); } };
sternzeile($('vsterne'), n => { const g = dran(); bewerten([g], g.sterne === n ? 0 : n); });
sternzeile($('gsterne').querySelector('.zeile'), n => { bewerten(gewaehlt(), n); $('gsterne').hidden = true; });
function filterListe() {
  const alt = $('gfilter').value || '0', o = [['0', 'Alle Bilder'], ['m', ''], ...(LOKAL ? [['l', '']] : []), ...(sterneAn() ? [1, 2, 3, 4, 5].map(n => [n, '★'.repeat(n) + (n < 5 ? ' und mehr' : '')]) : [])];
  $('gfilter').replaceChildren(...o.map(([v, t]) => new Option(t, v))); $('gfilter').value = alt; if ($('gfilter').selectedIndex < 0) $('gfilter').value = '0';
}
$('gkeine').onclick = () => { bewerten(gewaehlt(), 0); $('gsterne').hidden = true; };
$('gstern').onclick = () => { $('gsterne').hidden = !$('gsterne').hidden; };
$('gzurueck').onclick = () => { lauf++; kommt = false; h.hidden = true; document.body.style.overflow = ''; if (blick) blick.disconnect(); };

// ---- Vollbild: k = Vergroesserung (1 = eingepasst), cx/cy = Bildpunkt in der Mitte (0..1) ----
let rawAn = false, k = 1, cx = .5, cy = .5, adresse = '', finger = new Map(), start = null, tipp = 0, tippzeit = 0;
const G = $('vf'), I = $('vi'), V = $('vv');
const pass = () => { const w = I.naturalWidth || 4, y = I.naturalHeight || 3, z = Math.min(G.clientWidth / w, G.clientHeight / y); return [w * z, y * z]; };
const eins = () => Math.max(1.02, (I.naturalWidth || 1) / (devicePixelRatio || 1) / pass()[0]);
const grenze = x => Math.min(Math.max(vergleich() ? 14 : 4, eins() * 3), Math.max(1, x));
// Die Bildflaeche liegt zwischen den Leisten, damit nichts das Bild verdeckt. Antippen blendet sie aus: ganze Flaeche.
function platz() {
  const V0 = $('voll'), H = V0.clientHeight, pur = V0.classList.contains('pur'); let o = 0, u = 0;
  if (!pur) for (const e of [V0.querySelector('.oben'), V0.querySelector('.unten'), ...(H >= 500 && !V0.classList.contains('ganz') ? [$('vart'), $('vsterne')] : [])]) {
    const b = e.getBoundingClientRect(); if (!b.height) continue;
    if (e.classList.contains('oben')) o = b.bottom; else u = Math.max(u, H - b.top + (e.classList.contains('unten') ? 0 : 4));
  }
  const v = vergleich(); G.style.left = v ? 'calc(50% + 3px)' : ''; G.style.top = o + 'px'; G.style.bottom = u + (v ? 30 : 0) + 'px'; $('vgl').style.top = o + 'px'; $('vgl').style.bottom = $('vru').style.bottom = u + 'px';
}
function setzen() {
  platz();
  const W = G.clientWidth, H = G.clientHeight, [fw, fh] = pass(); k = grenze(k);
  const w = fw * k, y = fh * k, m = (c, l, L) => l <= L ? .5 : Math.min(1 - L / 2 / l, Math.max(L / 2 / l, c));
  cx = m(cx, w, W); cy = m(cy, y, H);
  I.style.width = w + 'px'; I.style.height = y + 'px'; I.style.transform = 'translate(' + (W / 2 - cx * w) + 'px,' + (H / 2 - cy * y) + 'px)';
  if (vergleich() && (k <= 1.01 || I.naturalWidth)) for (const p of pins) stiftSetzen(p, Math.max(w, y));
  $('v1').textContent = k > 1.01 ? (innerWidth <= 480 && $('voll').classList.contains('ganz') ? 'Ganz' : 'Ganzes Bild') : '1:1';
}
function zoom(n, x, y) {   // x, y im Fenster
  y -= G.offsetTop; x -= G.offsetLeft;
  const W = G.clientWidth, H = G.clientHeight, [fw, fh] = pass(), px = cx + (x - W / 2) / (fw * k), py = cy + (y - H / 2) / (fh * k);
  k = grenze(n); cx = px - (x - W / 2) / (fw * k); cy = py - (y - H / 2) / (fh * k); setzen();
}
function stufe(plus) {   // in 10-%-Schritten um die Bildmitte
  if (!adresse || !I.naturalWidth || sichtbar()[offen].d.some(x => x.art === 'film')) return;   // erst wenn das richtige Bild da ist, stimmen die Prozente
  const voll = I.naturalWidth / (devicePixelRatio || 1) / pass()[0]; k = zoomStufe(k, voll, plus); setzen(); const t = zoomText(k, voll); if (!/^(\d+ %|Ganzes Bild|)$/.test($('vt').textContent)) return; $('vt').textContent = t; clearTimeout(stufenUhr); stufenUhr = setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 1000);
}
let stufenUhr = 0;
const einszu = (x, y) => { if (!I.naturalWidth) return; if (k > 1.01) { k = 1; setzen(); } else zoom(eins(), x, y); };
function leeren() { V.pause(); V.hidden = true; V.removeAttribute('src'); V.load(); if (adresse) { URL.revokeObjectURL(adresse); adresse = ''; } }
const beides = g => g.d.some(x => x.art === 'jpg') && g.d.some(x => x.art === 'raw');
async function auf(i) {
  const v = sichtbar(); if (i < 0 || i >= v.length) return;
  if (offen < 0) rawAn = art === 'raw';
  const g = v[i]; offen = i; getauscht = -1; leeren(); $('voll').hidden = false; if (!vergleich()) { k = 1; cx = cy = .5; } aktiv = -1; $('vt').textContent = '';
  $('vn').textContent = g.name + ' · ' + (i + 1) + ' von ' + v.length; $('vz').disabled = i === 0; $('vm').disabled = i === v.length - 1; zeigen();
  I.style.visibility = 'hidden'; I.onload = () => { I.style.visibility = ''; setzen(); };
  if (g.klein || g.mini) I.src = g.klein || g.mini; else I.removeAttribute('src');
  await laden(g, i);
}
// Bild der offenen Kachel laden; beim Umschalten JPEG/RAW bleiben Ausschnitt und Zoom stehen
let ladung = 0;
async function laden(g, i) {
  const nr = ++ladung, raw = rawAn && beides(g);
  $('vart').hidden = !beides(g); $('vj').setAttribute('aria-pressed', raw); for (const b of $('vart').children) b.setAttribute('aria-pressed', (b.dataset.v === 'raw') === raw);
  const spaet = setTimeout(() => { if (nr === ladung && da()) $('vt').textContent = 'Bild wird geladen (' + mb(((raw && g.d.find(x => x.art === 'raw')) || haupt(g) || g.d[0]).f.size) + ') …'; }, 500);
  const film = g.d.find(x => x.art === 'film'), da = () => nr === ladung && sichtbar()[offen] === g && !$('voll').hidden;
  $('vj').hidden = !!film; $('vj').disabled = !beides(g); $('vj').title = beides(g) ? 'JPEG oder RAW zeigen (Taste R)' : raw ? 'Von diesem Bild gibt es kein JPEG' : 'Von diesem Bild gibt es kein RAW';
  $('v1').hidden = $('vplus').hidden = $('vminus').hidden = $('vb').disabled = !!film; $('vb').style.opacity = film ? .45 : 1; exif(); kopf(g).then(() => { if (da()) zeigen(); }).catch(() => {}); vorsorgen([g]);
  if (film) { clearTimeout(spaet); adresse = adr(film.f); V.src = adresse; V.hidden = false; return; }
  let q; try { q = await bild(g, raw); } catch (e) { q = null; }
  if (!q || !q.blob) clearTimeout(spaet);
  if (!da()) return;
  if (!q || !q.blob) { $('vt').textContent = q ? 'Dieses RAW enthält keine Vorschau.' : 'Bild nicht mehr lesbar. Bitte den Ordner neu wählen.'; return; }
  const u = adr(q.blob), n = new Image(); n.src = u;
  try { await n.decode(); } catch (e) { clearTimeout(spaet); URL.revokeObjectURL(u); if (da()) $('vt').textContent = 'Bild lässt sich nicht anzeigen.'; return; }
  clearTimeout(spaet); if (!da()) { URL.revokeObjectURL(u); return; }
  if (adresse) URL.revokeObjectURL(adresse);
  adresse = u; I.src = u; $('vt').textContent = q.voll ? '' : raw ? (F.classList.contains('ganz') ? '' : 'RAW: eingebettete Vorschau') : 'Nur RAW vorhanden: eingebettete Vorschau';
  const t = $('vt').textContent; if (t) setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 2500); }
$('vj').onclick = () => { if (beides(sichtbar()[offen])) artZeigen(!rawAn); };
$('vart').onclick = e => { const w = e.target.dataset.v; if (w) artZeigen(w === 'raw'); };
function artZeigen(raw) { if (raw === rawAn) return; rawAn = raw; $('vt').textContent = ''; pins.forEach(stiftLaden); laden(sichtbar()[offen], offen); }
// ---- Aufnahmedaten ----
// ---- Zaehlfenster (#): ganzes gezeigtes Verzeichnis samt Unterordnern, unabhaengig von Filter und Dateiart. RAW und JPEG zusammen = ein Bild ----
let zahlAn = false, zahlUhr = 0; const Z = document.createElement('div'); Z.id = 'zaehl'; Z.hidden = true; h.append(Z);
try { zahlAn = localStorage.getItem('omdphoto-zahlen-an') === '1'; } catch (e) {}
function zaehlen() {
  clearTimeout(zahlUhr); zahlUhr = 0; for (const i of ['gzahl', 'vzahl']) $(i).setAttribute('aria-pressed', zahlAn);
  Z.hidden = !zahlAn || !gruppen.length; if (Z.hidden) return; const ort = offen >= 0 ? $('voll') : h; if (Z.parentNode !== ort) ort.append(Z);   // im Vollbild ist nur #voll zu sehen
  const s = [0, 0, 0, 0, 0]; let n = 0, m = 0, l = 0, film = 0, offenS = 0;
  for (const g of gruppen) { if (zweig && !(weg0(g) + '/').startsWith(zweig + '/')) continue; n++; if (wahl.has(g.s)) m++; if (tonne.has(g.s)) l++; if (g.d.every(x => x.art === 'film')) film++; if (g.sterne) s[g.sterne - 1]++; else if (g.sterne === undefined && haupt(g) && !g.fertig) offenS++; }
  const w = x => x.toLocaleString('de-DE'), t = document.createElement('b'), zeile = (a, b) => { const d = document.createElement('div'), p = document.createElement('span'), q = document.createElement('b'); p.textContent = a; q.textContent = b; d.append(p, q); return d; }, hin = x => { const d = document.createElement('div'); d.className = 'w'; d.textContent = x; return d; };
  t.className = 't'; t.textContent = LOKAL ? h.querySelector('h1').textContent : (zweig || baumWurzel()).split('/').pop() || 'Alle geöffneten Bilder';
  const z = [t, zeile('insgesamt', w(n))]; if (film) z.push(zeile('davon Videos', w(film))); z.push(zeile('markiert', w(m))); if (LOKAL) z.push(zeile('zu löschen', w(l))); if (sterneAn()) z.push(zeile('Sterne (1–5)', s.map(w).join('/')));
  if (kommt) z.push(hin('Verzeichnis wird noch durchsucht …')); else if (offenS && sterneAn()) z.push(hin('Sterne: noch ' + w(offenS) + ' zu lesen …')); Z.replaceChildren(...z);
}
const zaehlenBald = () => { if (zahlAn && !zahlUhr) zahlUhr = setTimeout(zaehlen, 120); };
function zahlUm() { zahlAn = !zahlAn; try { localStorage.setItem('omdphoto-zahlen-an', zahlAn ? '1' : '0'); } catch (e) {} zaehlen(); }
$('gzahl').onclick = $('vzahl').onclick = zahlUm;
let exifAn = false;
try { exifAn = localStorage.getItem('omdphoto-exif-an') === '1'; } catch (e) {}
async function exif() {
  const g = dran(), K = $('vx'); $('ve').setAttribute('aria-pressed', exifAn); K.hidden = !exifAn; if (!g || !exifAn) return;
  let r; K.textContent = 'Wird gelesen …';
  try { r = await kopf(g); } catch (e) { if (dran() === g) K.textContent = 'Aufnahmedaten nicht lesbar.'; return; }
  if (dran() === g && exifAn) exifZeigen(K, exifFelder(), r, g.d.map(q => q.art));
}
$('ve').onclick = () => { exifAn = !exifAn; try { localStorage.setItem('omdphoto-exif-an', exifAn ? '1' : '0'); } catch (e) {} exif(); };
$('geinst').onclick = () => einstellungen();
// Sterne nach den Einstellungen ein- oder ausblenden
window.sterneAnwenden = () => { h.classList.toggle('ohne', !sterneAn()); filterListe(); if (!sterneAn() && ab) { ab = 0; $('gfilter').value = '0'; if (!h.hidden) neuOrdnen(); } if (!h.hidden) { zeigen(); if (sterneAn()) vorsorgen(gewaehlt()); } };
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
function zu() { if (!reihe) vglAus(true); ganzAus(); leeren(); $('voll').hidden = true; $('voll').classList.remove('pur'); I.onload = null; I.removeAttribute('src'); if (reihe && liste[offen]) hierS = liste[offen]; if (!reihe && liste[offen]) hierR = liste[offen]; offen = -1; finger.clear(); if (reihe) { veraltet = true; matrixMalen(); } else { if (veraltet) neuOrdnen(); else { schaerfen(); zeigen(); } if (rahmenAn) rahmenZeigen(); } }
$('vzu').onclick = zu; $('vz').onclick = () => auf(offen - 1); $('vm').onclick = () => auf(offen + 1); $('vw').onclick = $('vw2').onclick = () => umschalten([dran()]); $('vd').onclick = $('vd2').onclick = () => tonneUm(dran());
$('vplus').onclick = () => stufe(true); $('vminus').onclick = () => stufe(false);
$('v1').onclick = () => einszu(G.offsetLeft + G.clientWidth / 2, G.offsetTop + G.clientHeight / 2);
const mitte = p => [p.reduce((a, b) => a + b.x, 0) / p.length, p.reduce((a, b) => a + b.y, 0) / p.length];
const merk = () => { const p = [...finger.values()], [x, y] = mitte(p); start = {n: p.length, k, cx, cy, x, y, d: p.length > 1 ? Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) : 0, weit: start && start.weit}; };
G.onpointerdown = e => { try { G.setPointerCapture(e.pointerId); } catch (x) {} if (!finger.size) start = null; finger.set(e.pointerId, {x: e.clientX, y: e.clientY}); if (finger.size < 3) { merk(); if (finger.size > 1) start.weit = true; } };
G.onpointermove = e => {
  if (!finger.has(e.pointerId) || !start) return; finger.set(e.pointerId, {x: e.clientX, y: e.clientY});
  const p = [...finger.values()], [x, y] = mitte(p), [fw, fh] = pass(); if (Math.hypot(x - start.x, y - start.y) > 10) start.weit = true;
  if (p.length === 2 && start.d) { k = start.k; cx = start.cx; cy = start.cy; zoom(start.k * Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) / start.d, start.x, start.y); cx -= (x - start.x) / (fw * k); cy -= (y - start.y) / (fh * k); setzen(); }
  else if (p.length === 1 && start.k > 1.01) { const a = cx, b = cy; cx = start.cx - (x - start.x) / (fw * k); cy = start.cy - (y - start.y) / (fh * k); setzen(); if (e.shiftKey && vergleich()) { for (const q of pins) { q.ox -= cx - a; q.oy -= cy - b; } setzen(); } }
};
const hoch = e => {
  if (!finger.has(e.pointerId)) return; finger.delete(e.pointerId); if (finger.size) { merk(); return; }
  const s = start; start = null; if (!s || e.type === 'pointercancel') return; const dx = e.clientX - s.x, dy = e.clientY - s.y;
  if (s.weit) { if (s.n === 1 && s.k <= 1.01 && k <= 1.01 && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy)) auf(offen + (dx < 0 ? 1 : -1)); return; }
  if (vergleich()) waehle(-1);
  const j = Date.now(); if (j - tippzeit < 320) { clearTimeout(tipp); tippzeit = 0; einszu(e.clientX, e.clientY); } else { tippzeit = j; tipp = setTimeout(() => { if (vergleich()) return; $('voll').classList.toggle('pur'); setzen(); }, 330); }
};
G.onpointerup = hoch; G.onpointercancel = hoch;
addEventListener('resize', () => { if (offen >= 0) setzen(); });
// ---- Vergleichen: links ein oder zwei angeheftete Bilder, rechts wird weitergeblaettert. Zoom und Ausschnitt laufen gemeinsam. ----
function vergleich() { return pins.length > 0; }
function dran() { return pins[aktiv] ? pins[aktiv].g : sichtbar()[offen]; }   // darauf wirken Sterne, Markieren, Loeschen, Bearbeiten und EXIF
function waehle(n) { if (aktiv === n) return; aktiv = n; zeigen(); exif(); }
function vglAus(still) { if (!pins.length) return; pins = []; aktiv = -1; vglBauen(); if (!still && offen >= 0) { k = 1; cx = cy = .5; setzen(); zeigen(); exif(); } }
let getauscht = -1;   // Platz, an den der letzte Tastendruck nur getauscht hat
function loesen(n) { if (!pins[n]) return; getauscht = -1; if (pins.length < 2) { vglAus(); return; } pins.splice(n, 1); aktiv = -1; vglBauen(); setzen(); zeigen(); exif(); }   // nur dieses eine Bild weg, das andere bleibt
function anheften(n) {   // 0 = links oben (P), 1 = darunter (L): das rechts gezeigte Bild; steht es dort schon, wird dieser Platz geloest
  const g = sichtbar()[offen]; if (!g) return; if (g.d.some(x => x.art === 'film')) { kurz('Videos lassen sich nicht vergleichen.'); return; }
  if (!pins.length) n = 0; if (pins[n] && pins[n].g === g) { loesen(getauscht === n ? 1 - n : n); return; }   // nach einem Tausch bleibt das Bild, das vorher am anderen Platz stand
  getauscht = -1;
  const da = pins.findIndex(p => p.g === g);
  if (da >= 0) { if (!pins[n]) { kurz('Dieses Bild steht schon links. Erst weiterblättern, dann L.'); return; } pins.reverse(); getauscht = n; }   // steht am anderen Platz: tauschen
  else pins[n] = {g, ox: 0, oy: 0};
  aktiv = -1; F.classList.remove('pur'); vglBauen(); setzen(); zeigen(); exif();
}
function vglBauen() {
  const an = vergleich(); F.classList.toggle('vgl', an); $('vgl').hidden = $('vru').hidden = !an; $('vp').setAttribute('aria-pressed', an); $('vp').title = an ? 'Vergleich ganz beenden (Esc)' : 'Vergleichen: dieses Bild links anheften und rechts weiterblättern (Taste P)';
  for (const p of pins) if (!p.e) {
    const e = p.e = document.createElement('div'), b = p.b = document.createElement('div'), i = p.i = document.createElement('img'), u = p.u = document.createElement('div'); e.className = 'vp'; b.className = 'vpb'; u.className = 'vpu'; i.alt = p.g.name; i.onload = () => setzen(); b.append(i); e.append(b, u);
    u.onclick = () => waehle(pins.indexOf(p)); stiftMaus(p); stiftLaden(p);
  }
  for (const e of [...$('vgl').children]) if (!pins.some(p => p.e === e)) { const a = e.querySelector('img'); a.onload = null; if (a.dataset.u) URL.revokeObjectURL(a.dataset.u); }
  $('vgl').replaceChildren(...pins.map(p => p.e)); if (offen >= 0) platz();
}
async function stiftLaden(p) {
  const nr = p.nr = (p.nr || 0) + 1; if (!p.i.src && (p.g.klein || p.g.mini)) p.i.src = p.g.klein || p.g.mini;
  let q = null; try { q = await bild(p.g, rawAn && beides(p.g)); } catch (e) {} if (nr !== p.nr || !pins.includes(p) || !q || !q.blob) return;
  const u = adr(q.blob), n = new Image(); n.src = u; try { await n.decode(); } catch (e) { URL.revokeObjectURL(u); return; } if (nr !== p.nr || !pins.includes(p)) { URL.revokeObjectURL(u); return; }
  if (p.i.dataset.u) URL.revokeObjectURL(p.i.dataset.u); p.i.dataset.u = u; p.i.src = u;
}
// lang = laengere Kante des rechten Bildes auf dem Bildschirm: so sind alle Bilder gleich stark vergroessert, auch bei anderer Aufloesung
function stiftSetzen(p, lang) {
  const W = p.b.clientWidth, H = p.b.clientHeight, x = p.i.naturalWidth, y = p.i.naturalHeight; if (!x || !W) return; if (k <= 1.01) p.ox = p.oy = 0;
  const passt = Math.min(W / x, H / y), z = k > 1.01 ? Math.max(passt, lang / Math.max(x, y)) : passt, w = x * z, l = y * z, m = (c, a, L) => a <= L ? .5 : Math.min(1 - L / 2 / a, Math.max(L / 2 / a, c)); p.w = w; p.h = l;
  p.i.style.width = w + 'px'; p.i.style.height = l + 'px'; p.i.style.transform = 'translate(' + (W / 2 - m(cx + p.ox, w, W) * w) + 'px,' + (H / 2 - m(cy + p.oy, l, H) * l) + 'px)';
}
function stiftMaus(p) {   // Klick waehlt aus, Ziehen verschiebt alle gemeinsam (mit Umschalttaste nur dieses), Doppelklick zeigt 1:1
  let s = null, zuletzt = 0; const b = p.b;
  b.onpointerdown = e => { if (e.button) return; try { b.setPointerCapture(e.pointerId); } catch (x) {} s = {x: e.clientX, y: e.clientY, weit: false, cx, cy, ox: p.ox, oy: p.oy, id: e.pointerId}; };
  b.onpointermove = e => { if (!s || e.pointerId !== s.id) return; const dx = e.clientX - s.x, dy = e.clientY - s.y; if (Math.hypot(dx, dy) > 6) s.weit = true; if (k <= 1.01 || !s.weit) return; if (e.shiftKey) { p.ox = s.ox - dx / p.w; p.oy = s.oy - dy / p.h; } else { cx = s.cx - dx / p.w; cy = s.cy - dy / p.h; } setzen(); };
  b.onpointerup = e => {
    if (!s) return; const weit = s.weit; s = null; if (weit) return; waehle(pins.indexOf(p)); const j = Date.now(); if (j - zuletzt > 320) { zuletzt = j; return; } zuletzt = 0;
    if (k > 1.01) { k = 1; cx = cy = .5; } else { const r = p.i.getBoundingClientRect(); cx = (e.clientX - r.left) / r.width; cy = (e.clientY - r.top) / r.height; k = eins(); } setzen();
  };
  b.onpointercancel = () => { s = null; }; for (const n of ['touchstart', 'touchmove']) b.addEventListener(n, e => { if (k > 1.01 && e.cancelable) e.preventDefault(); }, {passive: false});
}
function vglZeigen() {
  if (!vergleich()) return; const schild = (u, g, an, mehr) => {
    const t = (c, x, q) => { const s = document.createElement(c === 'b' ? 'b' : 'span'); if (c !== 'b') s.className = c; s.textContent = x; if (q) s.title = q; return s; }, l = [t('b', g.name, g.name)];
    if (sterneAn() && g.sterne) l.push(t('ss', '★'.repeat(g.sterne))); if (wahl.has(g.s)) l.push(t('hk', '✓', 'Markiert')); if (tonne.has(g.s)) l.push(t('lk', '✕', 'Zum Löschen markiert')); l.push(t('sz', ''), ...mehr || []); u.replaceChildren(...l); u.classList.toggle('dran', an); };
  const kn = (n, z, t, f = anheften) => { const b = document.createElement('button'); b.textContent = z; b.title = t; b.setAttribute('aria-label', t); b.onclick = e => { e.stopPropagation(); f(n); }; return b; }, g = sichtbar()[offen];
  pins.forEach((p, i) => schild(p.u, p.g, aktiv === i, [kn(i, '×', pins.length > 1 ? 'Nur dieses Bild aus dem Vergleich nehmen' : 'Vergleich beenden', loesen)]));
  schild($('vru'), g, aktiv < 0, [kn(0, '↖', pins[0].g === g ? 'Linkes Bild wieder lösen (Taste P)' : 'Dieses Bild nach links oben (Taste P)'), kn(1, '↙', pins[1] && pins[1].g === g ? 'Unteres Bild wieder lösen (Taste L)' : 'Dieses Bild nach links unten (Taste L)')]);
}
$('vru').onclick = () => waehle(-1); $('vp').onclick = () => { if (vergleich()) vglAus(); else anheften(0); }; vglBauen();
// ---- Verzeichnisbaum links. Mit dem Programm kommt er vom Laufwerk (ein Klick oeffnet nur diesen Ordner), sonst aus den geladenen Dateien. ----
const baumAn = () => { try { return localStorage.getItem('omdphoto-baum') === '1'; } catch (e) { return false; } };
let baumStand = window.OMD_BAUM || null, wechsleZu = null; const kinderVon = new Map(); let offeneOrdner = new Set();
try { offeneOrdner = new Set(JSON.parse(sessionStorage.getItem('omd-baum')) || []); } catch (e) {}
const baumOben = () => [...new Set(gruppen.map(g => weg0(g).split('/')[0]))].filter(Boolean);
const baumWurzel = () => { const o = baumOben(); return o.length === 1 ? o[0] : ''; };   // ein geladener Ordner ist selbst die Wurzel
async function kinder(p) {
  const namen = l => l.sort((a, b) => a.localeCompare(b, 'de', {numeric: true}));
  if (!LOKAL) { const w = [baumWurzel(), p].filter(Boolean).join('/'), v = w ? w + '/' : ''; return namen([...new Set(gruppen.map(weg0).filter(x => x.startsWith(v)).map(x => x.slice(v.length).split('/')[0]))].filter(Boolean)); }
  if (!kinderVon.has(p)) { const a = await ruf('/api/baum?p=' + encodeURIComponent(p)); if (a.fehler) throw new Error(a.fehler); kinderVon.set(p, namen(a.kinder)); }
  return kinderVon.get(p);
}
const hier = () => LOKAL ? baumStand.offen : zweig.slice(baumWurzel().length).replace(/^\//, '');
async function ast(name, p) {
  const li = document.createElement('li'), r = document.createElement('div'), pf = document.createElement('button'), n = document.createElement('button'), jetzt = hier();
  r.className = 'r'; pf.className = 'p'; pf.textContent = '›'; pf.setAttribute('aria-label', name + ' aufklappen'); n.className = 'n'; n.textContent = name; if (p === jetzt) n.setAttribute('aria-current', 'true');
  if (!LOKAL) { const v = [baumWurzel(), p].filter(Boolean).join('/'), z = document.createElement('small'); z.textContent = gruppen.filter(g => !v || (weg0(g) + '/').startsWith(v + '/')).length.toLocaleString('de-DE'); n.append(z); }
  r.append(pf, n); li.append(r); let u = null;
  const auf = async an => {
    pf.setAttribute('aria-expanded', an); if (an) offeneOrdner.add(p); else offeneOrdner.delete(p); try { sessionStorage.setItem('omd-baum', JSON.stringify([...offeneOrdner])); } catch (e) {}
    if (u) { u.remove(); u = null; } if (!an) return;
    const neu = u = document.createElement('ul'); li.append(u);
    try { const k = await kinder(p), l = await Promise.all(k.map(x => ast(x, p ? p + '/' + x : x))); if (u !== neu) return; u.append(...l); pf.classList.toggle('leer', !k.length); }
    catch (e) { const t = document.createElement('p'); t.textContent = 'Nicht lesbar'; neu.append(t); }
  };
  pf.onclick = () => auf(pf.getAttribute('aria-expanded') !== 'true'); n.onclick = () => ordnerWaehle(p);
  pf.setAttribute('aria-expanded', 'false');
  if (!LOKAL && !(await kinder(p)).length) pf.classList.add('leer');
  else if (!p || offeneOrdner.has(p) || (jetzt + '/').startsWith(p + '/')) await auf(true);
  return li;
}
let baumNr = 0;
async function baumMalen() {
  const nr = ++baumNr, b = $('gbaum'), y = b.scrollTop, u = document.createElement('ul'), erst = !b.firstChild;
  if (!b.firstChild) b.textContent = 'Wird gelesen …';
  u.append(await ast(LOKAL ? baumStand.name : baumWurzel() || 'Alle Ordner', '')); if (nr !== baumNr) return;
  b.replaceChildren();
  if (LOKAL && baumStand.hoch) { const k = document.createElement('button'); k.className = 'hoch'; k.textContent = '‹ Eine Ebene höher'; k.onclick = async () => { const alt = baumStand.name; try { baumStand = await ruf('/api/baum-hoch', {}); kinderVon.clear(); offeneOrdner = new Set([...offeneOrdner].map(x => x ? alt + '/' + x : alt)); baumMalen(); } catch (e) { meldung = 'Das Programm antwortet nicht.'; zeigen(); } }; b.append(k); }
  b.append(u); b.scrollTop = y; const c = b.querySelector('[aria-current]'); if (erst && c) c.scrollIntoView({block: 'nearest'});
}
function baumZeigen(an, still) {
  $('gbaum').hidden = !an; h.classList.toggle('baum', an); $('gbk').setAttribute('aria-expanded', an);
  if (!still) try { localStorage.setItem('omdphoto-baum', an ? '1' : '0'); } catch (e) {}
  if (an) baumMalen().catch(() => { $('gbaum').textContent = 'Der Baum ließ sich nicht lesen.'; });
}
async function ordnerWaehle(p) {
  if (matchMedia('(max-width:619px)').matches) baumZeigen(false);   // auf dem iPhone liegt der Baum ueber den Bildern
  if (LOKAL) { if (p !== baumStand.offen && wechsleZu) wechsleZu(p); return; }
  zweig = [baumWurzel(), p].filter(Boolean).join('/'); if (!p) zweig = ''; meldung = ''; h.querySelector('h1').textContent = p ? p.split('/').pop() : 'Bilder'; h.scrollTop = 0; malen(); if (!$('gbaum').hidden) baumMalen();
}
// Breite des Baums: 160 bis 600 px, fuer die Bilder bleiben immer mindestens 340 px
const trenn = $('gtrenn'), breit = () => $('gbaum').getBoundingClientRect().width, baumMax = () => Math.min(600, innerWidth - 340);
function baumBreite(px, merken) {
  if (px === null) h.style.removeProperty('--bw'); else h.style.setProperty('--bw', Math.round(Math.max(160, Math.min(baumMax(), px))) + 'px');
  if (!$('gbaum').hidden) { trenn.setAttribute('aria-valuemin', 160); trenn.setAttribute('aria-valuemax', baumMax()); trenn.setAttribute('aria-valuenow', Math.round(breit())); }
  if (merken) try { if (px === null) localStorage.removeItem('omdphoto-baum-breite'); else localStorage.setItem('omdphoto-baum-breite', Math.round(breit())); } catch (e) {}
}
try { const b = +localStorage.getItem('omdphoto-baum-breite'); if (b) h.style.setProperty('--bw', b + 'px'); } catch (e) {}   // nicht begrenzen: ein kleines Fenster soll die Wahl nicht verkleinern
trenn.onpointerdown = e => {
  if (e.button) return; e.preventDefault(); const ab = e.clientX - breit(); trenn.setPointerCapture(e.pointerId); trenn.classList.add('zieht'); h.classList.add('zieht'); let bewegt = false;
  trenn.onpointermove = m => { if (!bewegt && Math.abs(m.clientX - e.clientX) < 3) return; bewegt = true; baumBreite(m.clientX - ab); };
  trenn.onlostpointercapture = () => { trenn.onpointermove = trenn.onlostpointercapture = null; trenn.classList.remove('zieht'); h.classList.remove('zieht'); if (bewegt) baumBreite(breit(), true); };
};
trenn.ondblclick = () => baumBreite(null, true);
trenn.onkeydown = e => { const d = {ArrowLeft: -20, ArrowRight: 20}[e.key]; if (d) { e.preventDefault(); baumBreite(breit() + d, true); } };
$('gbk').onclick = () => baumZeigen($('gbaum').hidden);
new ResizeObserver(() => { h.style.setProperty('--bo', h.querySelector('.kopf').offsetHeight + 'px'); h.style.setProperty('--bu', h.querySelector('.fuss').offsetHeight + 'px'); }).observe(h.querySelector('.kopf'));
new ResizeObserver(() => h.style.setProperty('--bu', h.querySelector('.fuss').offsetHeight + 'px')).observe(h.querySelector('.fuss'));

// ---- Serienbilder ----
const zahl = (n, e, m) => n.toLocaleString('de-DE') + ' ' + (n === 1 ? e : m);
// Olympus / OM System schreiben Serienmodus und Nummer in jedes Bild. Andere Kameras: mindestens 3 Bilder mit hoechstens 0,5 s Abstand.
let serien = [], serieUhr = 0, hierS = null, herkunft = '', spalten = 1, sblick = null, sbild = 1.33; var stapelAn = true;
try { stapelAn = localStorage.getItem('omdphoto-stapel') !== '0'; } catch (e) {}
function serienSpaeter() { if (!serieUhr) serieUhr = setTimeout(() => { serieUhr = 0; if (!h.hidden) serienFinden(); }, 1500); }
function serienFinden() {
  for (const g of gruppen) g.serie = null;
  serien = serienTeilen(gruppen.filter(g => g.ms && g.d.length).map(g => ({g, ordner: weg0(g), name: g.name, ms: g.ms, fein: g.fein, kam: g.kam, reihe: g.reihe, fertig: g.verrechnet})));
  for (const s of serien) for (const g of s.l) g.serie = s;
  if (reihe) { const g = reihe.l.find(q => q.d.length && q.serie); if (g) reihe = g.serie; }
  serienKnopf(); if (offen >= 0 || reihe) zeigen();
}
function serienKnopf() {
  const n = serien.length; $('gser').disabled = !n; $('gser').title = n ? 'Serienbildansicht (Taste S): ' + zahl(n, 'Serie', 'Serien') + ' gefunden' : 'Keine Serienbilder gefunden';
  $('gstap').hidden = !n; $('gstap').setAttribute('aria-pressed', stapelAn);
}
const normalListe = () => { const r = reihe, l = liste; reihe = null; ordnen(); const n = liste; reihe = r; liste = l; return n; };
const serienFolge = () => [...new Set(normalListe().map(g => g.serie).filter(Boolean))];
function serieAuf(s, g, her = 'raster') {
  if (!s) return; if (document.activeElement) document.activeElement.blur(); reihe = s; hierS = g || s.l[0]; herkunft = her; meldung = ''; sbild = 1.33;
  if (offen >= 0) { zu(); return; }   // zu() zeichnet dann die Matrix
  matrixMalen();
}
function serieZu() {
  const g = hierS, s = reihe, her = herkunft; reihe = null; $('serie').hidden = true; $('sm').replaceChildren(); if (sblick) sblick.disconnect(); meldung = ''; neuOrdnen();
  hierR = g; const i = liste.indexOf(g); if (her === 'gross' && i >= 0) { auf(i); return; }
  vglAus(true); if (rahmenAn) { zeigen(); rahmenZeigen(); return; }
  const e = [...$('gin').querySelectorAll('.b')].find(q => q.viele ? q.viele[0].serie === s : q.dataset.s === (g && g.s)); if (e) e.scrollIntoView({block: 'nearest'});
}
// Im grossen Bild: Serienansicht aus, das Bild bleibt stehen und geblaettert wird wieder durch alle
function serieAus() {
  const g = liste[offen]; reihe = null; $('serie').hidden = true; $('sm').replaceChildren(); if (sblick) sblick.disconnect(); veraltet = true; ordnen();
  const i = liste.indexOf(g); if (i < 0) { zu(); return; }
  offen = i; $('vn').textContent = g.name + ' · ' + (i + 1) + ' von ' + liste.length; $('vz').disabled = !i; $('vm').disabled = i === liste.length - 1; zeigen();
}
// ---- Tastatur in der Uebersicht ----
function rahmenKachel() {
  if (!hierR) return null; const i = liste.indexOf(hierR); if (i < 0) return null; if (i >= gezeichnet) weiter(i + 1);
  return [...$('gin').querySelectorAll('.b')].find(e => e.viele ? e.viele.includes(hierR) : e.dataset.s === hierR.s) || null;
}
function rahmenZeigen() { const e = rahmenKachel(); if (e) e.scrollIntoView({block: 'nearest'}); }
function rasterTaste(e) {   // true = erledigt
  const t = e.key.toLowerCase(), a = document.activeElement, geh = /^arrow/.test(t), alle = () => [...$('gin').querySelectorAll('.b')];
  if (e.defaultPrevented || a && /^(SELECT|INPUT|TEXTAREA)$/.test(a.tagName)) return false;
  let k = rahmenKachel();
  if (geh) {
    e.preventDefault(); if (a && a !== document.body) a.blur(); let l = alle(); if (!l.length) return true;
    if (!k || !rahmenAn) {   // erster Druck: der Rahmen erscheint dort, wo man gerade ist
      const oben = h.querySelector('.kopf').offsetHeight, sieht = q => { const r = q.getBoundingClientRect(); return r.bottom > oben + 30 && r.top < innerHeight - 90; };
      if (!k || !sieht(k)) k = l.find(sieht) || l[0];
    } else { let n = rasterNachbar(l, k, t); if (!n && (t === 'arrowright' || t === 'arrowdown') && gezeichnet < liste.length) { weiter(gezeichnet + STUFE); l = alle(); n = rasterNachbar(l, k, t); } if (!n) return true; k = n; }
    hierR = k.viele ? k.viele[0] : gruppen.find(g => g.s === k.dataset.s); ankern(k.viele ? k.viele.map(g => g.s) : [hierR.s], ''); rahmenAn = true; if (meldung) meldung = ''; zeigen(); k.scrollIntoView({block: 'nearest'}); return true;
  }
  if (LOKAL && (t === 'delete' || t === 'backspace') && !e.repeat) { e.preventDefault(); loeschFragen(); return true; }
  if (!rahmenAn || !k) return false;
  if (t === 'enter' || t === ' ') { if (a && a.tagName === 'BUTTON' && a.matches(':focus-visible')) return false; e.preventDefault(); if (e.repeat) return true; if (a) a.blur(); k.querySelector(t === ' ' ? '.w' : '.o').click(); return true; }
  if (e.repeat) return false;
  if (t === 'escape') { rahmenAn = false; zeigen(); return true; }
  const stern = sterneAn() && /^[0-5]$/.test(e.key); if (t !== 'd' && t !== 'b' && !stern) return false;
  if (k.viele) { meldung = 'Das ist eine ganze Serie. Mit Enter öffnen und dort die Bilder einzeln bearbeiten.'; zeigen(); return true; }
  meldung = ''; if (t === 'd') { if (LOKAL) { ankern([hierR.s], 'l'); tonneUm(hierR); } else { meldung = 'Löschen geht nur mit a-Shell oder der Mac-App.'; zeigen(); } } else if (stern) bewerten([hierR], +e.key); else bearbeiten(hierR, x => { meldung = x; zeigen(); });
  return true;
}
$('gin').addEventListener('pointerdown', () => { if (rahmenAn) { rahmenAn = false; zeigen(); } });
for (const i of ['gsort', 'gfilter']) $(i).addEventListener('change', e => e.target.blur());   // sonst verstellen die Pfeiltasten die Auswahl
const FELD = SERIE_FELD;
$('szahl').append(...Object.keys(FELD).map(n => new Option(n + ' Bilder', n))); $('szahl').value = '9';
try { const n = localStorage.getItem('omdphoto-serie-zahl'); if (FELD[n]) $('szahl').value = n; } catch (e) {}
// Genau so viele Bilder wie gewaehlt passen ohne Scrollen; quer oder hoch, je nachdem, wobei die Bilder groesser werden
function matrixLegen() {
  const m = $('sm'), W = m.clientWidth - 12, H = m.clientHeight - 12; if (!reihe || W < 50 || H < 50) return;
  const gut = matrixForm(W, H, $('szahl').value, sbild, matchMedia('(hover:hover) and (pointer:fine)').matches ? 32 : 40);
  spalten = gut.spalten; m.style.gridTemplateColumns = 'repeat(' + spalten + ',minmax(0,1fr))'; m.style.gridAutoRows = gut.hoehe + 'px'; m.classList.toggle('eng', gut.breite < 170);
}
new ResizeObserver(() => { matrixLegen(); for (const e of $('sm').children) e.scharf = false; matrixSchaerfen(); }).observe($('sm'));
function matrixMalen() {
  ordnen(); if (liste.length < 2) { herkunft = 'raster'; serieZu(); return; }
  if (!liste.includes(hierS)) hierS = liste[Math.min(liste.length - 1, Math.max(0, reihe.l.indexOf(hierS)))];
  const m = $('sm'), y = m.scrollTop, alt = m.reihe === liste[0]; $('serie').hidden = false; $('srest').hidden = $('sweg').hidden = !LOKAL;
  if (sblick) sblick.disconnect(); sblick = new IntersectionObserver(es => { for (const e of es) { e.target.nah = e.isIntersecting; if (!e.isIntersecting && e.target.scharf) { const g = e.target.g, i = new Image(); i.alt = ''; i.src = g.klein || g.mini || ''; e.target.scharf = false; if (i.src) e.target.firstChild.replaceChildren(i); } } matrixSchaerfen(); }, {root: m, rootMargin: '60%'});
  m.replaceChildren(...liste.map((g, i) => {
    const e = document.createElement('div'), o = document.createElement('button'), u = document.createElement('div'), n = document.createElement('span'), s = document.createElement('span'), w = document.createElement('button'), b = document.createElement('b');
    e.className = 'sb'; e.g = g; o.className = 'so'; o.setAttribute('aria-label', 'Bild ' + (i + 1) + ', ' + g.name + ', groß ansehen'); o.onclick = () => { hierS = g; auf(liste.indexOf(g)); };
    u.className = 'su'; b.textContent = i + 1; n.className = 'sn'; n.textContent = g.name; s.className = 'ss'; w.className = 'sh'; w.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/></svg>'; w.setAttribute('aria-label', g.name + ' markieren'); w.onclick = () => { hierS = g; umschalten([g]); };
    u.append(b, n, s, w); if (LOKAL) { const k = document.createElement('button'); k.className = 'sk'; k.innerHTML = KORB; k.setAttribute('aria-label', g.name + ' zum Löschen markieren'); k.title = 'Zum Löschen markieren (Taste D). Mit gedrückter Umschalttaste ⇧: für alle bis hierher'; k.onclick = () => { hierS = g; tonneUm(g); }; u.append(k); }
    if (g.klein || g.mini) { const q = new Image(); q.alt = ''; q.onload = () => { const v = q.naturalWidth / q.naturalHeight; if (!i && Math.abs(v - sbild) > .1) { sbild = v; matrixLegen(); } }; q.src = g.klein || g.mini; o.append(q); }
    e.append(o, u); sblick.observe(e); return e;
  }));
  m.reihe = liste[0]; matrixLegen(); m.scrollTop = alt ? y : 0;
  const f = serienFolge(), nr = f.indexOf(reihe); $('svor').disabled = nr < 1; $('snach').disabled = nr < 0 || nr === f.length - 1; $('svor').style.opacity = $('svor').disabled ? .35 : 1; $('snach').style.opacity = $('snach').disabled ? .35 : 1;
  m.titel = reihe.name + (nr >= 0 && f.length > 1 ? ' ' + (nr + 1) + ' von ' + f.length : ''); zeigen(); zeigeHier();
}
function zeigeHier() { const e = [...$('sm').children].find(q => q.g === hierS); if (e) e.scrollIntoView({block: 'nearest'}); }
function matrixZeigen() {
  let m = 0, t = 0;
  for (const e of $('sm').children) { const a = wahl.has(e.g.s), b = tonne.has(e.g.s); m += a; t += b; e.classList.toggle('an', a); e.classList.toggle('weg', b); e.classList.toggle('hier', e.g === hierS); e.querySelector('.ss').textContent = sterneAn() ? '★'.repeat(e.g.sterne || 0) : ''; e.querySelector('.sh').setAttribute('aria-pressed', a); const k = e.querySelector('.sk'); if (k) k.setAttribute('aria-pressed', b); }
  const tagW = document.createElement('span'); tagW.className = 'sd';
  const x = $('sname'), b = document.createElement('b'), z = liste[0] && liste[0].zeit; b.textContent = $('sm').titel || 'Serie'; if (z) tagW.textContent = ' · ' + z.slice(8, 10) + '.' + z.slice(5, 7) + '.' + z.slice(0, 4) + ' ' + z.slice(11);
  x.replaceChildren(b, meldung ? ' · ' + meldung : ' · ' + zahl(liste.length, 'Bild', 'Bilder'), meldung ? '' : tagW, meldung ? '' : (m ? ' · ' + m + ' markiert' : '') + (t ? ' · ' + t + ' zum Löschen' : ''));
  const r = rest(); $('srest').textContent = !r.length && t ? 'Löschmarken entfernen' : 'Rest zum Löschen'; $('sweg').textContent = t ? t + ' löschen …' : 'Löschen …'; $('sweg').style.opacity = t ? 1 : .45;
}
const rest = () => liste.filter(g => !wahl.has(g.s) && !tonne.has(g.s) && !g.sterne);
hilfen({'#gheim': 'Fenster schließen, zurück zur omdphoto-Startseite', '#gwechsel': 'Ein anderes Verzeichnis auswählen', '#mehrl': 'Bilder aus einem weiteren Ordner dazunehmen', '#geinst': 'Einstellungen', '#gzurueck': 'Verzeichnis schließen',
  '#gart [data-v=jpg]': 'Nur JPEG-Bilder zeigen', '#gart [data-v=raw]': 'Nur RAW-Bilder zeigen', '#gart [data-v=alles]': 'JPEG, RAW und Filme zeigen', '#gsort': 'Reihenfolge der Bilder', '#gfilter': 'Welche Bilder gezeigt werden: alle, markierte, zum Löschen markierte oder mit Sternen',
  '#galle': 'Alle gezeigten Bilder markieren oder die Markierung aufheben', '#gstern': 'Den markierten Bildern Sterne geben (einzelnes Bild: Tasten 1 bis 5)', '#gfoto': 'Markierte Bilder in die Fotos-App übernehmen', '#gfdl': 'Bilder an FotoDownload übergeben: umbenennen, einsortieren, kopieren',
  '#gbearb,#vb': 'Bild in deinem Bearbeitungsprogramm öffnen, RAW wenn vorhanden (Taste B)', '#gladen': window.OMD_EIGEN ? 'Bilder umbenennen und in Ordner einsortieren' : 'Bilder in den Zielordner kopieren, dabei umbenennen und einsortieren', '#gweg,#vl,#sweg': 'Zum Löschen markierte Bilder löschen, vorher kommt eine Nachfrage (Entf- oder Löschtaste)', '#gteil,#vs': KOPIE ? 'Kopien in einen Ordner legen, von dort im Finder teilen. Direkt teilen geht in „Verwalten“' : 'An andere Programme oder Geräte weitergeben',
  '#svor': 'Vorige Serie (Taste Bild auf)', '#snach': 'Nächste Serie (Taste Bild ab)', '#srest': 'Alle Bilder der Serie ohne Markierung und ohne Sterne zum Löschen markieren',
  '#vzu': 'Großes Bild schließen (Enter oder Esc)', '#vd,#vd2': 'Zum Löschen markieren, gelöscht wird noch nichts (Taste D)', '#vw,#vw2': 'Bild markieren oder Markierung aufheben (Leertaste)', '#vz': 'Voriges Bild (Taste ←)', '#vm': 'Nächstes Bild (Taste →)',
  '#vplus': 'Größer, in Schritten von 10 % (Taste +)', '#vminus': 'Kleiner, in Schritten von 10 % (Taste −)', '#vaus': 'Vollbild beenden (Taste F)', '#vgross': 'Vollbild: nur das Bild und eine dünne Leiste (Taste F)', '#ve': 'Aufnahmedaten ein- und ausblenden (Taste I)', '.zb': 'Zählen: Bilder, Markierungen und Sterne in diesem Verzeichnis (Taste #)', '#vart button': 'JPEG oder RAW zeigen (Taste R)', '#vsterne': 'Sterne geben (Tasten 1 bis 5, 0 entfernt sie)'});
$('srest').onclick = () => {
  const r = rest(), t = liste.filter(g => tonne.has(g.s));
  if (!r.length) { if (t.length) markieren(t, ''); return; }
  if (r.length + t.length === liste.length) { kurz('Zuerst die Bilder markieren oder mit Sternen versehen, die bleiben sollen.'); return; }
  markieren(r, 'l');
};
$('sweg').onclick = () => loeschFragen();
// Scharfe Bilder in Kachelgroesse, zwei gleichzeitig, nur in der Naehe des Ausschnitts
let schaerftS = 0;
async function matrixSchaerfen() {
  while (schaerftS < 2 && reihe && offen < 0) {
    const e = [...$('sm').children].find(q => q.nah && !q.scharf && !q.laeuft && !q.ohne); if (!e) return;
    schaerftS++; e.laeuft = true;
    try {
      const o = e.firstChild, {blob} = await bild(e.g); if (!blob) { e.ohne = true; if (!o.firstChild) o.textContent = 'Keine Vorschau'; continue; }
      const u = adr(blob), i = new Image(); i.src = u;
      try {
        await i.decode(); if (!e.isConnected) continue;
        const d = devicePixelRatio || 1, q = Math.min(1, o.clientWidth * d / i.naturalWidth, o.clientHeight * d / i.naturalHeight), c = document.createElement('canvas'); c.width = Math.max(1, Math.round(i.naturalWidth * q)); c.height = Math.max(1, Math.round(i.naturalHeight * q));
        const z = c.getContext('2d', {colorSpace: 'display-p3'}) || c.getContext('2d'); z.imageSmoothingQuality = 'high'; z.drawImage(i, 0, 0, c.width, c.height);   // P3: Canvas kennt sonst nur sRGB
        o.replaceChildren(c); e.scharf = true;
        const v = i.naturalWidth / i.naturalHeight; if (e.g === liste[0] && Math.abs(v - sbild) > .1) { sbild = v; matrixLegen(); }
      } finally { i.src = ''; URL.revokeObjectURL(u); }
    } catch (x) { e.ohne = true; } finally { e.laeuft = false; schaerftS--; }
  }
}
function serieTaste(e) {
  const t = e.key.toLowerCase(), i = liste.indexOf(hierS), geh = {arrowleft: -1, arrowright: 1, arrowup: -spalten, arrowdown: spalten}[t], a = document.activeElement;
  if (a && a.tagName === 'SELECT') { if (t === 's' || t === 'escape') a.blur(); else if (geh || t === ' ' || t === 'enter') return; }
  if (geh) { e.preventDefault(); let n = i + geh; if (n >= liste.length && t === 'arrowdown' && Math.floor(i / spalten) < Math.floor((liste.length - 1) / spalten)) n = liste.length - 1; if (n >= 0 && n < liste.length) { hierS = liste[n]; if (a && a !== document.body) a.blur(); zeigen(); zeigeHier(); } return; }
  if (t === 'pageup' || t === 'pagedown') { e.preventDefault(); $(t === 'pageup' ? 'svor' : 'snach').click(); return; }
  if (e.repeat) { if (t === ' ') e.preventDefault(); return; }
  if (t === 's' || t === 'escape') { e.preventDefault(); serieZu(); return; }
  if (t === 'enter') { if (a && a.tagName === 'BUTTON') return; e.preventDefault(); auf(i); return; }
  if (t === ' ' || t === 'd') { e.preventDefault(); if (a) a.blur(); meldung = ''; if (t === 'd') tonneUm(hierS); else umschalten([hierS]); return; }
  if (LOKAL && (t === 'delete' || t === 'backspace')) { e.preventDefault(); loeschFragen(); return; }
  if (t === 'b') { bearbeiten(hierS, x => { meldung = x; zeigen(); }); return; }
  if (sterneAn() && /^[0-5]$/.test(e.key)) { meldung = ''; bewerten([hierS], +e.key); }
}
// Umschalttaste + Klick: der Bereich vom zuletzt angeklickten Bild bis hierher bekommt dasselbe wie dieses:
// markieren oder Markierung weg (Kreis), zum Loeschen markieren oder das zuruecknehmen (Papierkorb).
let anker = [], ankerArt = '', ankerAn = true;   // ankerArt: 'm' = Kreis, 'l' = Papierkorb, '' = nur angeklickt
function ankern(m, wie) { anker = m; ankerArt = wie; ankerAn = !wie || !m.every(s => (wie === 'm' ? wahl : tonne).has(s)); }   // vor dem Umschalten aufrufen
for (const [i, was] of [['gin', '.b'], ['sm', '.sb']]) {
  $(i).addEventListener('mousedown', e => { if (e.shiftKey) e.preventDefault(); });
  $(i).addEventListener('click', e => {
    const k = e.target.closest(was); if (!k) return; const m = k.viele ? k.viele.map(g => g.s) : [k.g ? k.g.s : k.dataset.s], knopf = e.target.closest('.w,.sh') ? 'm' : e.target.closest('.korb,.sk') ? 'l' : '';
    if (!e.shiftKey) { ankern(m, knopf); return; }
    e.preventDefault(); e.stopPropagation(); const l = liste.map(g => g.s); if (!anker.some(s => l.includes(s))) { anker = m; ankerArt = ''; }
    const wie = LOKAL ? knopf || ankerArt || 'm' : 'm', an = wie === ankerArt ? ankerAn : true, ziel = wie === 'm' ? wahl : tonne, andre = wie === 'm' ? tonne : wahl;
    const b = new Set(bereichVon(l, anker, m)), d = liste.filter(g => b.has(g.s)), um = d.filter(g => an ? !ziel.has(g.s) && !andre.has(g.s) : ziel.has(g.s)), bleibt = an ? d.filter(g => andre.has(g.s)).length : 0; if (k.g) hierS = k.g;
    if (um.length) { markieren(um, an ? wie : ''); if (an && wie === 'm') vorsorgen(um); }
    if (bleibt) meldung = zahl(bleibt, 'Bild bleibt', 'Bilder bleiben') + (wie === 'm' ? ' zum Löschen markiert.' : ' markiert, nicht zum Löschen.'); zeigen();
  }, true);
}
const andere = d => { const f = serienFolge(), s = f[f.indexOf(reihe) + d]; if (s) serieAuf(s, s.l[0], 'raster'); };
$('svor').onclick = () => andere(-1); $('snach').onclick = () => andere(1); $('szu').onclick = serieZu;
$('szahl').onchange = e => { try { localStorage.setItem('omdphoto-serie-zahl', e.target.value); } catch (x) {} matrixLegen(); for (const q of $('sm').children) q.scharf = false; e.target.blur(); zeigeHier(); matrixSchaerfen(); };
$('gstap').onclick = () => { stapelAn = !stapelAn; try { localStorage.setItem('omdphoto-stapel', stapelAn ? '1' : '0'); } catch (e) {} serienKnopf(); neuOrdnen(); };
// Aus der Uebersicht: die Serie unter dem Mauszeiger, sonst die erste, die gerade zu sehen ist
let zeigtAuf = null; $('gin').addEventListener('pointerover', e => { const b = e.target.closest && e.target.closest('.b'); zeigtAuf = b && e.pointerType === 'mouse' ? b : null; }); $('gin').addEventListener('pointerleave', () => { zeigtAuf = null; });
$('gser').onclick = () => {
  const von = e => { if (!e) return null; if (e.viele) return e.viele[0].serie.l[0]; const g = gruppen.find(q => q.s === e.dataset.s); return g && g.serie ? g : null; }, oben = h.querySelector('.kopf').offsetHeight;
  let g = von(rahmenAn ? rahmenKachel() : zeigtAuf && zeigtAuf.isConnected ? zeigtAuf : null);
  if (!g) for (const e of $('gin').querySelectorAll('.b')) { const r = e.getBoundingClientRect(); if (r.bottom < oben + 20) continue; if (r.top > innerHeight) break; if ((g = von(e))) break; }
  if (!g) { const s = serienFolge()[0] || serien[0]; g = s && s.l[0]; } if (g) serieAuf(g.serie, g);
};
$('vser').onclick = $('vser2').onclick = () => { if (reihe) { serieAus(); return; } const g = sichtbar()[offen]; if (g && g.serie) serieAuf(g.serie, g, 'gross'); };
serienKnopf();

// Fragefenster; liegt im Vollbild mit darin, sonst waere es dort nicht zu sehen. Antwort: Kennung des Knopfs oder ''
let fragt = null;
function frage(titel, texte, knoepfe, dazu) {
  if (fragt) fragt('');
  return new Promise(fertig => {
    const f = document.createElement('div'), i = document.createElement('div'), t = document.createElement('h2'), z = document.createElement('div'), vorher = document.activeElement;
    f.id = 'frage'; f.setAttribute('role', 'alertdialog'); f.setAttribute('aria-modal', 'true'); f.setAttribute('aria-label', titel); t.textContent = titel; i.append(t);
    for (const x of texte) if (x) { const p = document.createElement('p'); if (x[0] === '!') p.className = 'warn'; p.textContent = x.replace(/^!/, ''); i.append(p); }
    if (dazu) i.append(dazu);
    z.className = 'z'; f.append(i); i.append(z);
    const zu = a => { if (fragt !== zu) return; fragt = null; f.remove(); if (vorher && vorher.focus) vorher.focus(); fertig(a); }; fragt = zu;
    for (const [k, w, c] of knoepfe) { const b = document.createElement('button'); b.textContent = w; b.dataset.k = k; if (c) b.className = c; b.onclick = () => zu(k); z.append(b); }
    f.onclick = e => { if (e.target === f && !f.dataset.fest) zu(''); };
    (offen >= 0 ? $('voll') : h).append(f); if (z.firstChild) z.firstChild.focus();
  });
}
addEventListener('keydown', e => {
  if (h.hidden || e.metaKey || e.ctrlKey || e.altKey) return;
  if (fragt) { if (e.key === 'Escape' && !$('frage').dataset.fest) fragt(''); return; }
  if (e.key === '#') { const nd = document.getElementById('nd'), a = document.activeElement; if (e.repeat || nd && !nd.hidden || a && /^(INPUT|TEXTAREA)$/.test(a.tagName)) return; e.preventDefault(); zahlUm(); return; }
  if (reihe && offen < 0) { serieTaste(e); return; }
  if (offen < 0) {
    if (!(document.getElementById('nd') && !document.getElementById('nd').hidden) && rasterTaste(e)) return;
    const nd = document.getElementById('nd'), a = document.activeElement;
    if (e.key.toLowerCase() === 't' && !e.repeat && !$('gbk').hidden && !(nd && !nd.hidden) && !(a && /^(INPUT|TEXTAREA)$/.test(a.tagName))) { e.preventDefault(); baumZeigen($('gbaum').hidden); }
    if (e.key.toLowerCase() === 's' && !e.repeat && !(nd && !nd.hidden) && !(a && /^(INPUT|TEXTAREA)$/.test(a.tagName))) { e.preventDefault(); $('gser').click(); }
    return;
  }
  const g = sichtbar()[offen], taste = e.key.toLowerCase();
  if (taste === ' ' || taste === 'd') {
    e.preventDefault(); if (e.repeat) return; if (document.activeElement) document.activeElement.blur();   // sonst drueckt die Leertaste auch den Knopf
    const a = dran(); if (taste === 'd') tonneUm(a); else umschalten([a]);
    if (F.classList.contains('pur') && (LOKAL || taste === ' ')) kurz(tonne.has(a.s) ? 'Zum Löschen markiert' : wahl.has(a.s) ? 'Markiert' : 'Nicht markiert');
    return;
  }
  if (LOKAL && (taste === 'delete' || taste === 'backspace')) { e.preventDefault(); if (!e.repeat) loeschFragen(); return; }
  if (taste === 'enter') { const a = document.activeElement; if (a && a.tagName === 'BUTTON' && a.matches(':focus-visible')) return; e.preventDefault(); if (!e.repeat) { rahmenAn = true; zu(); } return; }
  if (taste === 's') { if (!e.repeat) { if (g.serie) $('vser').click(); else kurz('Dieses Bild gehört zu keiner Serie.'); } return; }
  if (taste === 'tab' && vergleich()) { e.preventDefault(); const a = document.activeElement, n = pins.length + 1; if (a && a !== document.body) a.blur(); waehle((aktiv + 1 + (e.shiftKey ? n - 1 : 1)) % n - 1); return; }   // rechts, links oben, links unten
  if (taste === 'p' || taste === 'l') { if (!e.repeat) anheften(taste === 'p' ? 0 : 1); return; }
  if (taste === '+' || taste === '=' || taste === '-') { e.preventDefault(); stufe(taste !== '-'); return; }
  if (taste === 'z') { if (!e.repeat && !$('v1').hidden) $('v1').click(); return; }
  if (taste === 'i') { if (!e.repeat) $('ve').click(); return; }
  if (taste === 'f') { if (!e.repeat) $(F.classList.contains('ganz') ? 'vaus' : 'vgross').click(); return; }
  if (taste === 'r') { if (!e.repeat) { if (beides(g)) $('vj').click(); else if (haupt(g)) kurz($('vj').title + '.'); } return; }
  if (taste === 'b' && !e.repeat) { bearbeiten(dran(), vsagen); return; }
  if (sterneAn() && /^[0-5]$/.test(e.key)) bewerten([dran()], +e.key); if (e.key === 'Escape') { if (vergleich()) vglAus(); else if (F.classList.contains('ganz')) ganzAus(); else zu(); } if (e.key === 'ArrowLeft') auf(offen - 1); if (e.key === 'ArrowRight') auf(offen + 1); });
// ---- Loeschen: nur mit a-Shell oder Mac-App ----
let loescht = false, abwarten = async () => {};
if (LOKAL) window.OMD_FERTIG = async () => { await abwarten(true); return !offenGesamt; };   // vor dem Aktualisieren
function entfernen(pfade) {   // geloeschte Dateien aus Ansicht und Auswahl nehmen
  const p = new Set(pfade), vorn = offen >= 0 ? sichtbar()[offen] : null; let platz = offen;
  for (const g of gruppen) g.d = g.d.filter(x => !p.has(x.f.webkitRelativePath));
  const fort = g => !g.d.length;
  if (vorn && fort(vorn)) platz = liste.slice(0, offen).filter(g => !fort(g)).length; else if (vorn) platz = liste.filter(g => !fort(g)).indexOf(vorn);
  for (const g of gruppen) if (fort(g)) { wahl.delete(g.s); tonne.delete(g.s); blickfeld.delete(g); for (const u of [g.klein, g.mini]) if (u) URL.revokeObjectURL(u); }
  gruppen = gruppen.filter(g => !fort(g)); liste = liste.filter(g => !fort(g));
  pins = pins.filter(p => !fort(p.g)); aktiv = -1; vglBauen();
  serienFinden();
  if (nur === 'l' && !tonne.size) { nur = ''; $('gfilter').value = '0'; }
  if (offen < 0) { neuOrdnen(); return; }
  veraltet = true; if (!liste.length) zu(); else if (vorn && fort(vorn)) auf(Math.min(platz, liste.length - 1)); else { offen = platz; $('vn').textContent = vorn.name + ' · ' + (offen + 1) + ' von ' + liste.length; $('vz').disabled = !offen; $('vm').disabled = offen === liste.length - 1; zeigen(); }
}
async function loeschFragen() {
  if (loescht || !LOKAL) return; loescht = true;
  try {
    const sagen = t => { if (offen >= 0) kurz(t); else { meldung = t; zeigen(); } };
    let l = (reihe ? liste : gruppen).filter(g => tonne.has(g.s)); const eins = !l.length && offen >= 0;
    if (eins) l = [dran()];
    if (!l.length) { sagen('Es ist nichts zum Löschen markiert. Dafür unter einem Bild den Papierkorb antippen.'); return; }
    await abwarten(true); if (offenGesamt) { sagen('Es werden noch Sterne gespeichert. Bitte gleich noch einmal versuchen.'); return; }
    if (sterneAn()) await Promise.race([Promise.all(l.map(g => kopf(g).catch(() => {}))), new Promise(f => setTimeout(f, 4000))]);
    const d = l.flatMap(g => g.d), paar = l.some(beides), hell = sterneAn() ? l.filter(g => g.sterne).length : 0, unklar = sterneAn() ? l.filter(g => haupt(g) && g.sterne === undefined).length : 0;
    const a = await frage((l.length === 1 ? (eins ? vergleich() ? '„' + l[0].name + '“' : 'Dieses Bild' : '1 Bild') : zahl(l.length, '', 'Bilder')) + (reihe && !eins ? ' dieser Serie' : '') + ' wirklich löschen?', [
      (l.length === 1 ? l[0].name + '. ' : '') + 'Das ' + (d.length === 1 ? 'ist 1 Datei' : 'sind ' + zahl(d.length, '', 'Dateien')) + (paar ? ' (RAW und JPEG)' : '') + '.',
      !eins && offen >= 0 && !tonne.has(sichtbar()[offen].s) ? '!Das gerade gezeigte Bild ist nicht dabei.' : '',
      hell ? '!Achtung: ' + (l.length === 1 ? 'Das Bild hat Sterne.' : zahl(hell, 'davon hat', 'davon haben') + ' Sterne.') : '',
      unklar ? '!Bei ' + zahl(unklar, 'Bild', 'Bildern') + ' ist noch nicht bekannt, ob Sterne vergeben sind.' : '',
      window.OMD_MAC ? 'Die Dateien kommen in den Papierkorb. Auf einer Speicherkarte wird der Platz erst frei, wenn du ihn leerst.' : 'Die Dateien werden endgültig gelöscht. Das lässt sich nicht rückgängig machen.'],
      [['', 'Abbrechen'], ...(eins || reihe ? [] : [['ansehen', 'Erst ansehen']]), ['ja', 'Löschen', 'rt']]);
    if (a === 'ansehen') { if (offen >= 0) zu(); nur = 'l'; ab = 0; $('gfilter').value = 'l'; art = 'alles'; meldung = ''; malen(); h.scrollTop = 0; return; }
    if (a === 'ja') await loeschen(l, !window.OMD_MAC);
  } finally { loescht = false; }
}
async function loeschen(l, endgueltig) {
  const weg = [], fehler = [], ohne = new Set(); let halt = false;
  const lauf = frage('Wird gelöscht …', [' '], [['halt', 'Anhalten']]).then(() => { halt = true; }), text = $('frage').querySelector('p'); $('frage').dataset.fest = '1'; const schliessen = fragt;
  for (let i = 0; i < l.length && !halt; i += 10) {
    text.textContent = i + ' von ' + zahl(l.length, 'Bild', 'Bildern');
    try { const a = await ruf('/api/loeschen', {endgueltig, gruppen: l.slice(i, i + 10).map(g => g.d.map(stand0))}); weg.push(...a.weg); fehler.push(...a.fehler); a.ohne.forEach(p => ohne.add(p)); }
    catch (e) { fehler.push(['', 'Das Programm antwortet nicht.']); break; }
  }
  schliessen(''); await lauf; const vorher = gruppen.length; if (weg.length) entfernen(weg);
  const n = vorher - gruppen.length, wort = endgueltig ? ' gelöscht' : ' in den Papierkorb gelegt';
  meldung = (weg.length ? zahl(n, 'Bild', 'Bilder') + ' (' + zahl(weg.length, 'Datei', 'Dateien') + ')' + wort + '.' : 'Es wurde nichts gelöscht.') + (fehler.length ? ' Nicht gelöscht: ' + fehler.slice(0, 3).map(([p, t]) => (p ? p.split('/').pop() + ' ' : '') + t).join(' · ') + (fehler.length > 3 ? ' und ' + (fehler.length - 3) + ' weitere' : '') : '');
  if (offen >= 0) { const t = meldung; $('vt').textContent = t; setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, fehler.length ? 6000 : 2000); }
  zeigen();
  const rest = l.filter(g => g.d.some(x => ohne.has(x.f.webkitRelativePath))); if (!rest.length) return;
  const a = await frage(zahl(rest.length, 'Bild', 'Bilder') + ' endgültig löschen?', ['Hier gibt es keinen Papierkorb, zum Beispiel weil es ein Netzlaufwerk ist.', '!' + zahl(rest.flatMap(g => g.d).length, 'Datei', 'Dateien') + ' würden endgültig gelöscht. Das lässt sich nicht rückgängig machen.'], [['', 'Abbrechen'], ['ja', 'Endgültig löschen', 'rt']]);
  if (a === 'ja') await loeschen(rest, true);
}
// ---- Laden in den Zielordner, umbenannt nach den Regeln von FotoDownload ----
async function ladeFragen() {
  const um = !!window.OMD_EIGEN, w = gewaehlt(), l = w.length ? w : sichtbar().filter(g => !tonne.has(g.s)); if (!l.length || loescht) return;
  const je = {jpg: l.flatMap(g => g.d.filter(x => x.art === 'jpg')), raw: l.flatMap(g => g.d.filter(x => x.art === 'raw')), alles: l.flatMap(g => g.d)};
  const o = [['jpg', 'Nur JPEG'], ['raw', 'Nur RAW'], ['alles', je.jpg.length && je.raw.length ? 'JPEG und RAW' : 'Alle Dateien']].filter(([k]) => je[k].length && (k === 'alles' || je[k].length < je.alles.length));
  if (um) o.length = 0; let was = !um && o.some(([k]) => k === art) ? art : 'alles'; const k = document.createElement('div');
  for (const [v, t] of o) { const b = document.createElement('label'), c = document.createElement('input'), s = document.createElement('span'), m = document.createElement('small'); c.type = 'radio'; c.name = 'gwas'; c.checked = v === was; c.onchange = () => { was = v; }; s.textContent = t; m.textContent = zahl(je[v].length, 'Datei', 'Dateien') + ', ' + mb(je[v].reduce((a, x) => a + x.f.size, 0)); s.append(m); b.append(c, s); k.append(b); }
  const bei = x => { const t = new Date(x.f.lastModified), z = n => String(n).padStart(2, '0'); return {path: x.f.webkitRelativePath, name: um && window.OMD_NAMEN[x.f.webkitRelativePath] || x.f.name, art: x.art, tag: t.getFullYear() + '-' + z(t.getMonth() + 1) + '-' + z(t.getDate()), zeit: z(t.getHours()) + ':' + z(t.getMinutes()) + ':' + z(t.getSeconds())}; };
  const p = document.createElement('p'), q = document.createElement('button'); p.style.marginTop = '12px'; const erstes = () => { const b = bei(je.alles[0]), t = l.find(g => g.d.length).zeit; if (t) [b.tag, b.zeit] = t.split(' '); return b; }; p.textContent = (um ? 'So heißen sie danach, zum Beispiel:' : 'Nach „' + window.OMD_ZIEL + '“, zum Beispiel als:') + '\n' + nbeispiel(erstes()); q.className = 'kn breit'; q.textContent = 'Ordner und Namen ändern …'; q.onclick = () => fragt('namen'); k.append(p, q);
  const a = await frage(zahl(l.length, 'Bild', 'Bilder') + (um ? ' umbenennen' : ' laden') + (w.length ? '' : ' (alle gezeigten)'), [um ? 'Die ' + zahl(je.alles.length, 'Datei wird', 'Dateien werden') + ' umbenannt und in Ordner einsortiert, RAW und JPEG gemeinsam. Es wird nichts kopiert oder überschrieben.' : 'Die Dateien werden kopiert. Die Originale bleiben, wo sie sind.'], [['', 'Abbrechen'], ['ja', um ? 'Umbenennen' : 'Laden', 'ja']], k);
  if (a === 'namen') { NHIER.erstes = erstes; NHIER.fertig = ladeFragen; noeffnen(); return; }
  if (a !== 'ja') return;
  const d = je[was], sterne = {}; if (sterneAn()) for (const g of l) { const n = gemerkt(g); if (n !== null) for (const x of g.d) sterne[x.f.webkitRelativePath] = n; }
  let halt = false; const lauf = frage('Wird vorbereitet …', [' '], [['halt', 'Abbrechen']]).then(() => { halt = true; }), text = $('frage').querySelector('p'), titel = $('frage').querySelector('h2'); $('frage').dataset.fest = '1'; const schliessen = fragt; let s = null;
  try {
    const einheiten = await nplan(d.map(bei), (a, n) => { text.textContent = 'Aufnahmedaten: ' + a + ' von ' + n; }, () => halt);
    if (!halt) {
      const r = await ruf('/api/ordner-laden', {pfade: d.map(x => x.f.webkitRelativePath), einheiten, sterne, um}); if (!r.ok) throw new Error('belegt'); titel.textContent = um ? 'Wird umbenannt …' : 'Wird geladen …';
      for (;;) { s = await ruf('/api/status'); if (!s.laeuft) break; if (halt) await ruf('/api/abbruch', {}); text.textContent = s.nr + ' von ' + s.anzahl + ' · ' + mb(s.bytes) + ' von ' + mb(s.gesamt); await new Promise(f => setTimeout(f, 300)); }
    }
    meldung = !s ? 'Abgebrochen.' : (s.abbruch ? 'Abgebrochen. ' : '') + zahl(s.fertig.length - s.schon, 'Datei', 'Dateien') + (um ? ' umbenannt' : ' geladen') + (s.schon ? ', ' + s.schon + (um ? ' hießen schon so' : ' lagen schon im Zielordner') : '') + '.' + (s.fehler.length ? ' ' + s.fehler.slice(0, 3).join(' · ') : '');
  } catch (e) { meldung = e.message === 'belegt' ? 'Es wird gerade schon geladen. Bitte danach noch einmal versuchen.' : 'Laden hat nicht geklappt. Ist das Laufwerk noch erreichbar?'; }
  schliessen(''); await lauf; zeigen();
  if (um && s) { try { sessionStorage.setItem('omd-meldung', meldung); } catch (e) {} location.reload(); }   // Pfade haben sich geaendert
}
// ---- An ein Bildbearbeitungsprogramm geben: das RAW, sonst das JPEG. Am Mac oeffnet es das Original direkt, sonst ueber den Teilen-Dialog. ----
let gibt = false;
async function bearbeiten(g, sagen) {
  const x = g && (g.d.find(q => q.art === 'raw') || g.d.find(q => q.art === 'jpg')); if (!x || gibt) return;
  if (!window.OMD_MAC) {
    if (!LOKAL && !/iPhone|iPad|iPod/.test(navigator.userAgent) && !(navigator.maxTouchPoints > 1)) { sagen('Direkt an ein Programm übergeben geht am Mac, wenn das Verzeichnis mit der Mac-App geöffnet ist.'); return; }
    teilen([x], sagen); return;
  }
  gibt = true; sagen('Bearbeitungsprogramm wird geöffnet …');
  try { const a = await ruf('/api/bearbeiten', {pfad: x.f.webkitRelativePath}); sagen(a.text); } catch (e) { sagen('Das Programm antwortet nicht.'); } finally { gibt = false; }
}
const vsagen = t => { $('vt').textContent = t; if (t) setTimeout(() => { if ($('vt').textContent === t) $('vt').textContent = ''; }, 5000); };
$('vb').onclick = () => bearbeiten(dran(), vsagen);
$('gbearb').onclick = () => bearbeiten(gewaehlt()[0], t => { meldung = t; zeigen(); });
if (LOKAL) {   // ---- Betrieb in a-Shell ----
  $('vd').hidden = $('vd2').hidden = $('vl').hidden = $('gweg').hidden = false; $('gladen').hidden = false; if (window.OMD_EIGEN) $('gladen').textContent = 'Umbenennen …';
  h.classList.add('lok');
  $('gweg').onclick = $('vl').onclick = loeschFragen; $('gladen').onclick = ladeFragen;
  $('mehrl').hidden = $('mehr').hidden = $('gzurueck').hidden = true; $('gfoto').hidden = false; $('geinst').onclick = () => omdEinst(); $('gheim').textContent = '✕ Schließen';
  $('gal').querySelector('h1').textContent = window.OMD_ORDNER; let aus = false, eilig = false;
  wechsleZu = async p => {
    await abwarten(true); if (offenGesamt || aus || wechselt) { meldung = 'Es werden noch Sterne gespeichert. Bitte gleich noch einmal versuchen.'; zeigen(); return; }
    wechselt = true; sag('Verzeichnis wird geöffnet …', p.split('/').pop() || baumStand.name); D.querySelector('button').hidden = true; D.hidden = false;
    try {
      const a = await ruf('/api/ordner-wechseln', {p});
      if (!a.fehler) { aus = true; try { sessionStorage.setItem('omd-art', art); sessionStorage.setItem('omd-baum-y', $('gbaum').scrollTop); } catch (e) {} location.reload(); return; }
      meldung = a.fehler;
    } catch (e) { meldung = 'Das Programm antwortet nicht.'; }
    wechselt = false; D.hidden = true; zeigen();
  };
  if (baumAn() && !matchMedia('(max-width:619px)').matches) { baumZeigen(true, true); try { const y = +sessionStorage.getItem('omd-baum-y'); if (y) setTimeout(() => { $('gbaum').scrollTop = y; }, 400); } catch (e) {} }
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
  abwarten = async (nochmal) => {   // auf das Schreiben der Sterne warten, solange es vorangeht; ein zweiter Tipp geht sofort weiter
    if (!offenGesamt || eilig) return; eilig = true; meldung = 'Sterne werden noch gespeichert …'; zeigen(); let stand0 = offenFertig, t = Date.now();
    while (offenGesamt && !aus && Date.now() - t < 10000) { await new Promise(f => setTimeout(f, 200)); if (offenFertig !== stand0) { stand0 = offenFertig; t = Date.now(); } }
    if (nochmal) { eilig = false; meldung = ''; }
  };
  $('gheim').onclick = async () => { await abwarten(); if (aus) return; aus = true; if (blick) blick.disconnect(); if (wache) wache.disconnect(); omdZu(); };
  $('gfoto').onclick = async () => {
    const p = gewaehlt().flatMap(dateien).map(x => x.f.webkitRelativePath); foto = 'Wird an die Fotos-App übergeben …'; zeigen(); let a = null;
    try { await ruf('/api/ordner-fotos', {pfade: p}); for (;;) { a = await ruf('/api/status'); if (!a.laeuft) break; foto = 'Fotos-App: ' + a.nr + ' von ' + a.anzahl; zeigen(); await new Promise(f => setTimeout(f, 400)); } } catch (e) {}
    foto = ''; meldung = a ? a.fertig.length + (a.fertig.length === 1 ? ' Datei' : ' Dateien') + ' in der Fotos-App.' + (a.fehler.length ? ' ' + a.fehler.slice(0, 3).join(' · ') : '') : 'Das Programm antwortet nicht.'; zeigen();
  };
  (async () => {   // Ordner schrittweise uebernehmen, waehrend Python noch sucht
    let ab = 0, erst = true, pause = 150; kommt = true; h.hidden = false; $('galle').disabled = $('gteil').disabled = $('gfoto').disabled = $('gstern').disabled = $('gladen').disabled = true;
    for (const b of $('gart').children) b.setAttribute('aria-pressed', b.dataset.v === art); $('gsort').value = sort;
    const p = document.createElement('p'); p.id = 'gwarte'; p.style.cssText = 'margin:40px 0;text-align:center;color:var(--ls)'; p.textContent = 'Verzeichnis wird geöffnet. Die ersten Bilder erscheinen gleich.'; $('gin').append(p); balken();
    const spaet = setTimeout(() => { p.textContent = 'Das Laufwerk antwortet langsam. Bitte noch etwas Geduld.'; }, 8000);
    while (!aus) {
      if (wechselt) { await new Promise(f => setTimeout(f, 300)); continue; }
      let a; try { a = await ruf('/api/dateien?ab=' + ab); } catch (e) { kommt = false; meldung = 'Das Programm antwortet nicht. Bitte über das omdphoto-Symbol neu starten.'; zeigen(); return; }
      if (wechselt) continue;   // Antwort koennte schon zum neuen Verzeichnis gehoeren
      if (a.eintraege.length) { ab += a.eintraege.length; einlesen(a.eintraege.filter(Boolean).map(e => new NetzDatei(...e)), !erst, true);
        if (erst) try { const v = sessionStorage.getItem('omd-art'); sessionStorage.removeItem('omd-art'); if (v && v !== art && gruppen.some(g => v === 'alles' || g.d.some(x => x.art === v))) { art = v; neuOrdnen(); } } catch (e) {}
        erst = false; clearTimeout(spaet); }
      if (a.fertig && ab >= a.anzahl) break;
      if (ab >= a.anzahl) { await new Promise(f => setTimeout(f, pause)); pause = Math.min(4000, pause * 1.6); }
    }
    kommt = false; clearTimeout(spaet); if (erst) einlesen([]); balken();
    try { const t = sessionStorage.getItem('omd-meldung'); if (t) { sessionStorage.removeItem('omd-meldung'); meldung = t; zeigen(); } } catch (e) {}
  })();
  setInterval(() => { if (!aus) ruf('/api/status').catch(() => {}); }, 2000);
  return;
}
// Solange iOS nach der Auswahl die Dateiliste zusammenstellt, erfaehrt die Seite nichts. Darum liegt der Hinweis
// schon hinter der Dateien-Auswahl und ist zu sehen, sobald sie zugeht.
const W = document.createElement('div'); W.id = 'warte'; W.hidden = true; W.setAttribute('role', 'status');
W.innerHTML = '<style>#warte{position:fixed;inset:0;z-index:29;background:var(--bg);display:grid;place-items:center;padding:24px}#warte>div{width:100%;max-width:420px}#warte h2{margin:0 0 8px;font-size:22px}#warte p{color:var(--ls);margin:14px 0 0}#warte button{font:inherit;color:inherit;border:0;margin-top:20px;width:100%;min-height:50px;border-radius:12px;background:var(--li)}@keyframes lauf{from{transform:translateX(-100%)}to{transform:translateX(330%)}}#warte.offen b{width:30%;animation:lauf 1.5s linear infinite}@media (hover:hover) and (pointer:fine){#warte{font-size:14px}#warte h2{font-size:18px}#warte button{min-height:40px}}</style><div><h2></h2><i><b></b></i><p></p><button>Ausblenden</button></div>';
document.body.append(W);
const warte = (t, p) => { W.querySelector('h2').textContent = t; W.querySelector('p').textContent = p; W.classList.add('offen'); W.hidden = false; };
W.querySelector('button').onclick = () => { W.hidden = true; };
// Chrome, Edge und Brave nennen den Dialog von <input webkitdirectory> "Hochladen", obwohl nichts hochgeladen wird.
// Darum dort die Ordnerauswahl mit reinem Lesezugriff. Die Dateien bekommen denselben Pfad, den der alte Weg geliefert haette.
const PICK = 'showDirectoryPicker' in window;
async function ordnerLesen(wurzel, melde) {
  const l = []; const offenO = [[wurzel, wurzel.name]];
  while (offenO.length) {
    const [o, pfad] = offenO.pop(), d = [];
    try { for await (const e of o.values()) { if (e.name[0] === '.' || e.name === '@eaDir' || e.name === '#recycle') continue; if (e.kind === 'directory') offenO.push([e, pfad + '/' + e.name]); else if (ARTEN[e.name.split('.').pop().toUpperCase()]) d.push(e); } }
    catch (e) { if (o === wurzel) throw e; continue; }
    for (let i = 0; i < d.length; i += 50) {
      const t = await Promise.all(d.slice(i, i + 50).map(e => e.getFile().catch(() => null)));
      for (const f of t) if (f) { Object.defineProperty(f, 'webkitRelativePath', {value: pfad + '/' + f.name}); l.push(f); }
      melde(l.length);
    }
  }
  return l;
}
async function ordnerWaehlen(dazu) {
  let o; try { o = await showDirectoryPicker({id: 'omdphoto', mode: 'read'}); } catch (e) { if (e.name !== 'AbortError') { warte('Verzeichnis lässt sich nicht öffnen', 'Der Browser hat die Auswahl abgelehnt.'); W.classList.remove('offen'); } return; }
  if (dazu) { kommt = true; balken(); } else warte('Verzeichnis wird geöffnet …', 'Bilder werden gesucht …');
  try {
    const l = await ordnerLesen(o, n => { if (!dazu) W.querySelector('p').textContent = n.toLocaleString('de-DE') + ' Dateien gefunden'; });
    kommt = false; if (dazu) { if (!h.hidden) einlesen(l, true); } else { einlesen(l); W.hidden = true; }
  } catch (e) { kommt = false; if (dazu) { meldung = 'Das Verzeichnis ließ sich nicht lesen.'; balken(); zeigen(); } else { warte('Verzeichnis lässt sich nicht lesen', 'Ist das Laufwerk noch verbunden?'); W.classList.remove('offen'); } }
}
for (const i of ['ordner', 'einzeln']) {
  $(i).onclick = e => PICK && i === 'ordner' ? (e.preventDefault(), ordnerWaehlen(false)) : setTimeout(() => warte('Verzeichnis wird geöffnet …', 'Dein Gerät stellt die Dateiliste zusammen. Bei Netzlaufwerken und großen Ordnern kann das dauern, und das Gerät verrät nicht, wie weit es ist. Danach öffnen sich die Bilder von selbst. Schneller geht es, wenn du zuerst einen kleinen Unterordner öffnest und den Rest danach mit „＋ Ordner“ dazulädst.'), 250);
  $(i).addEventListener('cancel', () => setTimeout(() => { W.hidden = true; }, 300));
  $(i).onchange = e => {
    const l = [...e.target.files]; e.target.value = '';
    warte(l.length.toLocaleString('de-DE') + (l.length === 1 ? ' Datei gefunden' : ' Dateien gefunden'), 'Die Übersicht wird aufgebaut …');
    setTimeout(() => { einlesen(l); W.hidden = true; }, 60);
  };
}
$('mehr').onclick = e => PICK ? (e.preventDefault(), ordnerWaehlen(true)) : setTimeout(() => { kommt = true; balken(); }, 250);
$('mehr').addEventListener('cancel', () => setTimeout(() => { kommt = false; balken(); }, 300));
$('mehr').onchange = e => { const l = [...e.target.files]; e.target.value = ''; kommt = false; if (!h.hidden) einlesen(l, true); };
})();
/*GALERIE-ENDE*/
</script></body></html>"""
RAW_ARTEN = ("orf", "ori", "nef", "nrw", "cr2", "cr3", "arw", "sr2", "raf", "rw2", "rwl", "pef", "srw", "dng")   # wie ARTEN in galerie.js
MEDIEN = {**dict.fromkeys(RAW_ARTEN, "application/octet-stream"), "jpg": "image/jpeg", "jpeg": "image/jpeg",
          "mov": "video/quicktime", "mp4": "video/mp4"}
STERNE_DATEI = os.path.join(ABLAGE, ".sterne.json")
STERNE_AN = "sterne=0" not in sys.argv[1:]


def neuer_ordner(wurzel, basis=None):
    """wurzel = was gezeigt wird, basis = oberstes Verzeichnis im Baum (wurzel liegt darin)."""
    return {"wurzel": wurzel, "basis": basis or wurzel, "liste": [], "index": {}, "fertig": wurzel is None}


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


def ordner_oeffnen(wurzel, basis=None):
    global ordner
    ordner = neuer_ordner(os.path.abspath(wurzel), basis)
    threading.Thread(target=ordner_suchen, args=(ordner,), daemon=True).start()


def unter(p, basis):
    """Liegt p in basis (oder ist es selbst)?"""
    return (p.rstrip("/") + "/").startswith(basis.rstrip("/") + "/")


# ---------- Verzeichnisbaum: listet nur Ordnernamen, immer erst beim Aufklappen ----------
KEIN_ORDNER = (".app", ".photoslibrary", ".photolibrary", ".lrdata", ".lrcat-data", ".bundle", ".framework", ".cocatalog", ".cocatalogdb")


def baum_ort(p):
    """Pfad im Baum ("" = oberstes Verzeichnis) -> echter Ordner; None, wenn er nicht darin liegt."""
    teile = [t for t in str(p).split("/") if t]
    if not ordner["basis"] or any(t.startswith(".") for t in teile):
        return None
    echt = os.path.join(ordner["basis"], *teile)
    return echt if os.path.isdir(echt) and unter(os.path.realpath(echt), os.path.realpath(ordner["basis"])) else None


def baum_kinder(p):
    ort = baum_ort(p)
    if not ort:
        return {"fehler": "nicht erreichbar"}
    try:
        with os.scandir(ort) as es:
            return {"kinder": [e.name for e in es if not e.name.startswith(".") and e.name not in ("@eaDir", "#recycle")
                               and not e.name.lower().endswith(KEIN_ORDNER) and e.is_dir(follow_symlinks=False)]}
    except OSError as e:
        return {"fehler": "nicht lesbar (%s)" % (e.strerror or e)}


def baum_stand():
    b, w = ordner["basis"], ordner["wurzel"]
    return {"name": os.path.basename(b.rstrip("/")) or b, "offen": "" if b == w else os.path.relpath(w, b), "hoch": MAC and b != "/"}


def ordner_wechseln(p):
    ort = baum_ort(p)
    if not ort:
        return "Dieses Verzeichnis ist nicht mehr erreichbar."
    if job["laeuft"] and umbenennt():
        return "Es wird gerade umbenannt. Bitte danach wechseln."
    if MAC and zeile_lesen("letzter.txt") == ordner["wurzel"]:
        zeile_merken("letzter.txt", ort)
        zeile_merken("letzter_basis.txt", ordner["basis"])
    ordner_oeffnen(ort, ordner["basis"])
    return ""


def zeile_merken(name, text):
    with open(os.path.join(EIGEN, name), "w", encoding="utf-8") as f:
        f.write(text)


def waehlen_mac(art):
    """Auswahlfenster von macOS; "letzter" und der Zielordner stehen als Text neben dem Programm."""
    global ZIEL, GEAENDERT, GELADEN
    if art == "letzter":
        wo, basis = zeile_lesen("letzter.txt"), zeile_lesen("letzter_basis.txt")
        if not wo or not os.path.isdir(wo):
            lage.update(phase="aus", text="Es wurde noch kein Verzeichnis geöffnet." if not wo else
                        "Das zuletzt geöffnete Verzeichnis ist nicht erreichbar. Ist das Netzlaufwerk verbunden? Sonst bitte neu auswählen.")
            return
    else:
        basis = ""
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
    if not basis or not unter(wo, basis) or not os.path.isdir(basis):
        basis = wo
    zeile_merken("letzter.txt", wo)
    zeile_merken("letzter_basis.txt", basis)
    ordner_oeffnen(wo, basis)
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
    ("Beim ersten Mal fragt das Gerät um Erlaubnis.", "Beim ersten Mal fragt macOS, ob omdphoto die Fotos-App steuern darf. Bitte erlauben."),
]


QUELLE = os.environ.get("OMDPHOTO_QUELLE", "https://app-laden.github.io/omdphoto")
neustart = [None]   # Mac: Angabe, womit das neue Programm weitermacht


def zahlen(v):
    return tuple(int(x) for x in v.split("."))


def aktualisieren(version, weiter):
    """Laedt die neue Fassung dieser Datei, prueft sie und ersetzt sich selbst. Antwort: "" oder ein Fehlertext."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or "") or zahlen(version) <= zahlen(VERSION):
        return "Es gibt keine neuere Version."
    if job["laeuft"]:
        return "Es wird gerade geladen. Bitte danach aktualisieren."
    adresse, datei = QUELLE + "/omdphoto.py?v=" + version, os.path.abspath(__file__)
    try:
        if MAC:   # curl kennt immer die Zertifikate des Systems, Python am Mac nicht
            a = subprocess.run(["curl", "-fsSL", "--max-time", "60", adresse], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if a.returncode:
                raise OSError("curl")
            roh = a.stdout
        else:
            with urllib.request.urlopen(adresse, timeout=30) as a:
                roh = a.read()
        text = roh.decode("utf-8")
        da = re.search(r'^VERSION = "([\d.]+)"$', text, re.M)
        compile(text, "omdphoto.py", "exec")
    except (OSError, ValueError, SyntaxError):
        return "Laden hat nicht geklappt. Ist das Gerät im Internet (nicht im WLAN der Kamera)? Die bisherige Version bleibt erhalten."
    if not da or zahlen(da[1]) < zahlen(version) or "def main():" not in text:
        return "Die neue Version ist noch nicht überall verfügbar. Bitte in etwa 10 Minuten noch einmal versuchen."
    try:
        with schreib_sperre:   # nicht mitten in eine Bilddatei hinein
            with open(datei + ".neu", "wb") as f:
                f.write(roh)
            os.replace(datei + ".neu", datei)
    except OSError as e:
        return "Das Programm ließ sich nicht ablegen (%s)." % (e.strerror or e)
    if MAC:
        neustart[0] = "kamera" if weiter == "/kamera" else "letzter" if weiter == "/ordner" and zeile_lesen("letzter.txt") == ordner["wurzel"] else "start"
    return ""


# Hinweis auf eine neue Version: Knopf in der Kopfzeile, nie ueber einem Bild. Ohne Internet passiert nichts.
NEUHEIT = """<script>window.omdZu=async()=>{try{await fetch('/api/ende',{method:'POST',headers:{'X-Kamerabilder':'1'},body:'{"heim":true}'})}catch(e){}
 window.close();setTimeout(()=>{document.body.innerHTML='<p style="padding:40px 24px">Geschlossen. Zurück geht es über das omdphoto-Symbol. Bleibt dieses Fenster stehen, kannst du es schließen.</p>'},400)};
// Einstellungen ueber der laufenden Seite; neu geladen wird nur, wenn sich etwas geaendert hat
window.omdEinst=()=>{const r=document.createElement('iframe');r.src='/?einst';r.title='Einstellungen';r.style.cssText='position:fixed;inset:0;width:100%;height:100%;border:0;z-index:80;background:transparent;color-scheme:normal';
 const zu=e=>{if(e.source!==r.contentWindow||e.origin!==location.origin)return;removeEventListener('message',zu);r.remove();focus();if(e.data==='neu')location.reload()};addEventListener('message',zu);r.onload=()=>r.contentWindow.focus();document.body.append(r)};
if(self===top)addEventListener('pagehide',()=>{fetch('/api/weg',{method:'POST',keepalive:true,headers:{'X-Kamerabilder':'1'},body:'{}'}).catch(()=>{})});
if(__M__&&self===top)(async()=>{let id='';for(;;){try{const s=await(await fetch('/api/status',{cache:'no-store',headers:{'X-Kamerabilder':'1'}})).json();if(s.version!=='__V__')return;if(id&&s.id!==id){window.close();return}id=s.id}catch(e){}   // ein neuer Start hat uebernommen: dieses Fenster ist ueberholt
 await new Promise(f=>setTimeout(f,2000))}})();
(async()=>{if(self!==top)return;
const kopf=document.querySelector('header h1'),vz=document.createElement('small');if(kopf&&location.pathname!=='/'){vz.textContent='Version __V__';vz.title='Version des Programms';vz.style.cssText='color:var(--ls);font-size:12px;white-space:nowrap';kopf.after(vz);const st=document.createElement('style');st.textContent='@media(max-width:900px){header h1+small{display:none}}';document.head.append(st)}
const jetzt='__V__',mac=__M__,z=v=>v.split('.').reduce((a,x)=>a*1000+ +x,0);await new Promise(f=>setTimeout(f,1500));
let v='';for(;;){
 try{v=(await(await fetch('__Q__/version.txt?'+Date.now(),{cache:'no-store',signal:AbortSignal.timeout(8000)})).text()).trim()}catch(e){v=''}
 if(/^\\d+\\.\\d+\\.\\d+$/.test(v)&&z(v)>z(jetzt))break;
 await new Promise(f=>setTimeout(f,30000));   // danach beim Anklicken des Fensters, sonst alle 10 Minuten
 await new Promise(f=>{addEventListener('focus',f,{once:true});setTimeout(f,600000)})}
const k=document.createElement('button'),o=document.querySelector('#gal .kopf h1,header h1');if(!o)return;
k.id='neuheit';k.className='kn';k.textContent='Neue Version '+v+' laden';k.style.cssText='background:#2e7d4f!important;color:#fff!important;font-weight:700;flex:none';o.after(k);
const sag=(t,ok)=>{const a=document.createElement('div'),b=document.createElement('div'),p=document.createElement('p'),c=document.createElement('button');
 a.setAttribute('role','alertdialog');a.style.cssText='position:fixed;inset:0;z-index:90;background:#000b;display:grid;place-items:center;padding:16px';b.style.cssText='background:#20242b;color:#eef1f4;border-radius:18px;padding:20px;max-width:420px';p.style.margin='0 0 14px';p.textContent=t;
 c.textContent='OK';c.style.cssText='font:inherit;border:0;border-radius:12px;min-height:44px;width:100%;background:#ff9f2e;color:#14161a;font-weight:700';c.onclick=()=>a.remove();b.append(p,c);a.append(b);document.body.append(a);c.focus()};
k.onclick=async()=>{k.disabled=true;k.textContent='Wird geladen …';const zurueck=t=>{k.disabled=false;k.textContent='Neue Version '+v+' laden';sag(t)};
 try{if(window.OMD_FERTIG&&!await OMD_FERTIG())return zurueck('Es werden noch Sterne gespeichert. Bitte gleich noch einmal versuchen.');
  const a=await(await fetch('/api/aktualisieren',{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify({version:v,weiter:location.pathname})})).json();
  if(a.fehler)return zurueck(a.fehler);
  if(!mac){k.remove();return sag('Version '+v+' ist geladen. Sie gilt, sobald du omdphoto beendest und neu öffnest.')}
  k.textContent='Startet neu …';
  for(let i=0;i<40;i++){await new Promise(f=>setTimeout(f,500));try{const s=await(await fetch('/api/status',{cache:'no-store',headers:{'X-Kamerabilder':'1'}})).json();if(s.version!==jetzt){location.replace(location.pathname==='/kamera'?'/kamera':'/');return}}catch(e){}}
  sag('Die neue Version ist geladen, hat sich aber nicht wieder gemeldet. Bitte das Fenster schließen und omdphoto neu öffnen.')
 }catch(e){zurueck('Das Programm antwortet nicht.')}};
})()</script>"""


def geraetetext(seite):
    i = seite.rindex("</body>")
    seite = seite[:i] + NEUHEIT.replace("__V__", VERSION).replace("__M__", "true" if MAC else "false").replace("__Q__", QUELLE) + seite[i:]
    if MAC:
        for a, b in MAC_TEXTE:
            seite = seite.replace(a, b)
        seite = seite.replace("</head>", "<style>.nurmac{display:block!important}#gfoto{display:none!important}</style></head>", 1)
    return seite


def ziel_kurz():
    heim = os.path.expanduser("~")
    return "~" + ZIEL[len(heim):] if ZIEL.startswith(heim + "/") else ZIEL


def eigene_oeffnen():
    if os.path.isdir(ZIEL):
        ordner_oeffnen(ZIEL)
        sicht["pfad"] = "/ordner"
        lage.update(phase="bereit", text="")
    else:
        lage.update(phase="aus", text="Es sind noch keine Bilder von der Kamera geladen.")


def waehlen(art):
    """Laeuft im Hauptfaden: Dateien-Auswahl von a-Shell zeigen oder zum gemerkten Ordner springen."""
    if art == "eigene":
        return eigene_oeffnen()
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
    endung = pfad.rsplit(".", 1)[-1].lower()
    if endung in RAW_ARTEN and endung not in ("orf", "ori"):   # Aufbau anderer Hersteller: nie veraendern
        raise SterneFehler("RAW ohne Feld für Sterne")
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
                if x and x[0] == p:
                    ordner["liste"][i] = e
                    break
        except SterneFehler as e:
            fehler.append([p, str(e)])
        except OSError as e:
            fehler.append([p, "nicht beschreibbar (%s)" % (e.strerror or e)])
    return {"fertig": fertig, "fehler": fehler}


schreib_sperre = threading.Lock()


def ordner_bild(p):
    """Datei des offenen Verzeichnisses in derselben Form wie ein Kamerabild."""
    echt = ordner["index"].get(p)
    try:
        st = os.stat(echt) if echt else None
    except OSError:
        st = None
    if not st:
        return None
    e = p.rsplit(".", 1)[-1].upper()
    t = time.localtime(st.st_mtime)
    return {"path": p, "name": os.path.basename(echt), "ext": e, "size": st.st_size, "datei": echt, "fotos": False,
            "art": "raw" if e.lower() in RAW_ARTEN else "jpg" if e in ("JPG", "JPEG") else "film",
            "tag": time.strftime("%Y-%m-%d", t), "zeit": time.strftime("%H:%M:%S", t)}


# ---------- Markierungen: "m" = markiert, "l" = zum Loeschen ----------
MARKEN_DATEI = os.path.join(ABLAGE, ".marken.json")
marken_sperre = threading.Lock()


def im_ziel(p):
    return (os.path.realpath(p) + "/").startswith(os.path.realpath(ZIEL) + "/")


def marken_lesen():
    try:
        with open(MARKEN_DATEI, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def marken_schluessel(p):
    """Am Mac der volle Pfad. iOS haengt Laufwerke jedes Mal woanders ein: dort zaehlt der Pfad ab dem gewaehlten Ordner."""
    if MAC:
        return ordner["wurzel"] + p[p.index("/"):]
    return marken_vorn() + p[p.index("/") + 1:]


def marken_vorn():
    """Anfang der Schluessel fuer das gezeigte Verzeichnis; auf iOS samt Weg vom obersten Verzeichnis des Baums."""
    b, w = ordner["basis"], ordner["wurzel"]
    if MAC:
        return w.rstrip("/") + "/"
    return (os.path.basename(b.rstrip("/")) or "Ordner") + "/" + ("" if b == w else os.path.relpath(w, b) + "/")


def marken_zeigen():
    """Markierungen fuer das offene Verzeichnis. Groesse und Zeit gehen mit: Kameras vergeben Namen mehrfach."""
    if not ordner["wurzel"]:
        return {}
    name = os.path.basename(ordner["wurzel"].rstrip("/")) or "Ordner"
    vorn = marken_vorn()
    return {name + "/" + k[len(vorn):]: v for k, v in marken_lesen().items() if k.startswith(vorn)}


def marken_merken(aend):
    with marken_sperre:
        m = marken_lesen()
        for p, art, groesse, ms in aend:
            if p not in ordner["index"]:
                continue
            k = marken_schluessel(p)
            m.pop(k, None)
            if art in ("m", "l"):
                m[k] = [art, int(groesse), int(ms)]
        os.makedirs(ABLAGE, exist_ok=True)
        with open(MARKEN_DATEI + ".neu", "w", encoding="utf-8") as f:
            json.dump(dict(list(m.items())[-50000:]), f, ensure_ascii=False)
        os.replace(MARKEN_DATEI + ".neu", MARKEN_DATEI)


# ---------- Bildbearbeitungsprogramm (nur Mac) ----------
FOTOPROGRAMME = re.compile(r"dxo|photolab|pureraw|lightroom|photoshop|capture one|om workspace|olympus workspace|affinity|pixelmator|"
                           r"photomator|darktable|rawtherapee|luminar|on1|acdsee|exposure|nitro|gimp|topaz", re.I)


def fotoprogramme():
    """Installierte Bildbearbeitungsprogramme, DxO zuerst: Name -> Pfad."""
    funde = []
    for ort in ("/Applications", os.path.expanduser("~/Applications")):
        for d, unter, _ in os.walk(ort):
            funde += [os.path.join(d, u) for u in unter if u.endswith(".app")]
            tief = d[len(ort):].count("/")
            unter[:] = [u for u in unter if not u.endswith(".app") and not u.startswith(".")] if tief < 2 else []
    try:   # DxO auch an ungewoehnlichen Orten
        a = subprocess.run(["mdfind", "kMDItemContentType == 'com.apple.application-bundle' && kMDItemFSName == '*DxO*'c"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8)
        funde += a.stdout.decode("utf-8", "replace").splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    gut = {}
    for f in funde:
        name = os.path.basename(f)[:-4]
        if f.endswith(".app") and FOTOPROGRAMME.search(name) and "uninstall" not in name.lower() and os.path.isdir(f):
            gut.setdefault(name, f)
    return dict(sorted(gut.items(), key=lambda x: ("photolab" not in x[0].lower(), "dxo" not in x[0].lower(), x[0].lower())))


def bearbeiten_wahl():
    """Fragt nach dem Programm und merkt es sich. Leer = abgebrochen."""
    def frage(*zeilen):   # Namen gehen als Angaben mit, nicht als Teil des Skripts
        skript = [x for z in ["on run a", "activate"] + list(zeilen) + ["end run"] for x in ("-e", z)]
        a = subprocess.run(["osascript"] + skript + namen, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return "" if a.returncode else a.stdout.decode("utf-8").rstrip("\n")
    da, anderes = fotoprogramme(), "Anderes Programm …"
    namen = list(da) + [anderes]
    wo = ""
    if da:
        w = frage('set r to choose from list a with title "omdphoto" with prompt "Mit welchem Programm möchtest du Bilder bearbeiten?" default items {item 1 of a} OK button name "Auswählen" cancel button name "Abbrechen"',
                  'if r is false then return ""', 'return item 1 of r')
        if not w:
            return ""
        wo = da.get(w, "")
    if not wo:
        namen = []
        # ohne Einschraenkung auf Programme: beim Nutzer war DxO sonst ausgegraut
        wo = frage('POSIX path of (choose file with prompt "Mit welchem Programm möchtest du Bilder bearbeiten?" default location (path to applications folder))').rstrip("/")
    if not wo.endswith(".app") or not os.path.isdir(wo):
        return ""
    zeile_merken("bearbeiten.txt", wo)
    return wo


def bearbeiten_name():
    wo = zeile_lesen("bearbeiten.txt")
    return os.path.basename(wo)[:-4] if wo and os.path.isdir(wo) else ""


def bearbeiten(pfad):
    echt = ordner["index"].get(pfad)
    if not echt or not os.path.isfile(echt):
        return "Die Datei ist nicht mehr da."
    wo = zeile_lesen("bearbeiten.txt")
    if not wo or not os.path.isdir(wo):
        wo = bearbeiten_wahl()
        if not wo:
            return "Es wurde kein Programm ausgewählt."
    a = subprocess.run(["open", "-a", wo, echt], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    name = os.path.basename(wo)[:-4]
    return "%s hat sich nicht geöffnet." % name if a.returncode else "%s wird mit %s geöffnet." % (os.path.basename(echt), name)


# ---------- Loeschen, nur im geoeffneten Verzeichnis ----------
def papierkorb(pfade):
    """macOS: in den Papierkorb des jeweiligen Laufwerks. Ob es geklappt hat, zeigt sich daran, dass die Datei weg ist."""
    js = ('ObjC.import("Foundation");function run(a){for(const p of a)'
          "$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError($.NSURL.fileURLWithPath(p),$(),$())}")
    try:
        subprocess.run(["osascript", "-l", "JavaScript", "-e", js] + pfade, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass


def loeschen(gruppen, endgueltig):
    """Je Gruppe alle Dateien eines Bildes. Geloescht wird nur, was genau so noch da ist, wie es angezeigt wurde.
    "ohne" = liess sich nicht in den Papierkorb legen und ist noch da."""
    weg, fehler, ohne, inhalt, dran = [], [], [], {}, []
    if job["laeuft"]:
        return {"weg": [], "ohne": [], "fehler": [["", "Es wird gerade geladen. Bitte danach löschen."]]}
    if not endgueltig and not MAC:
        return {"weg": [], "ohne": [e[0] for g in gruppen for e in g], "fehler": []}
    with schreib_sperre:
        for g in gruppen:
            echt = [(p, ordner["index"].get(p), groesse, ms) for p, groesse, ms in g]
            try:
                if not echt or any(not e for _, e, _, _ in echt):
                    raise ValueError("nicht im geöffneten Verzeichnis")
                for _, e, groesse, ms in echt:
                    st = os.stat(e)
                    if (st.st_size, int(st.st_mtime * 1000)) != (groesse, ms):
                        raise ValueError("hat sich inzwischen geändert")
                d = os.path.dirname(echt[0][1])
                if d not in inhalt:
                    inhalt[d] = os.listdir(d)
                stamm = os.path.splitext(os.path.basename(echt[0][1]))[0]
                alle = {n for n in inhalt[d] if os.path.splitext(n)[0] == stamm and n.rsplit(".", 1)[-1].lower() in MEDIEN}
                if {os.path.join(d, n) for n in alle} != {e for _, e, _, _ in echt}:
                    raise ValueError("RAW und JPEG passen nicht mehr zusammen, bitte das Verzeichnis neu öffnen")
                dran += [(p, e) for p, e, _, _ in echt]
            except FileNotFoundError:
                fehler.append([g[0][0], "ist nicht mehr da"])
            except (OSError, ValueError) as e:
                fehler.append([g[0][0] if g else "", str(getattr(e, "strerror", None) or e)])
        if not endgueltig and dran:
            papierkorb([e for _, e in dran])
        for p, e in dran:
            if endgueltig:
                try:
                    os.remove(e)
                except OSError as x:
                    fehler.append([p, "lässt sich nicht löschen (%s)" % (x.strerror or x)])
                    continue
            elif os.path.lexists(e):
                ohne.append(p)
                continue
            weg.append(p)
    if weg:
        try:
            marken_merken([[p, None, 0, 0] for p in weg])
        except OSError:
            pass
        fort = set(weg)
        for p in weg:
            ordner["index"].pop(p, None)
        for i, x in enumerate(ordner["liste"]):   # Plaetze behalten: die Oberflaeche zaehlt mit
            if x and x[0] in fort:
                ordner["liste"][i] = None
    return {"weg": weg, "ohne": ohne, "fehler": fehler}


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
#ende{min-height:44px;padding:0 14px;border-radius:10px;background:var(--fl)}html.nur,html.nur body{background:transparent}html.nur main{display:none}
section{background:var(--fl);border-radius:18px;padding:18px;margin:16px 0}h2{font-size:20px;margin:0 0 4px}p{margin:0;color:var(--ls)}
.g,.k{display:block;width:100%;border-radius:14px;font-weight:700;margin-top:12px}.g{min-height:62px;font-size:19px;background:var(--ak);color:#14161a}.k{min-height:50px;background:var(--li)}
#meld{margin:16px 0 0;padding:14px;border-radius:12px;background:var(--fl);border-left:4px solid var(--rt);color:var(--tx)}#meld:empty,#lauf:empty{display:none}#lauf{margin-top:14px}
#warte{position:fixed;inset:0;background:var(--bg);display:grid;place-items:center;padding:24px}#warte>div{width:100%;max-width:420px}#warte i{display:block;height:6px;border-radius:3px;background:var(--li);margin:10px 0 14px;overflow:hidden}
#warte b{display:block;height:100%;width:30%;background:var(--ak);border-radius:3px;animation:l 1.5s linear infinite}@keyframes l{from{transform:translateX(-100%)}to{transform:translateX(330%)}}
dialog{border:0;border-radius:18px;background:var(--fl);color:var(--tx);padding:20px;width:min(440px,calc(100vw - 32px));max-height:calc(100dvh - 32px);overflow:auto}dialog::backdrop{background:#000a}
dialog label{display:flex;align-items:center;gap:12px;min-height:46px;padding:4px 12px;border-radius:10px}dialog label:has(:checked){background:var(--li)}dialog input{width:20px;height:20px;accent-color:var(--ak);flex:none}dialog p{margin:6px 0 12px;font-size:15px}
.nurmac{display:none}[hidden]{display:none!important}@media (hover:hover) and (pointer:fine){main,dialog,#warte>div{zoom:.84}}</style></head><body><main>
<header><h1>omdphoto</h1><button id="ende">✕ Schließen</button></header><div id="meld" role="alert"></div><p id="lauf" role="status"></p>
<section><h2>Bilder von der Kamera laden</h2><p>An der Kamera das WLAN starten und dieses Gerät in den Einstellungen damit verbinden.</p><button class="g" id="kamera">Kamera öffnen</button></section>
<section><h2>Bilder in einem Verzeichnis ansehen</h2><p>Ordner der Dateien-App und Netzlaufwerke.</p><button class="g" id="neu">Verzeichnis öffnen</button><button class="k" id="letzter">Zuletzt geöffnetes Verzeichnis</button><button class="k" id="eigene">Von der Kamera geladene Bilder</button></section>
<button class="k" id="einst" style="background:var(--fl)">Einstellungen</button><p style="text-align:center;margin-top:14px;font-size:14px">Version __VERSION__</p></main>
<div id="warte" role="status" hidden><div><h2 id="wt"></h2><i><b></b></i><p id="wp"></p><button class="k" id="wzu" hidden>Zurück zur Übersicht</button></div></div>
<dialog id="dlg"><h2>Einstellungen</h2><div class="nurmac" style="margin:8px 0 16px"><p style="margin:0;overflow-wrap:anywhere">Geladene Bilder kommen nach: <span id="zo" style="color:var(--tx)"></span></p><button class="k" id="ziel" style="margin-top:8px">Zielordner ändern …</button><p style="margin:14px 0 0">Bearbeitungsprogramm: <span id="bn" style="color:var(--tx)"></span></p><button class="k" id="bw" style="margin-top:8px">Programm auswählen …</button></div><label><input type="checkbox" id="es"><span>Sterne im Verzeichnis anzeigen und vergeben</span></label><label><input type="checkbox" id="eo"><span>Sterne in die Originaldateien schreiben</span></label><p>Auch auf Netzlaufwerken. Andere Programme sehen die Sterne dann auch. Bitte vorher ein Backup haben.</p><p>Was soll der Knopf „EXIF“ beim Ansehen zeigen?</p><div id="ef"></div><button class="g" id="ez">Fertig</button></dialog>
<script>
'use strict';
const E=__EINST__,$=i=>document.getElementById(i),ruf=(p,d)=>fetch(p,d?{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify(d)}:{cache:'no-store'}).then(r=>r.json());
let aus=false,wartet=0;
const NAMEN={brennweite:'Brennweite',belichtung:'Belichtungszeit',blende:'Blende',iso:'ISO',kamera:'Kameramodell',objektiv:'Objektivmodell',datum:'Aufnahmedatum',uhrzeit:'Uhrzeit der Aufnahme',format:'Dateiformat (JPEG oder JPEG + RAW)'};
for(const f in NAMEN){const l=document.createElement('label'),c=document.createElement('input'),s=document.createElement('span');c.type='checkbox';c.value=f;c.checked=E.felder.split(',').includes(f);s.textContent=NAMEN[f];l.append(c,s);$('ef').append(l)}
$('es').checked=E.sterne;$('eo').checked=E.schreiben;$('eo').disabled=!E.sterne;
$('dlg').onchange=()=>{$('eo').disabled=!$('es').checked;ruf('/api/einstellungen',{felder:[...$('ef').querySelectorAll(':checked')].map(c=>c.value).join(','),sterne:$('es').checked,schreiben:$('es').checked&&$('eo').checked}).catch(()=>weg())};
$('einst').onclick=()=>$('dlg').showModal();$('ez').onclick=()=>{$('dlg').close();if(NUR)parent.postMessage(neu?'neu':'zu',location.origin)};
// Als Fenster ueber Kamera oder Verzeichnis (omdEinst): nur die Einstellungen
const NUR=location.search==='?einst'&&self!==top;let neu=false;if(NUR){document.documentElement.classList.add('nur');$('dlg').addEventListener('change',()=>{neu=true});$('dlg').addEventListener('cancel',e=>{e.preventDefault();$('ez').click()});$('dlg').showModal()}
const weg=()=>{$('meld').textContent='Das Programm antwortet nicht. Bitte über das omdphoto-Symbol neu starten.';$('warte').hidden=true;wartet=0};
$('kamera').onclick=()=>{location.replace('/kamera')};
const T={neu:['Verzeichnis auswählen','Es öffnet sich die Dateien-Auswahl. Zum Ordner gehen und „Öffnen“ antippen.'],letzter:['Verzeichnis wird geöffnet …','Bei Netzlaufwerken kann das einen Moment dauern.'],eigene:['Verzeichnis wird geöffnet …',''],ziel:['Zielordner auswählen','Es öffnet sich ein Auswahlfenster. Es kann hinter dem Browser liegen.']};
$('zo').textContent=E.ziel;const bn=t=>{$('bn').textContent=t||'noch keines ausgewählt'};bn(E.bearbeiten);
$('bw').onclick=async()=>{$('bw').disabled=true;try{bn((await ruf('/api/bearbeiten',{waehlen:true})).name)}catch(e){weg()}$('bw').disabled=false};
for(const [i,t] of Object.entries({kamera:'Bilder auf der Kamera über WLAN ansehen und laden',neu:'Ein Verzeichnis auswählen und ansehen',letzter:'Das zuletzt gezeigte Verzeichnis wieder öffnen',eigene:'Die von der Kamera geladenen Bilder ansehen',ende:'Fenster schließen, zurück zur omdphoto-Startseite',einst:'Zielordner, Bearbeitungsprogramm, Sterne und Aufnahmedaten einstellen'}))if($(i))$(i).title=t;
for(const a in T)$(a).onclick=async()=>{$('dlg').close();$('meld').textContent='';[$('wt').textContent,$('wp').textContent]=T[a];$('wzu').hidden=true;$('warte').hidden=false;wartet=Date.now();try{await ruf('/api/waehlen',{art:a})}catch(e){weg();return}schau(a)};
if(E.gleich){[$('wt').textContent,$('wp').textContent]=T[E.gleich];$('warte').hidden=false;wartet=Date.now();setTimeout(()=>schau(E.gleich))}
async function schau(a){
 while(wartet&&!aus){let l;try{l=await ruf('/api/lage')}catch(e){weg();return}
  if(l.phase==='bereit'){$('wt').textContent='Verzeichnis wird geöffnet …';$('wp').textContent='';location.replace('/ordner');return}
  if(l.phase==='neu'){if(NUR){neu=true;$('zo').textContent=l.ziel;$('warte').hidden=true;wartet=0;$('dlg').showModal();return}location.reload();return}
  if(l.phase==='aus'&&E.gleich===a&&!l.text){aus=true;omdZu();return}   // Auswahl abgebrochen: zurueck zur Startseite
  if(l.phase==='aus'&&NUR)$('dlg').showModal();
  if(l.phase==='aus'){$('warte').hidden=true;wartet=0;$('meld').textContent=l.text;return}
  if(Date.now()-wartet>15000){$('wzu').hidden=false;$('wp').textContent=a!=='letzter'?'Keine Auswahl zu sehen? Dann omdphoto beenden und auf der Startseite unter „Hilfe“ den Ersatzweg nehmen.':'Das Laufwerk antwortet nicht. Ist das Gerät im richtigen WLAN?'}
  await new Promise(f=>setTimeout(f,300))}}
$('wzu').onclick=()=>{$('warte').hidden=true;wartet=0};
$('ende').onclick=()=>{aus=true;omdZu()};
(async()=>{while(!aus){try{const j=await ruf('/api/status');if(aus)break;$('lauf').textContent=j.laeuft?'Es wird noch geladen: '+j.nr+' von '+j.anzahl+'. Die Anzeige findest du unter „Kamera öffnen“.':''}catch(e){if(!aus)weg()}await new Promise(f=>setTimeout(f,1500))}})();
addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
</script></body></html>"""


def kamera_seite():
    wo = "im Ordner „%s“" % ziel_kurz() if MAC else "Ordner „Kamerabilder“ in der Dateien-App"
    return geraetetext(SEITE.replace("__EXIF__", EXIF)).replace("__ZIEL__", json.dumps(wo).replace("<", "\\u003c"), 1).replace(
        "__NAMEN__", json.dumps(dict(namen_lesen(), ziel=ziel_kurz(), mac=MAC)).replace("<", "\\u003c"), 1)


def uebersicht_seite():
    e = json.dumps({"felder": EXIF, "sterne": STERNE_AN, "schreiben": SCHREIBEN,
                    "gleich": gleich[0], "ziel": ziel_kurz(), "bearbeiten": bearbeiten_name() if MAC else ""}).replace("<", "\\u003c")
    return geraetetext(UEBERSICHT.replace("__EINST__", e, 1).replace("__VERSION__", VERSION, 1))


def galerie_seite():
    try:
        with open(STERNE_DATEI, encoding="utf-8") as f:
            gemerkt = json.load(f)
    except (OSError, ValueError):
        gemerkt = {}
    daten = json.dumps({"OMD_BAUM": baum_stand(), "OMD_ORDNER": os.path.basename(ordner["wurzel"].rstrip("/")) or "Bilder", "OMD_FELDER": EXIF,
                        "OMD_STERNE_AN": STERNE_AN, "OMD_SCHREIBEN": SCHREIBEN, "OMD_STERNE": gemerkt, "OMD_MARKEN": marken_zeigen(), "OMD_ZIEL": ziel_kurz() if MAC else "Kamerabilder", "OMD_MAC": MAC,
                        "OMD_EIGEN": im_ziel(ordner["wurzel"]), "OMD_NAMEN": original_namen() if im_ziel(ordner["wurzel"]) else {}}).replace("<", "\\u003c")
    exif = SEITE[SEITE.index("/*EXIF-" + "ANFANG*/"):SEITE.index("/*EXIF-" + "ENDE*/")]
    # Fenster "Ordner und Dateinamen" ist dasselbe wie bei der Kamera
    def teil(a, z):
        i = SEITE.index(a)
        return SEITE[i:SEITE.index(z, i) + len(z)]
    seite = geraetetext(GALERIE.replace("__EXIFJS__", exif, 1).replace("__NDCSS__", teil("/*NDCSS-" + "ANFANG*/", "/*NDCSS-" + "ENDE*/"), 1)
                        .replace("__NDHTML__", teil("<!--ND-" + "ANFANG-->", "<!--ND-" + "ENDE-->"), 1)
                        .replace("__NDJS__", teil("/*NAMEN-" + "ANFANG*/", "/*NAMEN-" + "ENDE*/") + "\n" + teil("/*NDJS-" + "ANFANG*/", "/*NDJS-" + "ENDE*/"), 1))
    return seite.replace("__NAMEN__", json.dumps(dict(namen_lesen(), ziel=ziel_kurz(), mac=MAC)).replace("<", "\\u003c"), 1).replace("__DATEN__", daten, 1)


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
        if u.path in ("/", "/kamera", "/ordner") and not u.query:
            sicht.update(pfad=u.path, geholt=time.time())
        elif u.path in ("/api/status", "/api/lage", "/api/dateien", "/api/baum") and self.headers.get("X-Kamerabilder") != "1":
            sicht["lebt"] = time.time()
        if u.path in ("/ordner", "/api/dateien", "/datei"):
            return self.ordner_get(u)
        if u.path == "/":
            return self.senden(uebersicht_seite().encode(), "text/html; charset=utf-8")
        if u.path == "/api/baum":
            return self.senden(baum_kinder(parse_qs(u.query).get("p", [""])[0]))
        if u.path == "/api/lage":
            kontakt[0] = time.time()
            return self.senden(dict(lage, ziel=ziel_kurz() if MAC else "Kamerabilder", eigen=bool(ordner["wurzel"]) and im_ziel(ordner["wurzel"])))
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
            p = parse_qs(u.query).get("p", [""])[0]
            b = bilder.get(p) if p.startswith("/") else ordner_bild(p)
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
                    n = parse_qs(u.query).get("n", ["262144"])[0]   # fuer die Serienerkennung reicht weniger
                    return self.senden(hol_kopf(b, min(262144, int(n)) if n.isdigit() else 262144), "application/octet-stream")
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
                eigene_oeffnen()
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
            return self.senden({"ok": starte([bilder[p] for p in daten.get("pfade", []) if p in bilder], "fotos" if daten.get("ziel") == "fotos" else "ordner",
                                              daten.get("ersetzen") is True, daten.get("einheiten") or [], behalten=daten.get("behalten") is not False)})
        if self.path == "/api/ordner-laden":
            quelle = {}
            original = original_namen()
            for p in daten.get("pfade", []):
                b = ordner_bild(p)
                if b:
                    n = (daten.get("sterne") or {}).get(p)
                    if n in (0, 1, 2, 3, 4, 5):
                        b["sterne"] = n
                    if daten.get("um") is True:
                        if not im_ziel(b["datei"]):
                            continue
                        b["um"], b["name"] = True, original.get(p, b["name"])
                    quelle[p] = b
            return self.senden({"ok": starte(list(quelle.values()), "ordner", False, daten.get("einheiten") or [], quelle)})
        if self.path == "/api/bearbeiten" and MAC:
            if daten.get("waehlen"):
                bearbeiten_wahl()
                return self.senden({"name": bearbeiten_name()})
            return self.senden({"text": bearbeiten(daten.get("pfad"))})
        if self.path == "/api/ordner-wechseln":
            return self.senden({"fehler": ordner_wechseln(daten.get("p", ""))})
        if self.path == "/api/baum-hoch" and MAC and ordner["basis"]:
            ordner["basis"] = os.path.dirname(ordner["basis"].rstrip("/")) or "/"
            if zeile_lesen("letzter.txt") == ordner["wurzel"]:
                zeile_merken("letzter_basis.txt", ordner["basis"])
            return self.senden(baum_stand())
        if self.path == "/api/marken":
            marken_merken(daten.get("aend") or [])
            return self.senden({"ok": True})
        if self.path == "/api/loeschen":
            return self.senden(loeschen(daten.get("gruppen") or [], daten.get("endgueltig") is True))
        if self.path == "/api/namen":
            namen_merken(daten)
            return self.senden({"ok": True})
        if self.path == "/api/sterne":
            sterne_start()
            return self.senden({"ok": True})
        if self.path == "/api/weg":   # Seite verlassen; kommt nichts nach, wurde das Fenster geschlossen
            weg[0] = time.time()
            return self.senden({})
        if self.path == "/api/ende":
            job["abbruch"] = True
            heimweg[0] = daten.get("heim") is True   # nur beim Knopf "Beenden", nicht wenn ein neues Fenster uebernimmt
            self.senden({"ok": True})
            ende.set()
            if lage["phase"] == "waehlt":   # Hauptfaden wartet auf a-Shell: Anschluss hier freigeben
                threading.Thread(target=zumachen, args=(aktuell[0],), daemon=True).start()
            return
        if self.path == "/api/aktualisieren":
            fehler = aktualisieren(daten.get("version"), daten.get("weiter"))
            self.senden({"fehler": fehler})
            if neustart[0]:
                ende.set()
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
weg = [0]   # Mac: seit wann ist das Fenster weg?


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


def mac_fenster(adresse):
    """Eigenes Fenster ohne Adresszeile. Das koennen nur Browser auf Chromium-Basis; Safari kennt keinen solchen Aufruf."""
    for name in ("Brave Browser", "Google Chrome", "Microsoft Edge"):
        for ort in ("/Applications", os.path.expanduser("~/Applications")):
            app = os.path.join(ort, name + ".app")
            if os.path.isdir(app) and subprocess.run(["open", "-na", app, "--args", "--app=" + adresse]).returncode == 0:
                return
    subprocess.run(["open", adresse])


def anzeigen():
    sicht["gezeigt"] = time.time()
    if "innen" in sys.argv[1:]:
        os.system("internalbrowser " + ADRESSE + sicht["pfad"])
    elif MAC:
        mac_fenster(ADRESSE + sicht["pfad"])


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


def webapp_nach_vorn():
    """Mac: die installierte Web-App (Startseite) nach vorn holen. Ohne sie bleibt einfach der Browser vorn."""
    time.sleep(0.5)
    for browser in ("Brave Browser", "Chrome", "Edge"):
        app = os.path.expanduser("~/Applications/%s Apps.localized/omdphoto.app" % browser)
        if os.path.isdir(app):
            subprocess.run(["open", app])
            return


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
    gleich[0] = next((a for a in ("neu", "letzter", "eigene") if "seite=" + a in args), None)
    beobachten()
    if "still" in args:   # nach dem Aktualisieren: das Fenster ist noch offen und laedt sich neu
        sicht["gezeigt"] = time.time()
    else:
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
            if MAC and weg[0]:
                if kontakt[0] > weg[0] + 0.3:
                    weg[0] = 0
                elif time.time() - weg[0] > 5 and not job["laeuft"] and lage["phase"] != "waehlt":
                    print("Fenster geschlossen.")
                    heimweg[0] = True
                    break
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
    if neustart[0]:
        rest = [a for a in args if a != "still" and not a.startswith("seite=")]
        sys.stdout.flush()
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)] + rest + ["still", "seite=" + neustart[0]])
    if heimweg[0] and "innen" in args:
        zur_startseite()
    if heimweg[0] and MAC:
        webapp_nach_vorn()
    print("Beendet.")


if __name__ == "__main__":
    main()
