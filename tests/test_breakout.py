import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from breakout import bilanci, punteggio, registro, segnali
from breakout.dati import numero, solo_sedute_chiuse, ticker_ordinario, togli_obbligazioni
from breakout.rapporto import applica_regole, pagina
from breakout.run import carica_config, scansiona

CFG = carica_config()


def serie(n=280, deriva=0.001, breakout=False, fine="2026-12-24", base=50.0):
    c = base * (1 + deriva) ** np.arange(n)
    df = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6},
                      index=pd.bdate_range(end=fine, periods=n))
    if breakout:
        i, p = df.index[-1], c[-2]
        df.loc[i] = [p, p * 1.022, p * 0.998, p * 1.02, 3e6]
    return df


class Finte:
    def __init__(self, quanti=10, mancanti=0, deriva_spy=0.0003):
        self.t = [f"T{chr(65 + i)}" for i in range(quanti)]
        self.p = {t: serie(breakout=i < 4, deriva=0.001 + i * 1e-4) for i, t in enumerate(self.t[:quanti - mancanti])}
        self.p["SPY"] = serie(deriva=deriva_spy, base=500)

    def universo(self, borse):
        return pd.DataFrame({"ticker": self.t, "name": self.t, "cik": range(len(self.t))})

    def prezzi(self, ts):
        return {t: self.p[t] for t in ts if t in self.p}

    def fondamentali(self, t, cik):
        return {"crescita_ricavi": 0.2, "debito_equity": None, "settore": "Tech", "trimestrale": None}

    def grafici(self, ts, seduta):
        return {t: {} for t in ts}

    def comunicazioni(self, cik):
        return []


def test_segnale_e_singole_condizioni():
    m = segnali.misura(serie(breakout=True))
    assert all(segnali.condizioni(m, CFG).values()), m
    assert m["volume_rel"] == pytest.approx(3.0)
    assert not segnali.condizioni({**m, "volume_rel": 1.49}, CFG)["volume"]
    assert not segnali.condizioni({**m, "variazione": -0.01}, CFG)["chiusura_forte"]
    assert not segnali.condizioni({**m, "distanza_atr": 2.01}, CFG)["non_esteso"]
    assert not segnali.condizioni({**m, "sma50": m["sma200"] * 0.9}, CFG)["trend"]


def test_storico_corto_o_nullo():
    assert segnali.misura(serie(n=200)) is None
    d = serie(); d["Volume"] = 0
    assert segnali.misura(d) is None


def test_punteggio_limiti_e_nd():
    m = {"volume_rel": 1.5, "contrazione": 0.7}
    p = punteggio.calcolato(m, 1.0, 0.1, {"crescita_ricavi": 0.1, "debito_equity": 50}, CFG)
    assert p == {"forza_relativa": 30, "volume": 10, "volatilita": 10, "fondamentali": 10}
    p = punteggio.calcolato({"volume_rel": 99, "contrazione": None}, None, None, None, CFG)
    assert p["forza_relativa"] is None and p["fondamentali"] is None and punteggio.totale(p) == 25
    assert punteggio.calcolato(m, 0.9, -0.01, None, CFG)["forza_relativa"] == 0
    assert sum(CFG["pesi"].values()) == 100


def test_piano():
    p = punteggio.piano(100, 4, CFG)
    assert (p["stop"], p["quota_capitale_pct"], p["ingresso_max"]) == (92, 12.5, 102)
    assert punteggio.piano(100, 0.5, CFG)["quota_capitale_pct"] == 20
    assert not punteggio.piano(10, 6, CFG)["valido"]


def test_dati():
    assert ticker_ordinario("BRK-B") and ticker_ordinario("AAPL")
    assert not ticker_ordinario("ABCDW") and not ticker_ordinario("X-WT")
    assert numero(float("nan")) is None and numero("Infinity") is None
    d = serie()
    dentro = dt.datetime(2026, 12, 24, 18, 0, tzinfo=dt.timezone.utc)
    assert len(solo_sedute_chiuse(d, dentro)) == len(d) - 1
    assert len(solo_sedute_chiuse(d, dentro + dt.timedelta(hours=4))) == len(d)


def _dopo(barre):
    d = serie(breakout=True)
    extra = pd.DataFrame(barre, columns=d.columns, index=pd.bdate_range("2026-12-25", periods=len(barre)))
    return pd.concat([d, extra])


def _esito(barre):
    d = _dopo(barre)
    c = float(serie(breakout=True)["Close"].iloc[-1])
    return registro.esito(d, d, "2026-12-24", 0.02, CFG), c


def test_esiti_del_registro():
    c = float(serie(breakout=True)["Close"].iloc[-1])
    e, _ = _esito([[c, c * 1.01, c * 0.99, c * 1.005, 1], [c, c, c * 0.9, c * 0.95, 1]])
    assert e["piano_stato"] == "STOP" and e["piano_rend"] == pytest.approx(-0.04)
    e, _ = _esito([[c, c * 1.01, c * 0.99, c * 1.005, 1], [c * 0.9, c * 0.9, c * 0.88, c * 0.89, 1]])
    assert e["piano_rend"] == pytest.approx(-0.10)  # apertura sotto lo stop: si esce al prezzo reale
    e, _ = _esito([[c * 1.05, c * 1.06, c, c * 1.05, 1]])
    assert e["piano_stato"] == "NON ESEGUITO"
    e, _ = _esito([[c, c * 1.1, c, c * (1 + i / 100), 1] for i in range(1, 6)])
    assert e["rend_5"] == pytest.approx(0.05) and e["piano_stato"] == "APERTO" and "rend_20" not in e
    assert registro.esito(serie(), serie(), "2026-12-24", 0.02, CFG) == {}
    e, _ = _esito([[c * 1.002 ** i, c * 1.002 ** i * 1.01, c * 1.002 ** i * .99, c * 1.002 ** i, 1] for i in range(65)])
    assert e["piano_stato"] == "TEMPO" and "rend_60" in e


def test_scansione_completa(tmp_path):
    r = scansiona(Finte(), CFG, tmp_path)
    assert r["segnali_trovati"] == 4 and r["mercato_favorevole"] and len(r["candidati"]) == 4
    assert len(pd.read_csv(tmp_path / "registro.csv")) == 4
    scansiona(Finte(), CFG, tmp_path, forza=True)
    assert len(pd.read_csv(tmp_path / "registro.csv")) == 4  # nessun doppione
    # la seduta successiva, il registro si aggiorna
    f = Finte()
    for t, d in f.p.items():
        c = d["Close"].iloc[-1]
        f.p[t] = pd.concat([d, pd.DataFrame([[c, c * 1.01, c * .99, c, 1e6]] * 6, columns=d.columns,
                                            index=pd.bdate_range("2026-12-25", periods=6))])
    scansiona(f, CFG, tmp_path)
    assert pd.read_csv(tmp_path / "registro.csv")["rend_5"].notna().sum() == 4


def test_copertura_bassa_e_mercato_sfavorevole(tmp_path):
    r = scansiona(Finte(mancanti=3), CFG, tmp_path / "a")
    assert not r["seduta_valida"] and r["segnali_trovati"] == 0
    r = scansiona(Finte(deriva_spy=-0.0003), CFG, tmp_path / "b")
    assert r["mercato_favorevole"] is False and r["segnali_trovati"] == 4


def _giudizio(t, **k):
    return {"ticker": t, "decisione": "COMPRA", "convinzione": "medio", "etoro": {"negoziabile": True},
            "catalizzatore": {"punti": 40, "testo": "x", "data": "2026-12-24", "link": "https://example.com"},
            "comitato": dict.fromkeys(["macro", "fondamentale", "tecnico", "rischio", "contraria"], "ok"), **k}


def test_regole_del_comitato(tmp_path):
    d = json.loads(json.dumps(scansiona(Finte(), CFG, tmp_path)))
    ts = [c["ticker"] for c in d["candidati"]]
    for i, c in enumerate(d["candidati"]):
        c["settore"] = f"S{i}"
    gi = lambda **k: {"seduta": d["seduta"], "titoli": [_giudizio(t, **k) for t in ts]}
    dec = lambda dd, g, p=None: [r["decisione"] for r in applica_regole(dd, g, CFG, p)]
    assert dec(d, gi()) == ["COMPRA"] * 4
    assert applica_regole(d, gi(), CFG)[0]["punti"]["catalizzatore"] == 25
    assert applica_regole(d, gi(catalizzatore={"punti": 20}), CFG)[0]["punti"]["catalizzatore"] is None
    assert dec(d, gi(veto=True)) == ["SCARTA"] * 4
    assert dec(d, gi(etoro={})) == ["OSSERVA"] * 4
    assert dec(d, gi(comitato={})) == ["OSSERVA"] * 4
    assert dec({**d, "mercato_favorevole": False}, gi()) == ["OSSERVA"] * 4
    assert dec(d, gi(), {"posizioni": [{"ticker": f"P{i}", "settore": "Z"} for i in range(4)]}).count("COMPRA") == 1
    vecchie = {"posizioni": [{"ticker": f"P{i}", "settore": "S0", "conta": False} for i in range(5)]}
    assert dec(d, gi(), vecchie) == ["COMPRA"] * 4
    assert dec(d, gi(), {"posizioni": [{"ticker": ts[0], "conta": False}]}).count("COMPRA") == 3
    stesso = {**d, "candidati": [{**c, "settore": "Tech"} for c in d["candidati"]]}
    assert dec(stesso, gi()).count("COMPRA") == 2
    with pytest.raises(ValueError):
        applica_regole(d, {**gi(), "seduta": "2020-01-01"}, CFG)


def test_report_sicuro(tmp_path):
    d = scansiona(Finte(), CFG, tmp_path)
    g = {"seduta": d["seduta"], "titoli": [_giudizio(d["candidati"][0]["ticker"], motivo="<script>x</script>",
         catalizzatore={"testo": "y", "link": "javascript:alert(1)"})]}
    h = pagina(d, g, applica_regole(d, g, CFG))
    assert "<script>x" not in h and "javascript:" not in h and "COMPRA" in h
    assert "Oggi nessuna operazione" in pagina(d, {"titoli": []}, applica_regole(d, {"seduta": d["seduta"], "titoli": []}, CFG))


def test_obbligazioni_escluse():
    d = pd.DataFrame({"ticker": ["PFX", "PFXNZ", "GOOG", "GOOGL", "ABCDZ"], "cik": [1, 1, 2, 2, 3]})
    assert list(togli_obbligazioni(d)["ticker"]) == ["PFX", "GOOG", "GOOGL", "ABCDZ"]


def test_bilanci():
    oggi = dt.date(2026, 12, 27)
    q = lambda a, b, v: {"start": a, "end": b, "val": v, "filed": b}
    i = lambda v, b="2026-09-30": {"USD": [{"end": b, "val": v, "filed": b}]}
    f = {"us-gaap": {
        "Revenues": {"units": {"USD": [q("2025-07-01", "2025-09-30", 100), q("2026-07-01", "2026-09-30", 120),
                                       q("2026-01-01", "2026-09-30", 900)]}},
        "StockholdersEquity": {"units": i(200)}, "LongTermDebtNoncurrent": {"units": i(80)},
        "LongTermDebtCurrent": {"units": i(20)}}}
    assert bilanci.crescita_ricavi(f, oggi) == pytest.approx(0.2)
    assert bilanci.debito_equity(f, oggi) == 50
    assert bilanci.crescita_ricavi(f, dt.date(2028, 1, 1)) is None  # dati vecchi
    assert bilanci.crescita_ricavi({}, oggi) is None and bilanci.debito_equity({}, oggi) is None
    assert bilanci.debito_equity({"us-gaap": {"StockholdersEquity": {"units": i(200)}}}, oggi) is None
    assert bilanci.settore_sic("2836") == "Farmaceutico e biotech" and bilanci.settore_sic("") is None


def test_registro_decisioni(tmp_path):
    from breakout.decisioni import registra
    d = scansiona(Finte(), CFG, tmp_path)
    g = {"seduta": d["seduta"], "titoli": [_giudizio(c["ticker"], veto=i == 0) for i, c in enumerate(d["candidati"])]}
    f = tmp_path / "decisioni.csv"
    registra(d, g, CFG, f)
    df = registra(d, g, CFG, f)
    assert len(df) == 4 and list(df["decisione"]).count("SCARTA") == 1


def test_serie_dei_grafici():
    from breakout.grafici import componi
    g = pd.Series(range(1, 1501), index=pd.bdate_range(end="2026-12-28", periods=1500), dtype=float)
    giorni = pd.bdate_range("2026-12-18", "2026-12-24")
    i = pd.concat([pd.Series(1.0, index=pd.date_range(d + pd.Timedelta("9h30min"), periods=78, freq="5min", tz="America/New_York")) for d in giorni])
    r = componi(g, i.tz_convert("UTC"), "2026-12-24")
    assert r["g"][-1][0] == r["s"][-1][0] == r["m"][-1][0] == "2026-12-24"
    assert len(r["i1"]) == 78 and r["i1"][0][0] == "2026-12-24T09:30" and len(r["i5"]) == 26 * 5
    assert 155 <= len(r["s"]) <= 158 and len(r["m"]) >= 68
    assert componi(None, None, "2026-12-24")["g"] == []
    assert componi(None, i.tz_convert("UTC"), "2026-12-28")["i1"] == []  # seduta senza dati infragiornalieri
