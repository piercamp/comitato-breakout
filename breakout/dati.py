"""Fonti pubbliche gratuite. Un dato mancante resta None: non viene mai inventato."""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from . import bilanci, grafici

NY = ZoneInfo("America/New_York")
TICKER = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$")
COLONNE = ["Open", "High", "Low", "Close", "Volume"]


def ticker_ordinario(t: str) -> bool:
    """Esclude warrant, unit e right, che non sono azioni ordinarie."""
    return bool(TICKER.match(t)) and not (len(t) == 5 and t[-1] in "WUR")


def togli_obbligazioni(df: pd.DataFrame) -> pd.DataFrame:
    """Sul Nasdaq la quinta lettera G H I M N O P Z indica obbligazioni e privilegiate.
    Si scartano solo se la stessa società ha anche un'azione con sigla più corta."""
    corte = set(df.loc[df["ticker"].str.len() < 5, "cik"])
    via = (df["ticker"].str.len() == 5) & df["ticker"].str[-1].isin(list("GHIMNOPZ")) & ~df["ticker"].str.contains("-") & df["cik"].isin(corte)
    return df[~via]


def solo_sedute_chiuse(df: pd.DataFrame, adesso: dt.datetime) -> pd.DataFrame:
    """Scarta la barra di oggi se a New York non sono ancora le 16:15."""
    ny = adesso.astimezone(NY)
    if len(df) and df.index[-1].date() == ny.date() and ny.time() < dt.time(16, 15):
        return df.iloc[:-1]
    return df


def numero(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


class FontiReali:
    def __init__(self):
        contatto = os.environ.get("SEC_USER_AGENT", "").strip()
        if not contatto:
            raise SystemExit("Manca il secret SEC_USER_AGENT (nome ed email richiesti dalla SEC). Vedi README.")
        self.s = requests.Session()
        self.s.headers["User-Agent"] = contatto
        self._cache: dict = {}

    def _sec(self, url: str) -> dict:
        time.sleep(0.15)  # la SEC ammette al massimo 10 richieste al secondo
        r = self.s.get(url, timeout=30)
        r.raise_for_status()
        return r.json()

    def universo(self, borse: list[str]) -> pd.DataFrame:
        j = self._sec("https://www.sec.gov/files/company_tickers_exchange.json")
        df = pd.DataFrame(j["data"], columns=j["fields"])
        df = df[df["exchange"].isin(borse)].copy()
        df["ticker"] = df["ticker"].str.upper().str.replace(".", "-", regex=False)
        df = df[df["ticker"].map(ticker_ordinario)].drop_duplicates("ticker")
        return togli_obbligazioni(df)[["ticker", "name", "cik"]].reset_index(drop=True)

    def prezzi(self, tickers: list[str], blocco: int = 200) -> dict[str, pd.DataFrame]:
        out = self._scarica(tickers, blocco)
        mancanti = [t for t in tickers if t not in out]
        if mancanti:
            time.sleep(20)
            out.update(self._scarica(mancanti, 100))
        return out

    def _scarica(self, tickers: list[str], blocco: int) -> dict[str, pd.DataFrame]:
        import yfinance as yf
        out, adesso = {}, dt.datetime.now(dt.timezone.utc)
        for i in range(0, len(tickers), blocco):
            parte = tickers[i:i + blocco]
            try:
                dati = yf.download(parte, period="14mo", interval="1d", auto_adjust=True,
                                   group_by="ticker", threads=True, progress=False)
            except Exception as e:
                print(f"Blocco prezzi {i} non scaricato: {type(e).__name__}")
                continue
            for t in parte:
                try:
                    df = solo_sedute_chiuse(dati[t][COLONNE].dropna(), adesso)
                except KeyError:
                    continue
                if len(df):
                    out[t] = df
            time.sleep(1)
        return out

    def grafici(self, tickers: list[str], seduta: str) -> dict[str, dict]:
        import yfinance as yf
        if not tickers:
            return {}

        def scarica(**k):
            try:
                return yf.download(tickers, group_by="ticker", auto_adjust=True, progress=False, **k)
            except Exception as e:
                print(f"Storico grafici non scaricato: {type(e).__name__}")
                return None

        def serie(dati, t):
            try:
                return dati[t]["Close"]
            except (KeyError, TypeError):
                return None

        lungo, breve = scarica(period="max", interval="1d"), scarica(period="5d", interval="5m")
        return {t: grafici.componi(serie(lungo, t), serie(breve, t), seduta) for t in tickers}

    def _societa(self, cik: int) -> dict | None:
        if cik not in self._cache:
            try:
                self._cache[cik] = self._sec(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
            except Exception:
                self._cache[cik] = None
        return self._cache[cik]

    def _yahoo(self, t: str) -> tuple[str | None, str | None]:
        """Settore e prossima trimestrale; None se Yahoo rifiuta la richiesta."""
        import yfinance as yf
        titolo, settore, date = yf.Ticker(t), None, []
        try:
            settore = (titolo.info or {}).get("sector")
        except Exception:
            pass
        try:
            date = (titolo.calendar or {}).get("Earnings Date") or []
        except Exception:
            pass
        oggi = dt.datetime.now(NY).date()
        future = sorted(d for d in (pd.Timestamp(x).date() for x in date) if d >= oggi)
        time.sleep(0.4)
        return settore, future[0].isoformat() if future else None

    def fondamentali(self, t: str, cik: int) -> dict:
        try:
            facts = self._sec(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json")["facts"]
        except Exception:
            facts = {}
        oggi = dt.datetime.now(NY).date()
        settore, trimestrale = self._yahoo(t)
        return {
            "crescita_ricavi": numero(bilanci.crescita_ricavi(facts, oggi)),
            "debito_equity": numero(bilanci.debito_equity(facts, oggi)),
            "settore": settore or bilanci.settore_sic((self._societa(cik) or {}).get("sic")),
            "trimestrale": trimestrale,
        }

    def comunicazioni(self, cik: int, giorni: int = 7) -> list[dict] | None:
        """8-K e 6-K recenti: indizi per il catalizzatore. None se la SEC non risponde."""
        societa = self._societa(cik)
        if societa is None:
            return None
        r = societa["filings"]["recent"]
        limite = (dt.date.today() - dt.timedelta(days=giorni)).isoformat()
        return [{"modulo": f, "data": d,
                 "link": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{doc}"}
                for f, d, a, doc in zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"])
                if f in ("8-K", "6-K") and d >= limite][:5]
