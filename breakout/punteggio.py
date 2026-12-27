"""Punteggio 0-100 (75 calcolati, 25 dal comitato) e piano operativo."""
from __future__ import annotations


def _scala(x: float, zero: float, pieno: float) -> float:
    return max(0.0, min(1.0, (x - zero) / (pieno - zero)))


def calcolato(m: dict, percentile: float | None, extra_spy: float | None,
              fond: dict | None, cfg: dict) -> dict[str, float | None]:
    """Punti per componente. None = N/D: vale zero e va mostrato come tale."""
    p, q = cfg["pesi"], cfg["punteggio"]
    out: dict[str, float | None] = {}
    if percentile is None or extra_spy is None:
        out["forza_relativa"] = None
    else:  # zero punti a chi non batte SPY
        out["forza_relativa"] = p["forza_relativa"] * percentile if extra_spy > 0 else 0.0
    # alla soglia minima 40% dei punti, poi cresce fino al volume "pieno"
    out["volume"] = p["volume"] * (0.4 + 0.6 * _scala(
        m["volume_rel"], cfg["segnale"]["volume_minimo"], q["volume_pieno"]))
    out["volatilita"] = None if m["contrazione"] is None else p["volatilita"] * _scala(
        m["contrazione"], q["contrazione_nulla"], q["contrazione_piena"])
    ricavi = (fond or {}).get("crescita_ricavi")
    debito = (fond or {}).get("debito_equity")
    if ricavi is None and debito is None:
        out["fondamentali"] = None
    else:
        meta = p["fondamentali"] / 2
        out["fondamentali"] = (meta if ricavi is not None and ricavi > 0 else 0.0) + (
            meta if debito is not None and debito <= q["debito_equity_max"] else 0.0)
    return {k: None if x is None else round(x, 1) for k, x in out.items()}


def totale(punti: dict[str, float | None]) -> float:
    return round(sum(x or 0.0 for x in punti.values()), 1)


def piano(chiusura: float, atr: float, cfg: dict) -> dict:
    """Livelli sulla chiusura. Dopo l'acquisto lo stop va ricalcolato sul prezzo effettivo."""
    p = cfg["piano"]
    stop = chiusura - p["stop_atr"] * atr
    if stop <= 0:
        return {"valido": False}
    dist = (chiusura - stop) / chiusura * 100
    return {
        "valido": True,
        "ingresso_min": round(chiusura - p["zona_atr"] * atr, 4),
        "ingresso_max": round(chiusura + p["zona_atr"] * atr, 4),
        "stop": round(stop, 4),
        "distanza_stop_pct": round(dist, 2),
        "quota_capitale_pct": round(min(p["rischio_pct"] / dist * 100, p["posizione_max_pct"]), 1),
    }
