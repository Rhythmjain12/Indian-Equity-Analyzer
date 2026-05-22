"""
NSE India connector for fetching stock data from the National Stock Exchange.

Handles NSE's session-based authentication and provides access to:
- Stock quotes and OHLCV
- Corporate announcements
- Shareholding patterns
- Promoter pledge data
"""

import json
import logging
import re
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class NSEConnector(BaseConnector):
    """
    Connector for NSE India data.
    
    NSE requires proper session handling with specific headers and cookies.
    """
    
    SOURCE_NAME = "nse"
    BASE_URL = "https://www.nseindia.com"
    DEFAULT_RATE_LIMIT = 10
    
    API_ENDPOINTS = {
        "quote": "/api/quote-equity",
        "trade_info": "/api/quote-equity?section=trade_info",
        "chart_data": "/api/chart-databyindex",
        "corporate_info": "/api/quote-equity?section=corp_info",
        "financials": "/api/quote-equity?section=financials",
        "shareholding": "/api/quote-equity?section=securityShareholdingPattren",
        "historical": "/api/historical/cm/equity",
    }
    
    async def _init_session(self) -> None:
        """Initialize session with NSE to get cookies."""
        client = await self.get_client()
        
        # First hit the main page to get session cookies
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }
        
        try:
            response = await client.get(self.BASE_URL, headers=headers)
            logger.debug(f"NSE session init: status={response.status_code}")
        except Exception as e:
            logger.warning(f"Failed to initialize NSE session: {e}")
    
    async def _fetch_nse_api(self, endpoint: str, params: dict | None = None) -> ConnectorResult:
        """Fetch from NSE API with proper headers."""
        url = f"{self.BASE_URL}{endpoint}"
        
        if params:
            url += "&" if "?" in url else "?"
            url += "&".join(f"{k}={v}" for k, v in params.items())
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{self.BASE_URL}/get-quotes/equity?symbol=RELIANCE",
        }
        
        result = await self.fetch_with_retry(url, headers=headers)
        
        if result.success and result.data:
            try:
                result.data = json.loads(result.data)
            except json.JSONDecodeError:
                result.success = False
                result.error = "Invalid JSON response"
        
        return result
    
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Fetch stock quote and basic info from NSE."""
        start_time = datetime.utcnow()
        
        # Initialize session if needed
        await self._init_session()
        
        endpoint = f"{self.API_ENDPOINTS['quote']}?symbol={ticker}"
        result = await self._fetch_nse_api(endpoint)
        
        if not result.success:
            return result
        
        try:
            data = result.data
            
            # Extract key information
            price_info = data.get("priceInfo", {})
            info = data.get("info", {})
            metadata = data.get("metadata", {})
            security_info = data.get("securityInfo", {})
            
            stock_info = {
                "ticker": ticker,
                "company_name": info.get("companyName"),
                "isin": metadata.get("isin"),
                "series": metadata.get("series"),
                "industry": metadata.get("industry"),
                "sector": metadata.get("sector"),
                "current_price": price_info.get("lastPrice"),
                "previous_close": price_info.get("previousClose"),
                "open": price_info.get("open"),
                "day_high": price_info.get("intraDayHighLow", {}).get("max"),
                "day_low": price_info.get("intraDayHighLow", {}).get("min"),
                "52_week_high": price_info.get("weekHighLow", {}).get("max"),
                "52_week_low": price_info.get("weekHighLow", {}).get("min"),
                "change": price_info.get("change"),
                "pct_change": price_info.get("pChange"),
                "volume": price_info.get("totalTradedVolume"),
                "value": price_info.get("totalTradedValue"),
                "face_value": security_info.get("faceValue"),
                "issued_size": security_info.get("issuedSize"),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=data,
                content_type="json",
                metadata={"endpoint": "quote"},
            )
            
            return ConnectorResult(
                success=True,
                data=stock_info,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/get-quotes/equity?symbol={ticker}",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error parsing NSE stock info for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/get-quotes/equity?symbol={ticker}",
            )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch financial data from NSE."""
        await self._init_session()
        
        endpoint = f"{self.API_ENDPOINTS['financials']}&symbol={ticker}"
        result = await self._fetch_nse_api(endpoint)
        
        if result.success and result.data:
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="json",
                metadata={"endpoint": "financials"},
            )
            result.raw_file_path = raw_result.get("file_path")
            result.content_hash = raw_result.get("content_hash")
        
        return result
    
    async def fetch_shareholding(self, ticker: str) -> ConnectorResult:
        """Fetch shareholding pattern including promoter holding and pledge."""
        start_time = datetime.utcnow()
        
        await self._init_session()
        
        endpoint = f"{self.API_ENDPOINTS['shareholding']}&symbol={ticker}"
        result = await self._fetch_nse_api(endpoint)
        
        if not result.success:
            return result
        
        try:
            data = result.data
            shareholding_data = data.get("securityShareholdingPattren", [])
            
            shareholding = {
                "ticker": ticker,
                "patterns": [],
            }
            
            for pattern in shareholding_data:
                entry = {
                    "period": pattern.get("period"),
                    "promoter_holding": pattern.get("promoterAndPromoterGroup"),
                    "public_holding": pattern.get("public"),
                    "employee_trusts": pattern.get("employeeTrusts"),
                    "total": pattern.get("total"),
                }
                shareholding["patterns"].append(entry)
            
            # Get latest promoter data
            if shareholding["patterns"]:
                latest = shareholding["patterns"][0]
                shareholding["latest_promoter_holding"] = latest.get("promoter_holding")
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=data,
                content_type="json",
                metadata={"endpoint": "shareholding"},
            )
            
            return ConnectorResult(
                success=True,
                data=shareholding,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/get-quotes/equity?symbol={ticker}",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error parsing shareholding for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/get-quotes/equity?symbol={ticker}",
            )
    
    async def fetch_corporate_info(self, ticker: str) -> ConnectorResult:
        """Fetch corporate information including pledge data."""
        await self._init_session()
        
        endpoint = f"{self.API_ENDPOINTS['corporate_info']}&symbol={ticker}"
        result = await self._fetch_nse_api(endpoint)
        
        if result.success and result.data:
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="json",
                metadata={"endpoint": "corporate_info"},
            )
            result.raw_file_path = raw_result.get("file_path")
            result.content_hash = raw_result.get("content_hash")
        
        return result
    
    async def fetch_trade_info(self, ticker: str) -> ConnectorResult:
        """Fetch trading information."""
        await self._init_session()
        
        endpoint = f"{self.API_ENDPOINTS['trade_info']}&symbol={ticker}"
        result = await self._fetch_nse_api(endpoint)
        
        if result.success and result.data:
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="json",
                metadata={"endpoint": "trade_info"},
            )
            result.raw_file_path = raw_result.get("file_path")
            result.content_hash = raw_result.get("content_hash")
        
        return result
