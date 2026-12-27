"""Fondamentali dai bilanci ufficiali SEC (companyfacts). Ciò che non si trova resta None."""
from __future__ import annotations

import datetime as dt

RICAVI = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
          "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense",
          "SalesRevenueNet", "Revenue"]
PATRIMONIO = ["StockholdersEquity", "EquityAttributableToOwnersOfParent", "Equity"]
DEBITO_TOTALE = ["LongTermDebt", "Borrowings"]
DEBITO_PARTI = ["LongTermDebtNoncurrent", "LongTermDebtCurrent"]
DEBITO_BREVE = ["ShortTermBorrowings"]
# grandi divisioni del codice SIC, usate solo se Yahoo non fornisce il settore
SIC = [(100, 999, "Agricoltura"), (1000, 1499, "Materie prime ed energia"), (1500, 1799, "Costruzioni"),
       (2830, 2836, "Farmaceutico e biotech"), (3570, 3579, "Hardware e semiconduttori"),
       (3670, 3679, "Hardware e semiconduttori"), (3840, 3851, "Dispositivi medici"), (2000, 3999, "Manifattura"),
       (4000, 4899, "Trasporti e comunicazioni"), (4900, 4999, "Servizi pubblici"), (5000, 5199, "Ingrosso"),
       (5200, 5999, "Commercio al dettaglio"), (6000, 6799, "Finanza e immobiliare"),
       (7370, 7379, "Software e servizi IT"), (8000, 8099, "Servizi sanitari"), (7000, 8999, "Altri servizi")]


def settore_sic(codice) -> str | None:
    try:
        c = int(codice)
    except (TypeError, ValueError):
        return None
    return next((nome for a, b, nome in SIC if a <= c <= b), None)


def _voci(facts: dict, tag: str) -> list[tuple[str, list[dict]]]:
    return [(unita, righe) for schema in ("us-gaap", "ifrs-full")
            for unita, righe in facts.get(schema, {}).get(tag, {}).get("units", {}).items() if len(unita) == 3]


def crescita_ricavi(facts: dict, oggi: dt.date) -> float | None:
    """Ultimo trimestre (o anno) contro lo stesso periodo dell'anno prima."""
    migliore = None
    for tag in RICAVI:
        for _, righe in _voci(facts, tag):
            for minimo, massimo, eta in ((80, 100, 200), (350, 380, 500)):
                periodi = {}
                for r in sorted(righe, key=lambda r: r.get("filed", "")):
                    if "start" not in r:
                        continue
                    a, b = dt.date.fromisoformat(r["start"]), dt.date.fromisoformat(r["end"])
                    if minimo <= (b - a).days <= massimo:
                        periodi[b] = r["val"]
                if not periodi:
                    continue
                fine = max(periodi)
                prima = [v for b, v in periodi.items() if 350 <= (fine - b).days <= 380]
                if (oggi - fine).days > eta or not prima or prima[0] <= 0:
                    continue
                if migliore is None or fine > migliore[0]:
                    migliore = (fine, periodi[fine] / prima[0] - 1)
    return None if migliore is None else round(migliore[1], 4)


def _istantanei(facts: dict, tag: str) -> dict[tuple[str, str], float]:
    return {(u, r["end"]): r["val"] for u, righe in _voci(facts, tag)
            for r in sorted(righe, key=lambda r: r.get("filed", "")) if "start" not in r}


def debito_equity(facts: dict, oggi: dt.date) -> float | None:
    """Debito finanziario / patrimonio netto in %, alla stessa data. Senza voci di debito resta None."""
    patrimonio = next((x for t in PATRIMONIO if (x := _istantanei(facts, t))), None)
    if not patrimonio:
        return None
    chiave = max(patrimonio, key=lambda k: k[1])
    if (oggi - dt.date.fromisoformat(chiave[1])).days > 500 or patrimonio[chiave] <= 0:
        return None
    leggi = lambda tags: [x for t in tags if (x := _istantanei(facts, t).get(chiave)) is not None]
    lungo = leggi(DEBITO_TOTALE)[:1] or leggi(DEBITO_PARTI)
    if not lungo:
        return None
    return round((sum(lungo) + sum(leggi(DEBITO_BREVE))) / patrimonio[chiave] * 100, 1)
