"""
Data fetcher that coordinates all data sources.
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

from equity_analyzer.config import get_settings
from equity_analyzer.ingestion import (
    YahooFinanceConnector,
    NSEConnector,
    BSEConnector,
    ScreenerConnector,
    RBIConnector,
    MoneycontrolConnector,
)
from equity_analyzer.storage.raw_store import RawDataStore


logger = logging.getLogger(__name__)


class DataFetcher:
    """
    Coordinates data fetching from all sources.
    
    Handles:
    - Source prioritization
    - Fallback strategies
    - Data merging
    - Provenance tracking
    """
    
    def __init__(self):
        self.settings = get_settings()
        self.raw_store = RawDataStore()
        
        # Initialize connectors
        self.yahoo = YahooFinanceConnector()
        self.nse = NSEConnector()
        self.bse = BSEConnector()
        self.screener = ScreenerConnector()
        self.rbi = RBIConnector()
        self.moneycontrol = MoneycontrolConnector()
    
    async def fetch_all_data(
        self,
        ticker: str,
        include_historical: bool = True,
        price_period: str = "5y",
    ) -> dict[str, Any]:
        """
        Fetch all available data for a stock from all sources.
        
        Args:
            ticker: Stock ticker symbol
            include_historical: Whether to fetch historical prices
            price_period: Period for historical prices
        
        Returns:
            Merged data from all sources with provenance
        """
        start_time = datetime.utcnow()
        
        result = {
            "ticker": ticker,
            "fetch_started": start_time.isoformat() + "Z",
            "data": {},
            "sources": {},
            "errors": [],
            "raw_fetch_ids": [],
        }
        
        # Fetch from multiple sources concurrently
        tasks = [
            self._fetch_primary_sources(ticker),
            self._fetch_secondary_sources(ticker),
        ]
        
        if include_historical:
            tasks.append(self._fetch_historical_prices(ticker, price_period))
        
        gathered = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Merge results
        for fetch_result in gathered:
            if isinstance(fetch_result, Exception):
                result["errors"].append(str(fetch_result))
                continue
            
            if isinstance(fetch_result, dict):
                # Merge data
                self._merge_data(result["data"], fetch_result.get("data", {}))
                
                # Track sources
                result["sources"].update(fetch_result.get("sources", {}))
                
                # Track errors
                result["errors"].extend(fetch_result.get("errors", []))
                
                # Track raw fetch IDs
                result["raw_fetch_ids"].extend(fetch_result.get("raw_fetch_ids", []))
        
        # Fetch peer data if we have sector info
        if result["data"].get("sector") or result["data"].get("industry"):
            peers_result = await self._fetch_peer_data(ticker, result["data"])
            result["data"]["peers"] = peers_result.get("peers", [])
        
        result["fetch_completed"] = datetime.utcnow().isoformat() + "Z"
        result["fetch_duration_ms"] = int(
            (datetime.utcnow() - start_time).total_seconds() * 1000
        )
        
        return result
    
    async def _fetch_primary_sources(
        self,
        ticker: str,
    ) -> dict[str, Any]:
        """Fetch from primary sources (Yahoo, Screener)."""
        result = {
            "data": {},
            "sources": {},
            "errors": [],
            "raw_fetch_ids": [],
        }
        
        # Yahoo Finance - stock info
        try:
            yahoo_info = await self.yahoo.fetch_stock_info(ticker)
            if yahoo_info.success:
                self._merge_data(result["data"], yahoo_info.data)
                result["sources"]["yahoo_finance"] = {
                    "success": True,
                    "url": yahoo_info.source_url,
                    "fetched_at": yahoo_info.fetched_at.isoformat(),
                }
                if yahoo_info.raw_file_path:
                    result["raw_fetch_ids"].append(yahoo_info.raw_file_path)
            
            # Yahoo Finance - Financial Statements (Income, BS, CF)
            yahoo_financials = await self.yahoo.fetch_financial_data(ticker)
            if yahoo_financials.success:
                self._merge_data(result["data"], yahoo_financials.data)
                if yahoo_financials.raw_file_path:
                    result["raw_fetch_ids"].append(yahoo_financials.raw_file_path)

            if not yahoo_info.success and not yahoo_financials.success:
                result["errors"].append(f"Yahoo: {yahoo_info.error}")
                result["sources"]["yahoo_finance"] = {"success": False, "error": yahoo_info.error}
                
        except Exception as e:
            result["errors"].append(f"Yahoo exception: {str(e)}")
        
        # Screener.in - comprehensive financials
        try:
            screener_info = await self.screener.fetch_stock_info(ticker)
            if screener_info.success:
                self._merge_data(result["data"], screener_info.data)
                result["sources"]["screener"] = {
                    "success": True,
                    "url": screener_info.source_url,
                    "fetched_at": screener_info.fetched_at.isoformat(),
                }
                if screener_info.raw_file_path:
                    result["raw_fetch_ids"].append(screener_info.raw_file_path)
            else:
                result["errors"].append(f"Screener: {screener_info.error}")
                result["sources"]["screener"] = {"success": False, "error": screener_info.error}
        except Exception as e:
            result["errors"].append(f"Screener exception: {str(e)}")
        
        return result
    
    async def _fetch_secondary_sources(
        self,
        ticker: str,
    ) -> dict[str, Any]:
        """Fetch from secondary sources (NSE, Moneycontrol)."""
        result = {
            "data": {},
            "sources": {},
            "errors": [],
            "raw_fetch_ids": [],
        }
        
        # NSE - shareholding and trade info
        try:
            nse_info = await self.nse.fetch_stock_info(ticker)
            if nse_info.success:
                self._merge_data(result["data"], nse_info.data)
                result["sources"]["nse"] = {
                    "success": True,
                    "url": nse_info.source_url,
                    "fetched_at": nse_info.fetched_at.isoformat(),
                }
            
            # Fetch shareholding separately
            shareholding = await self.nse.fetch_shareholding(ticker)
            if shareholding.success:
                self._merge_data(result["data"], shareholding.data)
            
        except Exception as e:
            result["errors"].append(f"NSE exception: {str(e)}")
        
        return result
    
    async def _fetch_historical_prices(
        self,
        ticker: str,
        period: str = "5y",
    ) -> dict[str, Any]:
        """Fetch historical price data."""
        result = {
            "data": {},
            "sources": {},
            "errors": [],
            "raw_fetch_ids": [],
        }
        
        try:
            prices = await self.yahoo.fetch_historical_prices(
                ticker, period=period, interval="1d"
            )
            
            if prices.success:
                result["data"]["historical_prices"] = prices.data
                result["sources"]["yahoo_prices"] = {
                    "success": True,
                    "url": prices.source_url,
                    "num_records": prices.data.get("num_records", 0),
                }
                if prices.raw_file_path:
                    result["raw_fetch_ids"].append(prices.raw_file_path)
            else:
                result["errors"].append(f"Yahoo prices: {prices.error}")
        
        except Exception as e:
            result["errors"].append(f"Historical prices exception: {str(e)}")
        
        return result
    
    async def _fetch_peer_data(
        self,
        ticker: str,
        stock_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Fetch peer company data from Screener."""
        result = {"peers": []}
        
        try:
            peers_result = await self.screener.get_peers(ticker)
            
            if peers_result.success and peers_result.data:
                # Get basic data for each peer
                peer_list = []
                for peer in peers_result.data[:10]:  # Limit to 10 peers
                    peer_ticker = peer.get("ticker")
                    if peer_ticker:
                        # Just store basic info, don't fetch full data for each
                        peer_list.append({
                            "ticker": peer_ticker,
                            "name": peer.get("name"),
                        })
                
                result["peers"] = peer_list
        
        except Exception as e:
            logger.warning(f"Error fetching peers for {ticker}: {e}")
        
        return result
    
    async def fetch_risk_free_rate(self) -> float:
        """Fetch the current risk-free rate (10Y G-Sec)."""
        try:
            result = await self.rbi.fetch_10y_gsec_yield()
            
            if result.success and result.data:
                return result.data.get("yield_10y", 7.0)
        
        except Exception as e:
            logger.warning(f"Error fetching risk-free rate: {e}")
        
        return 7.0  # Default
    
    def _merge_data(
        self,
        target: dict[str, Any],
        source: dict[str, Any],
    ) -> None:
        """Merge source data into target, preferring non-None values."""
        for key, value in source.items():
            if key.startswith("_"):
                continue  # Skip internal keys
            
            if value is not None and value != "":
                if key not in target or target[key] is None:
                    target[key] = value
    
    async def close_all(self) -> None:
        """Close all connectors."""
        await self.yahoo.close()
        await self.nse.close()
        await self.bse.close()
        await self.screener.close()
        await self.rbi.close()
        await self.moneycontrol.close()
