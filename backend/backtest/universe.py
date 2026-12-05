"""
Nifty 500 Constituent Universe Loader.

Reads from OFFICIAL_FEED_DIR/ind_nifty500list.csv if present, otherwise uses the
bundled official NSE Nifty 500 CSV (backend/backtest/data/ind_nifty500list.csv).
"""
import csv
import os
from pathlib import Path
from typing import Dict, List, Optional


DEFAULT_NIFTY500_CSV = Path(__file__).resolve().parent / "data" / "ind_nifty500list.csv"


def load_nifty500_constituents(
    csv_path: Optional[Path] = None,
    max_symbols: Optional[int] = None,
) -> List[Dict[str, str]]:
    """Return list of constituent dicts with symbol, yf_symbol, company_name, industry, isin."""
    if csv_path is None:
        env_dir = os.getenv("OFFICIAL_FEED_DIR", "").strip()
        env_csv = Path(env_dir) / "ind_nifty500list.csv" if env_dir else None
        path = env_csv if (env_csv and env_csv.exists()) else DEFAULT_NIFTY500_CSV
    else:
        path = csv_path

    if not path.exists():
        raise FileNotFoundError(f"Nifty 500 constituent CSV not found at {path}")

    constituents: List[Dict[str, str]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            sym = (row.get("Symbol") or row.get("SYMBOL") or "").strip().upper()
            series = (row.get("Series") or row.get("SERIES") or "EQ").strip().upper()
            if not sym or series != "EQ":
                continue
            constituents.append(
                {
                    "symbol": sym,
                    "yf_symbol": f"{sym}.NS",
                    "company_name": (row.get("Company Name") or "").strip(),
                    "industry": (row.get("Industry") or "").strip(),
                    "isin": (row.get("ISIN Code") or "").strip(),
                }
            )
            if max_symbols is not None and len(constituents) >= max_symbols:
                break

    return constituents


def load_nifty500_yf_symbols(max_symbols: Optional[int] = None) -> List[str]:
    return [c["yf_symbol"] for c in load_nifty500_constituents(max_symbols=max_symbols)]
