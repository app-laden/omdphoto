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
