"""Segnale di breakout: calcoli sui prezzi giornalieri. Nessun valore viene stimato."""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_SEDUTE = 201  # servono a calcolare la media a 200 giorni


def true_range(df: pd.DataFrame) -> pd.Series:
    prec = df["Close"].shift(1)
    return pd.concat([df["High"] - df["Low"], (df["High"] - prec).abs(),
                      (df["Low"] - prec).abs()], axis=1).max(axis=1, skipna=False)


def rendimento(c: pd.Series, n: int) -> float | None:
    return float(c.iloc[-1] / c.iloc[-1 - n] - 1) if len(c) > n else None


def misura(df: pd.DataFrame) -> dict | None:
    """Misure dell'ultima seduta, oppure None se lo storico non basta o i dati non sono validi."""
    if len(df) < MIN_SEDUTE:
        return None
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    media_vol = float(v.iloc[-21:-1].mean())
    tr = true_range(df)
    atr = float(tr.tail(14).mean())
    ampiezza = float(h.iloc[-1] - l.iloc[-1])
    if min(media_vol, atr, ampiezza, float(c.iloc[-1])) <= 0:
        return None
    tr_pct = tr / c
    # contrazione: 10 sedute prima del segnale contro le 40 ancora precedenti
    prima = float(tr_pct.iloc[-51:-11].mean())
    return {
        "chiusura": float(c.iloc[-1]),
        "variazione": float(c.iloc[-1] / c.iloc[-2] - 1),
        "volume_rel": float(v.iloc[-1]) / media_vol,
        "pos_chiusura": float(c.iloc[-1] - l.iloc[-1]) / ampiezza,
        "sma20": float(c.tail(20).mean()),
        "sma50": float(c.tail(50).mean()),
        "sma200": float(c.tail(200).mean()),
        "atr": atr,
        "distanza_atr": float(c.iloc[-1] - c.tail(20).mean()) / atr,
        "contrazione": float(tr_pct.iloc[-11:-1].mean()) / prima if prima > 0 else None,
        "rend_3m": rendimento(c, 63),
        "scambi_medi_usd": float((c * v).iloc[-21:-1].mean()),
    }


def condizioni(m: dict, cfg: dict) -> dict[str, bool]:
    s = cfg["segnale"]
    return {
        "volume": m["volume_rel"] >= s["volume_minimo"],
        "trend": m["chiusura"] > m["sma50"] > m["sma200"],
        "chiusura_forte": m["variazione"] > 0 and m["pos_chiusura"] >= s["posizione_chiusura"],
        "non_esteso": m["distanza_atr"] <= s["distanza_max_atr"],
    }


def mercato_favorevole(spy: pd.DataFrame) -> bool | None:
    if len(spy) < 200:
        return None
    return bool(spy["Close"].iloc[-1] > spy["Close"].tail(200).mean())


def percentili(valori: dict[str, float | None]) -> dict[str, float]:
    """Posizione 0-1 di ogni titolo tra tutti quelli misurati."""
    s = pd.Series({k: x for k, x in valori.items() if x is not None and np.isfinite(x)}, dtype=float)
    return s.rank(pct=True).to_dict()
