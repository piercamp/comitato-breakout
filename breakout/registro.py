"""Registro dei segnali ed esiti. I rendimenti sono lordi e calcolati solo su sedute già chiuse."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

BASE = ["seduta", "ticker", "mercato_favorevole", "punti_calcolati", "atr_pct"]


def _posizione(df: pd.DataFrame, seduta: str) -> int | None:
    trovati = [i for i, d in enumerate(df.index) if d.date().isoformat() == seduta]
    return trovati[0] if trovati else None


def esito(df: pd.DataFrame, spy: pd.DataFrame, seduta: str, atr_pct: float, cfg: dict) -> dict:
    """Ingresso all'apertura successiva. Tutto è ricalcolato sulla serie attuale, quindi regge gli split."""
    out: dict = {}
    i, k = _posizione(df, seduta), _posizione(spy, seduta)
    if i is None or k is None or i + 1 >= len(df) or k + 1 >= len(spy):
        return out
    ingresso, ingresso_spy = df["Open"].iloc[i + 1], spy["Open"].iloc[k + 1]
    for n in cfg["esiti"]:
        if i + n < len(df) and k + n < len(spy):
            r = df["Close"].iloc[i + n] / ingresso - 1
            out[f"rend_{n}"] = round(float(r), 4)
            out[f"extra_spy_{n}"] = round(float(r - (spy["Close"].iloc[k + n] / ingresso_spy - 1)), 4)
    p = cfg["piano"]
    chiusura = df["Close"].iloc[i]
    atr = atr_pct * chiusura
    if ingresso > chiusura + p["zona_atr"] * atr or ingresso < chiusura - p["zona_atr"] * atr:
        out["piano_stato"] = "NON ESEGUITO"
        return out
    stop, media20 = ingresso - p["stop_atr"] * atr, df["Close"].rolling(20).mean()
    out["piano_stato"] = "APERTO"
    for j in range(i + 1, min(len(df), i + 1 + p["sedute_max"])):
        uscita = motivo = None
        if df["Low"].iloc[j] <= stop:
            uscita, motivo = min(stop, df["Open"].iloc[j]), "STOP"
        elif df["Close"].iloc[j] < media20.iloc[j]:
            uscita, motivo = df["Close"].iloc[j], "MEDIA20"
        elif j == i + p["sedute_max"]:
            uscita, motivo = df["Close"].iloc[j], "TEMPO"
        if motivo:
            out.update(piano_stato=motivo, piano_rend=round(float(uscita / ingresso - 1), 4))
            break
    return out


def colonne(cfg: dict) -> list[str]:
    return BASE + [f"{a}_{n}" for n in cfg["esiti"] for a in ("rend", "extra_spy")] + ["piano_stato", "piano_rend"]


def aggiorna(file: Path, nuovi: list[dict], prezzi: dict, spy: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    righe = pd.read_csv(file, dtype={"ticker": str}, keep_default_na=False,
                        na_values=[""]).to_dict("records") if file.exists() else []
    visti = {(r["seduta"], r["ticker"]) for r in righe}
    righe += [r for r in nuovi if (r["seduta"], r["ticker"]) not in visti]
    ultimo = f"rend_{max(cfg['esiti'])}"
    for r in righe:
        chiuso = r.get("piano_stato") not in (None, "APERTO") and not pd.isna(r.get("piano_stato"))
        if (pd.isna(r.get(ultimo)) or not chiuso) and r["ticker"] in prezzi:
            r.update(esito(prezzi[r["ticker"]], spy, r["seduta"], float(r["atr_pct"]), cfg))
    df = pd.DataFrame(righe, columns=colonne(cfg))
    df.to_csv(file, index=False)
    return df
