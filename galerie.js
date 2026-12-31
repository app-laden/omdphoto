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
