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
