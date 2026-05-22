"""Data ingestion module with connectors for various data sources."""

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult
from equity_analyzer.ingestion.nse_connector import NSEConnector
from equity_analyzer.ingestion.bse_connector import BSEConnector
from equity_analyzer.ingestion.yahoo_connector import YahooFinanceConnector
from equity_analyzer.ingestion.screener_connector import ScreenerConnector
from equity_analyzer.ingestion.rbi_connector import RBIConnector
from equity_analyzer.ingestion.moneycontrol_connector import MoneycontrolConnector

__all__ = [
    "BaseConnector",
    "ConnectorResult",
    "NSEConnector",
    "BSEConnector",
    "YahooFinanceConnector",
    "ScreenerConnector",
    "RBIConnector",
    "MoneycontrolConnector",
]
