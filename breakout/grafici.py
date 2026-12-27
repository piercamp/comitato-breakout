"""Serie per i grafici del report. Orari di New York, solo sedute già chiuse."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd


def _punti(s: pd.Series, formato: str) -> list[list]:
    return [[d.strftime(formato), round(float(v), 4)] for d, v in s.items()]


def componi(giornaliera: pd.Series | None, cinque_min: pd.Series | None, seduta: str) -> dict[str, list]:
    """g = giornaliera (14 mesi), s = settimanale (3 anni), m = mensile (tutto), i1 / i5 = 5 e 15 minuti."""
    out: dict[str, list] = {"i1": [], "i5": [], "g": [], "s": [], "m": []}
    fine = dt.date.fromisoformat(seduta)
    if giornaliera is not None:
        c = giornaliera.dropna()
        c = c[[d.date() <= fine for d in c.index]]
        if len(c):
            if c.index.tz is not None:
                c.index = c.index.tz_localize(None)
            limite = pd.Timestamp(fine)
            # l'ultima data di ogni settimana o mese è quella della chiusura reale
            ultimo = lambda chiave: c.groupby(chiave).tail(1)
            out["g"] = _punti(c[c.index >= limite - pd.DateOffset(months=14)], "%Y-%m-%d")
            out["s"] = _punti((x := ultimo(c.index.to_period("W")))[x.index >= limite - pd.DateOffset(years=3)], "%Y-%m-%d")
            out["m"] = _punti(ultimo(c.index.to_period("M")), "%Y-%m-%d")
    if cinque_min is not None:
        c = cinque_min.dropna()
        if len(c):
            c.index = c.index.tz_convert(ZoneInfo("America/New_York"))
            c = c[[d.date() <= fine for d in c.index]]
            giorni = sorted({d.date() for d in c.index})
            if giorni and giorni[-1] == fine:
                out["i1"] = _punti(c[[d.date() == fine for d in c.index]], "%Y-%m-%dT%H:%M")
                ultimi = set(giorni[-5:])
                c = c[[d.date() in ultimi for d in c.index]]
                out["i5"] = _punti(c.groupby([c.index.date, c.index.hour, c.index.minute // 15]).tail(1), "%Y-%m-%dT%H:%M")
    return out
