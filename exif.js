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
  r.sub = wort(x.get(0x9291));
  if (mk) {   // Herstellerangaben von Olympus / OM System: Objektivname und Serienaufnahme
    const kopf = txt(mk.o, 10), weit = kopf === 'OM SYSTEM' ? 16 : kopf === 'OLYMPUS' ? 12 : 0;
    if (weit && mk.o + weit < n) {
      const ml = v.getUint16(mk.o + weit - 4) === 0x4949, m = ifd(mk.o + weit, mk.o, ml), q = m.get(0x2010), c = m.get(0x2020), unter = e => ifd(e.typ === 7 ? e.o : mk.o + zahl(e), mk.o, ml);
      if (c) { const d = unter(c).get(0x600); if (d && d.typ === 3 && d.l >= 2 && d.o + 4 <= n) r.reihe = [v.getUint16(d.o, ml), v.getUint16(d.o + 2, ml)]; }   // [0 = Einzelbild, sonst Serie oder Bracketing; Nummer in der Serie]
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
