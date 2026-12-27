{
const DATI = JSON.parse(document.getElementById('serie').textContent), MESI = ['gen','feb','mar','apr','mag','giu','lug','ago','set','ott','nov','dic'];
const VISTE = {'1d':['i1','ogni 5 minuti'],'5d':['i5','ogni 15 minuti'],'1m':['g','giornaliero'],'3m':['g','giornaliero'],'6m':['g','giornaliero'],'ytd':['g','giornaliero'],'3a':['s','settimanale'],'all':['m','mensile']};
const num = v => v.toLocaleString('it-IT', {minimumFractionDigits:2, maximumFractionDigits:2});
const parti = t => ({a:t.slice(0,4), m:MESI[+t.slice(5,7)-1], g:+t.slice(8,10), h:t.slice(11)});
const lunga = t => { const p = parti(t); return `${p.g} ${p.m} ${p.a}` + (p.h ? `, ${p.h}` : ''); };
const corta = (t, v) => { const p = parti(t); return v==='1d' ? p.h || 'chiusura' : v==='all' ? p.a : v==='3a' ? `${p.m} ${p.a}` : `${p.g} ${p.m}`; };
function inizio(fine, v) {
  if (v==='ytd') return fine.slice(0,4)+'-01-01';
  const n = {'1m':1,'3m':3,'6m':6}[v]; if (!n) return '';
  const [a,m,g] = fine.slice(0,10).split('-').map(Number), d = new Date(Date.UTC(a, m-1-n, 1));
  const max = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth()+1, 0)).getUTCDate();
  d.setUTCDate(Math.min(g, max)); return d.toISOString().slice(0,10);
}
function punti(s, v) {
  let serie = s[VISTE[v][0]] || []; if (!serie.length) return {p:[], base:null};
  // l'ultimo scambio infragiornaliero può differire dalla chiusura ufficiale: la si aggiunge in coda
  if ((v==='1d' || v==='5d') && s.g?.length && s.g.at(-1)[0] === serie.at(-1)[0].slice(0,10)) serie = [...serie, s.g.at(-1)];
  const da = inizio(serie.at(-1)[0], v), p = serie.filter(x => x[0] >= da);
  // 1d e ytd si misurano dalla chiusura precedente, le altre viste dal primo punto mostrato
  const prima = v==='1d' ? s.g.filter(x => x[0] < p[0][0].slice(0,10)) : v==='ytd' ? serie.filter(x => x[0] < da) : [];
  return {p, base: prima.length ? prima.at(-1)[1] : p[0]?.[1]};
}
for (const box of document.querySelectorAll('.grafico')) {
  const s = DATI[box.dataset.t] || {}, svg = box.querySelector('svg'), info = box.querySelector('.info'), leg = box.querySelector('.livelli');
  const livelli = [['ing','Ingresso max',+box.dataset.ing],['stop','Stop',+box.dataset.stop]].filter(l => l[2] > 0);
  let vista = '6m', p = [], X, Y;
  const testo = () => {
    if (!p.length) { info.textContent = 'Dati N/D per questa vista'; return; }
    const {base} = punti(s, vista), var_ = (p.at(-1)[1]/base-1)*100;
    info.textContent = `${lunga(p[0][0])} – ${lunga(p.at(-1)[0])} · ${VISTE[vista][1]}${vista==='1d'||vista==='5d' ? ' (ora di New York)' : ''} · ${var_>=0?'+':'−'}${num(Math.abs(var_))}%`;
  };
  const disegna = () => {
    const L = svg.clientWidth, A = 210, dx = 54, giu = 24;
    svg.setAttribute('viewBox', `0 0 ${L} ${A}`); svg.replaceChildren(); if (!p.length || !L) return;
    const val = p.map(x => x[1]), corto = vista==='1d' || vista==='5d';
    let lo = Math.min(...val), hi = Math.max(...val);
    if (!corto) for (const l of livelli) { lo = Math.min(lo, l[2]); hi = Math.max(hi, l[2]); }
    const m = (hi-lo)*.06 || hi*.01; lo = Math.max(0, lo-m); hi += m;
    X = i => p.length < 2 ? (L-dx)/2 : i/(p.length-1)*(L-dx); Y = v => 8+(hi-v)/(hi-lo)*(A-giu-8);
    const nodo = (tag, attr, t) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attr) e.setAttribute(k, attr[k]); if (t) e.textContent = t; svg.append(e); return e; };
    for (let i=0; i<4; i++) { const v = lo+(hi-lo)*(i+.5)/4; nodo('line',{class:'gr',x1:0,x2:L-dx,y1:Y(v),y2:Y(v)}); nodo('text',{x:L-dx+6,y:Y(v)+4},num(v)); }
    const tacche = Math.min(L<430 ? 3 : 5, p.length); let ultimo = '';
    for (let i=0; i<tacche; i++) {
      const k = tacche<2 ? 0 : Math.round(i*(p.length-1)/(tacche-1)), t = corta(p[k][0], vista); if (t===ultimo) continue; ultimo = t;
      nodo('text',{x:X(k),y:A-4,'text-anchor':i===0?'start':i===tacche-1?'end':'middle'},t);
    }
    leg.replaceChildren(...livelli.map(([c,nome,v]) => { const e = document.createElement('span'), dentro = v>=lo && v<=hi; e.className = c; e.textContent = `${nome} ${num(v)} $${dentro ? '' : ' (fuori scala)'}`; if (dentro) nodo('line',{class:c,x1:0,x2:L-dx,y1:Y(v),y2:Y(v)}); return e; }));
    nodo('polyline',{points:p.map((x,i) => `${X(i).toFixed(1)},${Y(x[1]).toFixed(1)}`).join(' ')});
    nodo('circle',{class:'punto',cx:X(p.length-1),cy:Y(val.at(-1)),r:4});
    svg.setAttribute('aria-label', `${box.dataset.t}: ${info.textContent}`);
  };
  const scegli = v => {
    vista = v; p = punti(s, v).p; testo(); disegna();
    for (const b of box.querySelectorAll('button')) b.setAttribute('aria-pressed', b.dataset.v===v);
  };
  for (const b of box.querySelectorAll('button')) { b.disabled = !punti(s, b.dataset.v).p.length; b.onclick = () => scegli(b.dataset.v); }
  const leggi = e => {
    if (!p.length || !X) return; const r = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(p.length-1, Math.round((e.clientX-r.left)/(svg.clientWidth-54)*(p.length-1)))), c = svg.querySelector('.punto');
    c.setAttribute('cx', X(i)); c.setAttribute('cy', Y(p[i][1])); info.textContent = `${lunga(p[i][0])}: ${num(p[i][1])} $`;
  };
  svg.addEventListener('pointermove', leggi); svg.addEventListener('pointerdown', leggi);
  svg.addEventListener('pointerleave', () => { testo(); disegna(); });
  scegli('6m'); const occhio = new ResizeObserver(disegna); occhio.observe(svg);
}
}
