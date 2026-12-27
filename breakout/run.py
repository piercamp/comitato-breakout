"""Scansione serale: python -m breakout.run [--forza]"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import yaml

from . import punteggio, registro, segnali

RADICE = Path(__file__).resolve().parent.parent


def carica_config() -> dict:
    return yaml.safe_load((RADICE / "config.yaml").read_text(encoding="utf-8"))


def scansiona(fonti, cfg: dict, uscita: Path, forza: bool = False) -> dict:
    uscita.mkdir(parents=True, exist_ok=True)
    file = uscita / "candidati.json"
    spy = fonti.prezzi(["SPY"]).get("SPY")
    if spy is None or segnali.mercato_favorevole(spy) is None:
        raise SystemExit("SPY non disponibile: nessun segnale, risultati precedenti invariati.")
    seduta = spy.index[-1].date().isoformat()
    if file.exists() and not forza:
        prec = json.loads(file.read_text(encoding="utf-8"))
        if prec["seduta"] == seduta and prec["seduta_valida"]:
            print(f"Seduta {seduta} già elaborata (festivo o nuova esecuzione).")
            return prec

    uni = fonti.universo(cfg["borse"])
    if uni.empty:
        raise SystemExit("Elenco titoli vuoto: nessun segnale, risultati precedenti invariati.")
    anagrafica = uni.set_index("ticker").to_dict("index")
    prezzi = fonti.prezzi(list(anagrafica))
    aggiornati = {t: d for t, d in prezzi.items() if d.index[-1].date().isoformat() == seduta}
    copertura = len(aggiornati) / len(anagrafica)
    valida = copertura >= cfg["copertura_minima"]
    favorevole = segnali.mercato_favorevole(spy)

    misure = {t: m for t, d in aggiornati.items() if (m := segnali.misura(d))}
    spy_3m = segnali.rendimento(spy["Close"], 63)
    extra = {t: None if m["rend_3m"] is None or spy_3m is None else m["rend_3m"] - spy_3m
             for t, m in misure.items()}
    rango = segnali.percentili(extra)
    trovati = [t for t, m in misure.items() if all(segnali.condizioni(m, cfg).values())] if valida else []

    def punti(t, fond=None):
        return punteggio.calcolato(misure[t], rango.get(t), extra[t], fond, cfg)

    provvisori = {t: punti(t) for t in trovati}
    ordine = sorted(trovati, key=lambda t: (-punteggio.totale(provvisori[t]), t))
    fond = {t: fonti.fondamentali(t, anagrafica[t]["cik"]) for t in ordine[:cfg["selezione"]["da_approfondire"]]}
    finali = {t: punti(t, fond[t]) for t in fond}
    scelti = sorted(fond, key=lambda t: (-punteggio.totale(finali[t]), t))[:cfg["selezione"]["al_catalizzatore"]]

    candidati = []
    for t in scelti:
        candidati.append({
            "ticker": t, "nome": anagrafica[t]["name"], **fond[t],
            "misure": {k: None if v is None else round(v, 4) for k, v in misure[t].items()},
            "extra_spy_3m": None if extra[t] is None else round(extra[t], 4),
            "punti": finali[t], "punti_calcolati": punteggio.totale(finali[t]),
            "piano": punteggio.piano(misure[t]["chiusura"], misure[t]["atr"], cfg),
            "comunicazioni_sec": fonti.comunicazioni(anagrafica[t]["cik"]),
        })
    ris = {
        "generato_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "seduta": seduta, "seduta_valida": valida, "copertura": round(copertura, 3),
        "titoli_universo": len(anagrafica), "titoli_misurati": len(misure),
        "mercato_favorevole": favorevole,
        "spy": {"chiusura": round(float(spy["Close"].iloc[-1]), 2),
                "media200": round(float(spy["Close"].tail(200).mean()), 2)},
        "segnali_trovati": len(trovati), "candidati": candidati,
    }
    nuovi = [{"seduta": seduta, "ticker": t, "mercato_favorevole": favorevole,
              "punti_calcolati": punteggio.totale(finali.get(t, provvisori[t])),
              "atr_pct": round(misure[t]["atr"] / misure[t]["chiusura"], 5)} for t in ordine]
    registro.aggiorna(uscita / "registro.csv", nuovi, prezzi, spy, cfg)
    serie = {"seduta": seduta, "titoli": fonti.grafici(scelti, seduta)}
    (uscita / "grafici.json").write_text(json.dumps(serie, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    file.write_text(json.dumps(ris, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    print(f"Seduta {seduta}: copertura {copertura:.0%}, segnali {len(trovati)}, candidati {len(candidati)}.")
    return ris


if __name__ == "__main__":
    from .dati import FontiReali
    scansiona(FontiReali(), carica_config(), RADICE / "output", "--forza" in sys.argv)
