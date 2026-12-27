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

NY = ZoneInfo("America/New_York")
TICKER = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$")
COLONNE = ["Open", "High", "Low", "Close", "Volume"]


def ticker_ordinario(t: str) -> bool:
    """Esclude warrant, unit e right, che non sono azioni ordinarie."""
    return bool(TICKER.match(t)) and not (len(t) == 5 and t[-1] in "WUR")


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
        return df[["ticker", "name", "cik"]].reset_index(drop=True)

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

    def fondamentali(self, t: str) -> dict:
        import yfinance as yf
        titolo, info, date = yf.Ticker(t), {}, []
        try:
            info = titolo.info or {}
        except Exception:
            pass
        try:
            date = (titolo.calendar or {}).get("Earnings Date") or []
        except Exception:
            pass
        oggi = dt.datetime.now(NY).date()
        future = sorted(d for d in (pd.Timestamp(x).date() for x in date) if d >= oggi)
        time.sleep(0.4)
        return {
            "crescita_ricavi": numero(info.get("revenueGrowth")),
            "debito_equity": numero(info.get("debtToEquity")),
            "settore": info.get("sector"),
            "trimestrale": future[0].isoformat() if future else None,
        }

    def comunicazioni(self, cik: int, giorni: int = 7) -> list[dict] | None:
        """8-K e 6-K recenti: indizi per il catalizzatore. None se la SEC non risponde."""
        try:
            r = self._sec(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")["filings"]["recent"]
        except Exception:
            return None
        limite = (dt.date.today() - dt.timedelta(days=giorni)).isoformat()
        return [{"modulo": f, "data": d,
                 "link": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{doc}"}
                for f, d, a, doc in zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"])
                if f in ("8-K", "6-K") and d >= limite][:5]
