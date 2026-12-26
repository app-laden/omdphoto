# omdphoto - Bilder von OM-System-/Olympus-Kameras per WLAN ansehen und laden.
# Wird normalerweise ueber die Startseite https://app-laden.github.io/omdphoto/ gestartet.
# Von Hand:  python3 omdphoto.py          (Adresse selbst im Browser oeffnen)
#            python3 omdphoto.py innen    (oeffnet den eingebauten Browser von a-Shell)
# Auf der Kamera wird nichts geloescht oder veraendert (nur Wiedergabemodus).
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

VERSION = "0.2.0"
PORT = 8091
HOST = os.environ.get("KAMERA", "192.168.0.10")
BASE = "http://" + HOST
ZIEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Kamerabilder")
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


def vorhanden(b):
    """Schon geladen? Beruecksichtigt auch _2, _3 ... bei gleichem Namen."""
    stamm, endung = os.path.splitext(b["name"])
    n = 1
    while True:
        p = os.path.join(zielordner(b), stamm + ("_%d" % n if n > 1 else "") + endung)
        if not os.path.exists(p):
            return False, p
        if os.path.getsize(p) == b["size"]:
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
            neu[pfad] = b
    bilder.clear()
    bilder.update(neu)
    return {"modell": modell, "bilder": list(neu.values())}


# ---------- Vorschauen ----------
puffer = OrderedDict()
puffer_sperre = threading.Lock()


def vorschau(art, pfad):
    schluessel = (art, pfad, bilder.get(pfad, {}).get("size"))
    with puffer_sperre:
        if schluessel in puffer:
            puffer.move_to_end(schluessel)
            return puffer[schluessel]
    if art == "klein":
        wege = ["/get_thumbnail.cgi?DIR=" + pfad]
    else:
        wege = ["/get_screennail.cgi?DIR=" + pfad, "/get_resizeimg.cgi?DIR=" + pfad + "&size=1024",
                "/get_thumbnail.cgi?DIR=" + pfad]
    for i, weg in enumerate(wege):
        try:
            daten = holen(weg, 20)
            if daten[:2] == b"\xff\xd8":
                break
        except KameraFehler:
            pass
    else:
        raise KameraFehler("keine Vorschau")
    with puffer_sperre:
        puffer[schluessel] = daten
        while sum(map(len, puffer.values())) > 60_000_000:
            puffer.popitem(last=False)
    return daten


# ---------- Herunterladen ----------
job = {"laeuft": False, "warten": False, "gesamt": 0, "bytes": 0, "nr": 0, "anzahl": 0, "name": "",
       "fertig": [], "fehler": [], "abbruch": False, "sekunden": 0, "version": VERSION}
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


def lade_datei(b, vorher):
    schon, ziel = vorhanden(b)
    if schon:
        job["bytes"] = vorher + b["size"]
        return
    teil = ziel + ".teil"
    try:
        os.makedirs(zielordner(b), exist_ok=True)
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
        except OSError as e:
            raise PlatteFehler(str(e))
    except BaseException:
        try:
            os.remove(teil)
        except OSError:
            pass
        raise


def arbeiter(auswahl):
    vorher = 0
    start = time.time()
    try:
        for i, b in enumerate(auswahl):
            job.update(nr=i + 1, name=b["name"], warten=False)
            try:
                lade_datei(b, vorher)
                b["da"] = True
                job["fertig"].append(b["path"])
            except KameraFehler as e:
                job["fehler"].append("%s: %s" % (b["name"], e))
            vorher += b["size"]
            job["bytes"] = vorher
    except Abbruch:
        pass
    except PlatteFehler as e:
        job["fehler"].append("Speichern nicht moeglich (Speicher voll?): %s" % e)
    except Exception as e:
        job["fehler"].append("Unerwarteter Fehler: %r" % e)
    finally:
        job["sekunden"] = round(time.time() - start, 1)
        job.update(laeuft=False, warten=False)


def starte(pfade):
    auswahl = [bilder[p] for p in pfade if p in bilder]
    with job_sperre:
        if job["laeuft"] or not auswahl:
            return False
        job.update(laeuft=True, warten=False, abbruch=False, gesamt=sum(b["size"] for b in auswahl), bytes=0,
                   nr=0, anzahl=len(auswahl), name="", fertig=[], fehler=[], sekunden=0)
    threading.Thread(target=arbeiter, args=(auswahl,), daemon=True).start()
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
.k>.b{display:block;width:100%;aspect-ratio:4/3}.k img{width:100%;height:100%;object-fit:contain;display:block}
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
#gross{position:fixed;inset:0;z-index:10;background:#000;display:flex;flex-direction:column}
[hidden]{display:none!important}
#gross .o,#gross .n{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 14px}
#gross .o{padding-top:calc(10px + env(safe-area-inset-top))}#gross .n{padding-bottom:calc(10px + env(safe-area-inset-bottom))}
#gbild{flex:1;min-height:0;display:grid;place-items:center;touch-action:pan-y pinch-zoom}
#gbild img{max-width:100%;max-height:100%;object-fit:contain;min-height:0}
#gname{font-size:14px;color:var(--ls);text-align:center}
#gw.an{background:var(--ak);color:#14161a;font-weight:700}
@media(max-width:480px){h1{font-size:16px}header{gap:8px 6px}header .kn{padding:0 9px;font-size:15px}.seg button{padding:0 9px;font-size:15px}.tag h2{font-size:15px}}
</style></head><body>
<header><h1 id="titel">omdphoto</h1><button class="kn" id="neu">Neu einlesen</button><button class="kn" id="ende">Beenden</button>
<div class="seg" id="fsicht"><button data-v="alle">Alle</button><button data-v="markiert">Markiert</button></div>
<div class="seg" id="fart"><button data-v="jpg">JPEG</button><button data-v="raw">RAW</button><button data-v="alles">Alles</button></div></header>
<div id="meld" role="status"></div><main id="raster"></main>
<footer><div id="info"></div><button id="los" disabled>Laden</button></footer>
<div id="gross" hidden><div class="o"><button class="kn" id="gzu">Schließen</button><div id="gname"></div><button class="kn" id="gw">Auswählen</button></div>
<div id="gbild"><img id="gimg" alt=""></div>
<div class="n"><button class="kn" id="gv">‹ Zurück</button><button class="kn" id="gn">Weiter ›</button></div></div>
<script>
'use strict';
const $=i=>document.getElementById(i);
let beendet=false,gruppen=[],sicht='alle',art='jpg',wahl=new Set(),offen=-1,job=null,verbunden=false,liest=false,lief=false,schluss='';
try{sicht=localStorage.getItem('kb-sicht')||sicht;art=localStorage.getItem('kb-art')||art}catch(e){}
const mb=b=>(b/1e6).toLocaleString('de-DE',{maximumFractionDigits:b<1e7?1:0})+' MB';
const api=(p,d)=>fetch(p,d?{method:'POST',headers:{'X-Kamerabilder':'1'},body:JSON.stringify(d)}:{cache:'no-store'}).then(r=>r.json());
const dateien=g=>g.d.filter(b=>art==='alles'||b.art===art);
const sichtbar=()=>gruppen.filter(g=>dateien(g).length&&(sicht==='alle'||g.markiert));
const bildvon=g=>(g.d.find(b=>b.art==='jpg')||g.d[0]);
const url=(a,g)=>{const b=bildvon(g);return '/'+a+'?p='+encodeURIComponent(b.path)+'&v='+b.size};
function datum(t){const[j,m,d]=t.split('-');const x=new Date(j,m-1,d);return x.toLocaleDateString('de-DE',{weekday:'long',day:'numeric',month:'long',year:'numeric'})}
async function einlesen(){
 if(liest||beendet)return;liest=true;$('neu').disabled=true;if(!gruppen.length)$('info').textContent='Kamera wird gelesen …';
 try{const a=await api('/api/liste');
  if(a.fehler){verbunden=false;$('meld').textContent='Keine Verbindung zur Kamera. WLAN an der Kamera starten und das Gerät in den Einstellungen damit verbinden. Es geht dann von selbst weiter.'}
  else{verbunden=true;$('meld').textContent='';$('titel').textContent='omdphoto · '+a.modell;
   const m=new Map();for(const b of a.bilder){const s=b.path.replace(/\.[^.]+$/,'');if(!m.has(s))m.set(s,{s,d:[],markiert:false,tag:b.tag,zeit:b.zeit});const g=m.get(s);g.d.push(b);g.markiert=g.markiert||b.markiert}
   gruppen=[...m.values()].sort((x,y)=>(y.tag+y.zeit+y.s).localeCompare(x.tag+x.zeit+x.s));
   for(const s of wahl)if(!m.has(s))wahl.delete(s);malen()}
 }catch(e){verbunden=false;$('meld').textContent='Das Programm antwortet nicht. Bitte über das omdphoto-Symbol auf dem Home-Bildschirm neu starten.'}
 liest=false;$('neu').disabled=false;leiste()}
function malen(){
 for(const[i,w]of[['fsicht',sicht],['fart',art]])for(const b of $(i).children)b.setAttribute('aria-pressed',b.dataset.v===w);
 $('fsicht').children[1].textContent='Markiert ('+gruppen.filter(g=>g.markiert&&dateien(g).length).length+')';
 const r=$('raster');r.textContent='';let tag='',gr;const v=sichtbar();
 if(!v.length&&verbunden){const p=document.createElement('p');p.textContent=sicht==='markiert'?'In der Kamera sind keine passenden Bilder markiert.':'Keine passenden Bilder auf der Karte.';r.append(p)}
 v.forEach((g,i)=>{
  if(g.tag!==tag){tag=g.tag;const t=tag,k=document.createElement('div');k.className='tag';const h=document.createElement('h2');h.textContent=datum(t);
   const b=document.createElement('button');b.textContent='Tag auswählen';b.onclick=()=>{const x=sichtbar().filter(q=>q.tag===t),an=x.every(q=>wahl.has(q.s));x.forEach(q=>an?wahl.delete(q.s):wahl.add(q.s));zeigen()};
   k.append(h,b);gr=document.createElement('div');gr.className='gr';r.append(k,gr)}
  const e=document.createElement('div');e.className='k';e.dataset.s=g.s;
  const b=document.createElement('button');b.className='b';b.setAttribute('aria-label',bildvon(g).name+' groß ansehen');b.onclick=()=>auf(i);
  const im=document.createElement('img');im.loading='lazy';im.alt='';im.src=url('klein',g);b.append(im);e.append(b);
  if(g.markiert){const m=document.createElement('span');m.className='m';m.textContent='Markiert';e.append(m)}
  const w=document.createElement('button');w.className='w';w.setAttribute('aria-label',bildvon(g).name+' auswählen');w.innerHTML='<i>✓</i>';w.onclick=()=>um(g);e.append(w);
  const u=document.createElement('div');u.className='u';const n=document.createElement('span');n.textContent=g.s.split('/').pop();
  const x=document.createElement('span');for(const d of g.d){const y=document.createElement('b');y.dataset.p=d.path;y.textContent=' '+d.ext;x.append(y)}
  u.append(n,x);e.append(u);gr.append(e)});
 zeigen()}
function um(g){wahl.has(g.s)?wahl.delete(g.s):wahl.add(g.s);zeigen()}
function zeigen(){
 const da=new Map(gruppen.flatMap(g=>g.d.map(b=>[b.path,b.da])));
 for(const e of document.querySelectorAll('.k')){const an=wahl.has(e.dataset.s);e.classList.toggle('an',an);e.querySelector('.w').setAttribute('aria-pressed',an);
  for(const y of e.querySelectorAll('[data-p]')){y.className=da.get(y.dataset.p)?'da':'';y.title=y.className?'schon geladen':''}}
 const g=sichtbar()[offen];if(g){$('gw').classList.toggle('an',wahl.has(g.s));$('gw').textContent=wahl.has(g.s)?'✓ Ausgewählt':'Auswählen'}
 leiste()}
function menge(){const v=sichtbar(),w=v.filter(g=>wahl.has(g.s));const q=w.length?w:sicht==='markiert'?v:[];const d=q.flatMap(dateien);return{q,alle:!w.length,neu:d.filter(b=>!b.da),d}}
function leiste(){
 const l=$('los'),i=$('info');
 if(job&&job.laeuft){l.disabled=false;l.className='stop';l.textContent='Abbrechen';
  i.textContent=(job.warten?'Verbindung weg – warte auf die Kamera … ':job.name+' ')+'('+job.nr+' von '+job.anzahl+', '+mb(job.bytes)+' von '+mb(job.gesamt)+')';
  const b=document.createElement('div');b.id='bal';b.innerHTML='<i></i>';b.firstChild.style.width=(job.gesamt?100*job.bytes/job.gesamt:0)+'%';i.append(b);return}
 l.className='';const m=menge(),s=m.neu.reduce((a,b)=>a+b.size,0);l.disabled=!m.neu.length||!verbunden;
 l.textContent=m.alle&&m.q.length?'Alle markierten laden':'Laden';
 if(liest&&!gruppen.length)return;
 i.textContent=!m.q.length?(schluss||'Bilder über den Kreis auswählen, zum Ansehen antippen.'):!m.neu.length?(schluss||'Alles davon ist schon geladen.'):m.neu.length+(m.neu.length===1?' Datei, ':' Dateien, ')+mb(s)+', etwa '+Math.max(1,Math.round(s/5e6))+' s'}
async function status(){
 if(beendet)return;
 try{job=await api('/api/status');
  if(job.laeuft)lief=true;
  else if(lief){lief=false;const f=new Set(job.fertig);for(const g of gruppen){for(const b of g.d)if(f.has(b.path))b.da=true;if(dateien(g).every(b=>b.da))wahl.delete(g.s)}
   schluss=(job.abbruch?'Abgebrochen. ':'')+job.fertig.length+' geladen in '+Math.round(job.sekunden)+' s'+(job.fehler.length?', '+job.fehler.length+' Fehler':'')+'. Ordner „Kamerabilder“ in der Dateien-App.';
   $('meld').textContent=job.fehler.join(' · ');zeigen()}
  leiste()}catch(e){}
 setTimeout(status,job&&job.laeuft?400:2500)}
$('los').onclick=async()=>{if(job&&job.laeuft){await api('/api/abbruch',{});return}
 schluss='';const p=menge().neu.map(b=>b.path);if(!p.length)return;$('los').disabled=true;
 try{if(navigator.wakeLock)navigator.wakeLock.request('screen').catch(()=>{})}catch(e){}
 try{await api('/api/laden',{pfade:p});lief=true;job=await api('/api/status')}catch(e){$('meld').textContent='Das Programm antwortet nicht.'}leiste()};
for(const i of['fsicht','fart'])$(i).onclick=e=>{const v=e.target.dataset.v;if(!v)return;if(i==='fsicht')sicht=v;else art=v;schluss='';
 try{localStorage.setItem('kb-sicht',sicht);localStorage.setItem('kb-art',art)}catch(x){}malen()};
$('neu').onclick=()=>{schluss='';einlesen()};
$('ende').onclick=async()=>{if(job&&job.laeuft&&!confirm('Es wird noch geladen. Trotzdem beenden?'))return;
 beendet=true;try{await api('/api/ende',{})}catch(e){}document.body.innerHTML='<p style="padding:40px 24px">omdphoto ist beendet. Dieses Fenster kann geschlossen werden.</p>'};
function auf(i){const v=sichtbar();if(i<0||i>=v.length)return;offen=i;const g=v[i];$('gross').hidden=false;document.body.style.overflow='hidden';
 $('gimg').src=url('gross',g);$('gname').textContent=bildvon(g).name.replace(/\.[^.]+$/,'')+' · '+g.zeit.slice(0,5)+' · '+(i+1)+' von '+v.length;
 $('gv').disabled=i===0;$('gn').disabled=i===v.length-1;zeigen();if(v[i+1])new Image().src=url('gross',v[i+1])}
function zu(){$('gross').hidden=true;$('gimg').removeAttribute('src');document.body.style.overflow='';offen=-1}
$('gzu').onclick=zu;$('gv').onclick=()=>auf(offen-1);$('gn').onclick=()=>auf(offen+1);$('gw').onclick=()=>um(sichtbar()[offen]);
let x0=null;$('gbild').ontouchstart=e=>{x0=e.touches.length===1?e.touches[0].clientX:null};
$('gbild').ontouchend=e=>{if(x0===null||(window.visualViewport&&visualViewport.scale>1.05))return;const d=e.changedTouches[0].clientX-x0;if(Math.abs(d)>60)auf(offen+(d<0?1:-1));x0=null};
addEventListener('keydown',e=>{if(offen<0)return;if(e.key==='Escape')zu();if(e.key==='ArrowLeft')auf(offen-1);if(e.key==='ArrowRight')auf(offen+1)});
setInterval(()=>{if(!verbunden&&!liest&&!(job&&job.laeuft))einlesen()},3000);
malen();einlesen();status();
</script></body></html>"""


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

    def do_GET(self):
        if not self.erlaubt():
            return self.senden({}, code=403)
        u = urlsplit(self.path)
        if u.path == "/":
            return self.senden(SEITE.encode(), "text/html; charset=utf-8")
        if u.path == "/api/status":
            return self.senden(job)
        if u.path == "/api/liste":
            try:
                return self.senden(liste())
            except (KeineKamera, KameraFehler) as e:
                return self.senden({"fehler": str(e)})
        if u.path in ("/klein", "/gross"):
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
        if self.path == "/api/laden":
            return self.senden({"ok": starte(daten.get("pfade", []))})
        if self.path == "/api/ende":
            job["abbruch"] = True
            self.senden({"ok": True})
            ende.set()
            return
        if self.path == "/api/abbruch":
            job["abbruch"] = True
            return self.senden({"ok": True})
        self.senden({}, code=404)


ende = threading.Event()
ADRESSE = "http://localhost:%d" % PORT


def eigener(pfad, daten=None):
    """Fragt ein schon laufendes omdphoto auf diesem Geraet."""
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, pfad), data=daten,
                                 headers={"X-Kamerabilder": "1"})
    with opener.open(req, timeout=3) as r:
        return json.loads(r.read())


def neuer_server():
    s = ThreadingHTTPServer(("127.0.0.1", PORT), Seite)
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
        os.system("internalbrowser " + ADRESSE)


def main():
    try:   # laeuft schon eines?
        if eigener("/api/status").get("version") == VERSION:
            print("omdphoto laeuft bereits.")
            return anzeigen()
        eigener("/api/ende", b"{}")   # aeltere Version ersetzen
        time.sleep(1.5)
    except Exception:
        pass
    for n in range(5):
        try:
            server = neuer_server()
            break
        except OSError as e:
            if n == 4:
                print("Start nicht moeglich: %s" % e)
                print("Bitte a-Shell ganz schliessen und noch einmal starten.")
                return
            time.sleep(1)
    print("omdphoto %s laeuft: %s" % (VERSION, ADRESSE))
    print("Bilder landen in: " + ZIEL)
    print("Beenden: Knopf in der App oder Strg+C")
    anzeigen()
    zuletzt = time.time()
    try:
        while not ende.wait(1):
            jetzt = time.time()
            if jetzt - zuletzt > 5:   # iOS hatte das Programm angehalten: Verbindung pruefen
                try:
                    eigener("/api/status")
                except Exception:
                    zumachen(server)
                    try:
                        server = neuer_server()
                    except OSError:
                        jetzt = 0   # gleich noch einmal versuchen
            zuletzt = jetzt
        time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    zumachen(server)
    print("Beendet.")


if __name__ == "__main__":
    main()
