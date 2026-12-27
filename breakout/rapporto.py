"""Applica le regole ai giudizi del comitato e crea il report HTML privato.

python -m breakout.rapporto privato/giudizi.json privato/report.html [privato/portafoglio.json]
"""
from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

from .punteggio import totale
from .run import RADICE, carica_config

RUOLI = [("macro", "Macro"), ("fondamentale", "Fondamentale"), ("tecnico", "Tecnico"),
         ("rischio", "Rischio"), ("contraria", "Perché NON comprare")]
VISTE = [("1d", "1d"), ("5d", "5d"), ("1m", "1m"), ("3m", "3m"), ("6m", "6m"), ("ytd", "YTD"), ("3a", "3a"), ("all", "All")]
VOCI = [("forza_relativa", "Forza relativa"), ("volume", "Volume"), ("catalizzatore", "Catalizzatore"),
        ("volatilita", "Volatilità in calo"), ("fondamentali", "Fondamentali")]


def applica_regole(dati: dict, giudizi: dict, cfg: dict, portafoglio: dict | None = None) -> list[dict]:
    """Il codice può solo declassare un COMPRA, mai promuovere un titolo."""
    if giudizi["seduta"] != dati["seduta"]:
        raise ValueError(f"Giudizi del {giudizi['seduta']}, dati del {dati['seduta']}: non corrispondono.")
    per_ticker = {g["ticker"]: g for g in giudizi["titoli"]}
    ignoti = set(per_ticker) - {c["ticker"] for c in dati["candidati"]}
    if ignoti:
        raise ValueError(f"Titoli non presenti tra i candidati: {sorted(ignoti)}")
    p, righe = cfg["piano"], []
    for c in dati["candidati"]:
        g = per_ticker.get(c["ticker"], {})
        cat = g.get("catalizzatore") or {}
        punti = dict(c["punti"], catalizzatore=None)
        if cat.get("punti") is not None and str(cat.get("link", "")).startswith("https://") and cat.get("data"):
            punti["catalizzatore"] = max(0.0, min(float(cat["punti"]), float(cfg["pesi"]["catalizzatore"])))
        righe.append({**c, "giudizio": g, "punti": punti, "punti_totali": totale(punti)})
    righe.sort(key=lambda r: (-r["punti_totali"], r["ticker"]))

    tutte = (portafoglio or {}).get("posizioni", [])
    aperte = [x for x in tutte if x.get("conta", True)]  # "conta": false = aperta prima di questo metodo
    posti, settori = p["posizioni_max"] - len(aperte), {}
    for x in aperte:
        settori[x.get("settore")] = settori.get(x.get("settore"), 0) + 1
    gia_in = {x["ticker"] for x in tutte}
    for i, r in enumerate(righe):
        g, blocchi = r["giudizio"], []
        r["al_comitato"] = i < cfg["selezione"]["al_comitato"]
        decisione = g.get("decisione", "OSSERVA") if r["al_comitato"] else "OSSERVA"
        if decisione not in ("COMPRA", "OSSERVA", "SCARTA"):
            raise ValueError(f"{r['ticker']}: decisione non ammessa: {decisione}")
        if g.get("veto"):
            decisione = "SCARTA"
            blocchi.append("veto del risk manager")
        if decisione == "COMPRA":
            et = g.get("etoro") or {}
            if not dati["seduta_valida"]:
                blocchi.append("dati della seduta incompleti")
            if not dati["mercato_favorevole"]:
                blocchi.append("mercato sfavorevole: solo osservazione")
            if et.get("negoziabile") is None:
                blocchi.append("eToro: N/D")
            elif not et["negoziabile"]:
                blocchi.append("non acquistabile su eToro")
            if not r["piano"]["valido"]:
                blocchi.append("stop non calcolabile")
            if r["ticker"] in gia_in:
                blocchi.append("già in portafoglio")
            if not all((g.get("comitato") or {}).get(k) for k, _ in RUOLI):
                blocchi.append("giudizi del comitato incompleti")
            if posti <= 0:
                blocchi.append(f"già {p['posizioni_max']} posizioni")
            sett = r.get("settore")
            if settori.get(sett, 0) >= p["per_settore_max"]:
                blocchi.append(f"già {p['per_settore_max']} titoli nel settore {sett or 'N/D'}")
            if blocchi:
                decisione = "OSSERVA"
            else:
                posti -= 1
                settori[sett] = settori.get(sett, 0) + 1
        r["decisione"], r["blocchi"] = decisione, blocchi
    return righe


def n(x, dec=2, suff="") -> str:
    if x is None:
        return "N/D"
    return f"{x:,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".") + suff


def importo(x) -> str:
    return n(x / 1e6, 1, " mln $") if x is not None else "N/D"


def link(url, testo) -> str:
    url = str(url or "")
    return f'<a href="{escape(url, True)}" rel="noopener">{escape(testo)}</a>' if url.startswith("https://") else escape(testo)


def grafico(ticker: str, piano: dict) -> str:
    liv = f' data-ing="{piano["ingresso_max"]}" data-stop="{piano["stop"]}"' if piano["valido"] else ""
    tasti = "".join(f'<button type="button" data-v="{v}">{t}</button>' for v, t in VISTE)
    return (f'<div class="grafico" data-t="{escape(ticker, True)}"{liv}><div class="viste" role="group" aria-label="Orizzonte temporale">{tasti}</div>'
            '<p class="info" aria-live="polite">Grafico N/D</p><svg role="img"></svg><p class="livelli"></p></div>')


def scheda(r: dict) -> str:
    g, m, pi = r["giudizio"], r["misure"], r["piano"]
    et, cat, com = g.get("etoro") or {}, g.get("catalizzatore") or {}, g.get("comitato") or {}
    d = r["decisione"]
    h = [f'<article class="{d.lower()}"><header><h3>{escape(r["ticker"])} <small>{escape(r["nome"])}</small></h3>'
         f'<b class="esito">{d}</b></header>']
    h.append(f'<p class="meta">Punteggio <b>{n(r["punti_totali"], 0)}/100</b> · convinzione {escape(g.get("convinzione") or "N/D")}'
             f' · {escape(r.get("settore") or "settore N/D")} · scambi medi {importo(m["scambi_medi_usd"])}/giorno</p>')
    if r["blocchi"]:
        h.append(f'<p class="avviso">Regole applicate: {escape("; ".join(r["blocchi"]))}.</p>')
    if g.get("motivo"):
        h.append(f'<p>{escape(g["motivo"])}</p>')
    h.append(grafico(r["ticker"], pi))
    if d == "COMPRA":
        sc = g.get("scenari") or {}
        medio = sc.get("medio")
        perdita = m["chiusura"] - pi["stop"]
        rr = (medio - m["chiusura"]) / perdita if medio is not None else None
        celle = [("Ingresso", f'{n(pi["ingresso_min"])} – {n(pi["ingresso_max"])} $'), ("Non inseguire oltre", n(pi["ingresso_max"], 2, " $")),
                 ("Stop", f'{n(pi["stop"])} $ (−{n(pi["distanza_stop_pct"], 1)}%)'), ("Quota massima del capitale", n(pi["quota_capitale_pct"], 1, "%")),
                 ("Scenari: peggiore / medio / migliore", " / ".join(n(sc.get(k)) for k in ("peggiore", "medio", "migliore")) + " $"),
                 ("Rendimento/rischio, scenario medio", n(rr, 1)),
                 ("Spread eToro", n(et.get("spread_pct"), 2, "%")), ("Costo stimato eToro", n(et.get("costo_pct"), 2, "%"))]
        h.append("<dl>" + "".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in celle) + "</dl>")
        h.append(f'<p><b>Tesi.</b> {escape(g.get("tesi") or "N/D")}</p><p><b>Non vale più se</b> {escape(g.get("invalidazione") or "N/D")}</p>')
        h.append('<p class="meta">Uscita: chiusura sotto la media a 20 giorni, oppure dopo 60 sedute. Dopo l\'acquisto ricalcola lo stop: prezzo pagato meno 2 ATR '
                 f'({n(2 * m["atr"])} $).</p>')
    voci = "".join(f"<li>{t}: {n(r['punti'].get(k), 1)}</li>" for k, t in VOCI)
    pareri = "".join(f"<dt>{t}</dt><dd>{escape(com[k])}</dd>" for k, t in RUOLI if com.get(k))
    fonte = f'<p><b>Catalizzatore.</b> {link(cat.get("link"), cat.get("testo") or "N/D")} {escape(cat.get("data") or "")}</p>'
    h.append(f'<p class="meta">Prossima trimestrale: {escape(r.get("trimestrale") or "N/D")}</p>{fonte}'
             f'<details{" open" if d == "COMPRA" else ""}><summary>Pareri del comitato e punteggio</summary>'
             f'<dl class="pareri">{pareri}</dl><ul>{voci}</ul></details></article>')
    return "".join(h)


CSS = """
:root{color-scheme:light dark;--bg:#f6f7f5;--fg:#1d2421;--sub:#59645f;--card:#fff;--bordo:#d8ddd9;--ok:#176b48;--no:#a5352b;--oss:#80590c}
@media(prefers-color-scheme:dark){:root{--bg:#141816;--fg:#e8ece9;--sub:#a3afa9;--card:#1d2320;--bordo:#37403b;--ok:#6cc79c;--no:#ef8d82;--oss:#dfb258}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main{max-width:760px;margin:auto;padding:24px 16px 48px}h1{font-size:1.6rem;line-height:1.2;margin:0 0 4px}h2{font-size:1.2rem;margin:32px 0 12px}
h3{font-size:1.15rem;margin:0}h3 small{font-weight:400;color:var(--sub);font-size:.85rem}p{margin:8px 0}.meta{color:var(--sub);font-size:.9rem}
article{background:var(--card);border:1px solid var(--bordo);border-radius:8px;padding:16px;margin:0 0 16px}
header{display:flex;justify-content:space-between;gap:12px;align-items:baseline}.esito{color:var(--oss)}.compra .esito{color:var(--ok)}.scarta .esito{color:var(--no)}
.sintesi{font-size:1.15rem;font-weight:600}.avviso{color:var(--oss)}svg{width:100%;height:auto;margin:8px 0}polyline{fill:none;stroke:var(--fg);stroke-width:2;stroke-linejoin:round}
.grafico svg{display:block;height:210px;margin:4px 0;touch-action:pan-y}circle{fill:var(--fg)}line{stroke-width:1.5;stroke-dasharray:5 4}line.gr{stroke:var(--bordo);stroke-width:1;stroke-dasharray:none}
line.ing{stroke:var(--ok)}line.stop{stroke:var(--no)}text{fill:var(--sub);font-size:12px}.viste{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));margin-top:12px;border-bottom:1px solid var(--bordo)}
.viste button{min-height:44px;padding:0;border:0;border-bottom:3px solid transparent;background:none;color:var(--sub);font:inherit;font-size:14px;cursor:pointer}
.viste button[aria-pressed=true]{color:var(--fg);font-weight:700;border-color:var(--fg)}.viste button:disabled{opacity:.4;cursor:default}.viste button:focus-visible{outline:2px solid var(--fg);outline-offset:-3px}
.info{font-size:.9rem;font-variant-numeric:tabular-nums;min-height:2.7em;margin:8px 0 0}.livelli{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.85rem;margin:0}.livelli .ing{color:var(--ok)}.livelli .stop{color:var(--no)}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px 16px;margin:12px 0}dl div{min-width:0}dt{color:var(--sub);font-size:.85rem}
dd{margin:0;font-variant-numeric:tabular-nums}.pareri{display:block}.pareri dd{margin:0 0 10px}summary{cursor:pointer;padding:8px 0}a{color:inherit}
.tab{overflow-x:auto}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:6px 10px 6px 0;border-bottom:1px solid var(--bordo)}
"""


def pagina(dati: dict, giudizi: dict, righe: list[dict], portafoglio: dict | None = None,
           grafici: dict | None = None) -> str:
    compra = [r for r in righe if r["decisione"] == "COMPRA"]
    sintesi = f'Da valutare per l\'acquisto: {", ".join(r["ticker"] for r in compra)}' if compra else "Oggi nessuna operazione"
    spy, fav = dati["spy"], dati["mercato_favorevole"]
    macro = giudizi.get("macro") or {}
    fonti = " · ".join(link(f.get("link"), f.get("titolo", "fonte")) for f in macro.get("fonti", []))
    h = [f'<!DOCTYPE html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<title>Comitato breakout</title><meta name="claude:search" content="Report quotidiano sui breakout delle azioni USA: decisioni del comitato, grafici, livelli di ingresso e stop, posizioni aperte e fonti."><style>{CSS}</style></head><body><main>'
         f'<h1>Comitato breakout</h1><p class="meta">Seduta USA del {escape(dati["seduta"])} · dati generati {escape(dati["generato_utc"])}</p>'
         f'<p class="sintesi">{escape(sintesi)}</p>'
         f'<p>Mercato {"favorevole" if fav else "sfavorevole: solo osservazione"}: SPY {n(spy["chiusura"])} $, media a 200 giorni {n(spy["media200"])} $.</p>']
    if not dati["seduta_valida"]:
        h.append('<p class="avviso">Dati incompleti: nessun segnale valido.</p>')
    h.append(f'<p class="meta">Prezzi disponibili per il {n(dati["copertura"] * 100, 0)}% di {n(dati["titoli_universo"], 0)} titoli · {dati["segnali_trovati"]} segnali trovati.</p>')
    if macro.get("testo"):
        h.append(f'<h2>Quadro di mercato</h2><p>{escape(macro["testo"])}</p><p class="meta">{fonti}</p>')
    if portafoglio and portafoglio.get("posizioni"):
        corpo = "".join(f'<tr><td>{escape(x["ticker"])}</td><td>{n(x.get("rendimento_pct"), 1, "%")}</td><td>{escape(x.get("nota") or "")}</td></tr>'
                        for x in portafoglio["posizioni"])
        h.append(f'<h2>Le tue posizioni</h2><div class="tab"><table><tr><th>Titolo</th><th>Rendimento</th><th>Da fare</th></tr>{corpo}</table></div>')
        fuori = [x["ticker"] for x in portafoglio["posizioni"] if not x.get("conta", True)]
        usati = len(portafoglio["posizioni"]) - len(fuori)
        massimo = carica_config()["piano"]["posizioni_max"]
        nota = f" Non contate perché aperte con altre regole: {', '.join(fuori)}." if fuori else ""
        h.append(f'<p class="meta">Posti del comitato occupati: {usati} su {massimo}.{escape(nota)}</p>')
    esaminati = [r for r in righe if r["al_comitato"]]
    for titolo, gruppo in (("Compra", compra), ("Osserva", [r for r in esaminati if r["decisione"] == "OSSERVA"]),
                           ("Scarta", [r for r in righe if r["decisione"] == "SCARTA"])):
        if gruppo:
            h.append(f"<h2>{titolo}</h2>" + "".join(scheda(r) for r in gruppo))
    h.append('<p class="meta">Analisi prodotta da un\'AI su dati gratuiti, che possono contenere errori. Il metodo non è stato verificato sul passato. '
             'Non è consulenza finanziaria e nessun rendimento è garantito. '
             'Grafici: prezzi rettificati per split e dividendi.</p></main>')
    mostrati = {r["ticker"] for r in righe}
    serie = {t: x for t, x in (grafici or {}).get("titoli", {}).items() if t in mostrati} if (
        grafici and grafici.get("seduta") == dati["seduta"]) else {}
    testo = json.dumps(serie, separators=(",", ":")).replace("<", "\\u003c")
    js = (Path(__file__).parent / "grafico.js").read_text(encoding="utf-8")
    h.append(f'<script type="application/json" id="serie">{testo}</script><script>{js}</script></body></html>')
    return "".join(h)


def main(argv: list[str]) -> None:
    leggi = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))
    dati, giudizi, cfg = leggi(RADICE / "output" / "candidati.json"), leggi(argv[0]), carica_config()
    port = leggi(argv[2]) if len(argv) > 2 else None
    f = RADICE / "output" / "grafici.json"
    graf = leggi(f) if f.exists() else None
    righe = applica_regole(dati, giudizi, cfg, port)
    Path(argv[1]).write_text(pagina(dati, giudizi, righe, port, graf), encoding="utf-8")
    for r in righe:
        print(r["ticker"], r["punti_totali"], r["decisione"], "; ".join(r["blocchi"]))


if __name__ == "__main__":
    main(sys.argv[1:])
