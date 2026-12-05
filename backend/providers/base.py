"""
Provider Interfaces & Per-Field Snapshot Metadata.

Defines abstract interfaces:
- PriceProvider
- FundamentalsProvider
- DerivativesProvider
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import pandas as pd


@dataclass
class FieldSnapshot:
    """Single field value paired with provenance and 'data as of' timestamp."""

    value: Any
    as_of: Optional[str] = None
    source: str = "unavailable"
    status: str = "unavailable"  # ok | unavailable | unconfigured | restricted | error
    cached: bool = False
    note: Optional[str] = None

    def to_metadata_dict(self) -> Dict[str, Any]:
        return {
            "as_of": self.as_of,
            "source": self.source,
            "status": self.status,
            "cached": self.cached,
            "note": self.note,
        }


@dataclass
class PriceSeriesResult:
    df: pd.DataFrame
    symbol: str
    as_of: Optional[str]
    source: str
    cached: bool = False
    status: str = "ok"


@dataclass
class FundamentalsResult:
    company_name: Optional[str] = None
    sector: Optional[str] = None
    fields: Dict[str, FieldSnapshot] = field(default_factory=dict)
    source_notes: List[str] = field(default_factory=list)


@dataclass
class DerivativesResult:
    fields: Dict[str, FieldSnapshot] = field(default_factory=dict)
    source_notes: List[str] = field(default_factory=list)


class PriceProvider(ABC):
    """Abstract interface for historical & latest OHLCV market prices."""

    provider_name: str = "abstract_price"

    @abstractmethod
    def fetch_ohlcv(
        self, ticker: str, period: str = "1y", interval: str = "1d"
    ) -> PriceSeriesResult:
        raise NotImplementedError


class FundamentalsProvider(ABC):
    """Abstract interface for valuation, balance-sheet, and shareholding metrics."""

    provider_name: str = "abstract_fundamentals"

    @abstractmethod
    def fetch_fundamentals(self, symbol: str) -> FundamentalsResult:
        raise NotImplementedError


class DerivativesProvider(ABC):
    """Abstract interface for derivatives (PCR), delivery %, and volatility (India VIX)."""

    provider_name: str = "abstract_derivatives"

    @abstractmethod
    def fetch_derivatives_and_flows(self, symbol: str) -> DerivativesResult:
        raise NotImplementedError
