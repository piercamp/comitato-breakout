"""Registra i giudizi del comitato: python -m breakout.decisioni privato/giudizi.json

Il file è pubblico: contiene solo il parere sul titolo, mai posizioni o limiti legati al conto.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from .rapporto import applica_regole
from .run import RADICE, carica_config

COLONNE = ["seduta", "ticker", "punti_totali", "decisione", "convinzione"]


def registra(dati: dict, giudizi: dict, cfg: dict, file: Path) -> pd.DataFrame:
    nuove = []
    for r in applica_regole(dati, giudizi, cfg):  # senza portafoglio, di proposito
        g = r["giudizio"]
        if r["al_comitato"] and g:
            nuove.append([r["seduta"] if "seduta" in r else dati["seduta"], r["ticker"], r["punti_totali"],
                          "SCARTA" if g.get("veto") else g.get("decisione", "OSSERVA"), g.get("convinzione")])
    df = pd.DataFrame(nuove, columns=COLONNE)
    if file.exists():
        prima = pd.read_csv(file, dtype={"ticker": str}, keep_default_na=False)
        df = pd.concat([prima[prima["seduta"] != dati["seduta"]], df])
    df.to_csv(file, index=False)
    return df


if __name__ == "__main__":
    leggi = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))
    df = registra(leggi(RADICE / "output" / "candidati.json"), leggi(sys.argv[1]), carica_config(),
                  RADICE / "output" / "decisioni.csv")
    print(f"DECISIONI OK: {len(df)} righe")
