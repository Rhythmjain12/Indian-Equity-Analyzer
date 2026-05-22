"""
BSE India connector for fetching stock data from the Bombay Stock Exchange.
"""

import json
import logging
from datetime import datetime
from typing import Any

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class BSEConnector(BaseConnector):
    """
    Connector for BSE India data.
    
    Provides access to:
    - Stock quotes
    - Corporate announcements
    - Financial results
    """
    
    SOURCE_NAME = "bse"
    BASE_URL = "https://api.bseindia.com"
    DEFAULT_RATE_LIMIT = 10
    
    API_ENDPOINTS = {
        "quote": "/BseIndiaRest/api/StockTrading/getstocktradeinfo",
        "stock_reach": "/BseIndiaRest/api/Sensex/getSensexData",
        "company_search": "/BseIndiaRest/api/AdvancedSearch/SearchByCompanyName",
    }
    
    async def _fetch_bse_api(self, endpoint: str, params: dict | None = None) -> ConnectorResult:
        """Fetch from BSE API."""
        url = f"{self.BASE_URL}{endpoint}"
        
        if params:
            url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.bseindia.com/",
            "Origin": "https://www.bseindia.com",
        }
        
        result = await self.fetch_with_retry(url, headers=headers)
        
        if result.success and result.data:
            try:
                result.data = json.loads(result.data)
            except json.JSONDecodeError:
                # BSE sometimes returns plain text or malformed JSON
                logger.warning(f"BSE returned non-JSON response for {url}")
        
        return result
    
    async def fetch_stock_info(self, ticker: str, bse_code: str | None = None) -> ConnectorResult:
        """
        Fetch stock information from BSE.
        
        Args:
            ticker: Stock ticker symbol
            bse_code: BSE scrip code (optional, will search if not provided)
        """
        start_time = datetime.utcnow()
        
        # If BSE code not provided, try to search for it
        if not bse_code:
            search_result = await self.search_company(ticker)
            if search_result.success and search_result.data:
                # Take first match
                companies = search_result.data
                if companies:
                    bse_code = companies[0].get("scrip_cd")
        
        if not bse_code:
            return ConnectorResult(
                success=False,
                error=f"Could not find BSE code for {ticker}",
                source_name=self.SOURCE_NAME,
                source_url=self.BASE_URL,
            )
        
        endpoint = f"{self.API_ENDPOINTS['quote']}?scripcode={bse_code}"
        result = await self._fetch_bse_api(endpoint)
        
        if not result.success:
            return result
        
        try:
            data = result.data
            
            # Handle case where data is a table structure
            if isinstance(data, dict) and "Table" in data:
                table_data = data["Table"][0] if data["Table"] else {}
            else:
                table_data = data if isinstance(data, dict) else {}
            
            stock_info = {
                "ticker": ticker,
                "bse_code": bse_code,
                "company_name": table_data.get("SLONGNAME") or table_data.get("companyName"),
                "current_price": table_data.get("OPEN") or table_data.get("LastTradedPrice"),
                "previous_close": table_data.get("PREVCLOSE"),
                "open": table_data.get("OPEN"),
                "day_high": table_data.get("DAYHIGH") or table_data.get("HIGH"),
                "day_low": table_data.get("DAYLOW") or table_data.get("LOW"),
                "52_week_high": table_data.get("YEARHIGH") or table_data.get("52_wk_high"),
                "52_week_low": table_data.get("YEARLOW") or table_data.get("52_wk_low"),
                "volume": table_data.get("TOTTRDQTY") or table_data.get("VOLUME"),
                "market_cap": table_data.get("mktcap"),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=data,
                content_type="json",
                metadata={"endpoint": "quote", "bse_code": bse_code},
            )
            
            return ConnectorResult(
                success=True,
                data=stock_info,
                source_name=self.SOURCE_NAME,
                source_url=f"https://www.bseindia.com/stock-share-price/{ticker}/{bse_code}/",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error parsing BSE stock info for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=self.BASE_URL,
            )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch financial data from BSE (limited compared to other sources)."""
        # BSE's public API has limited financial data
        # Return a placeholder - most financial data should come from Screener.in
        return ConnectorResult(
            success=False,
            error="BSE financial data should be fetched from Screener.in",
            source_name=self.SOURCE_NAME,
            source_url=self.BASE_URL,
        )
    
    async def search_company(self, query: str) -> ConnectorResult:
        """Search for a company by name or ticker."""
        endpoint = f"{self.API_ENDPOINTS['company_search']}/{query}"
        result = await self._fetch_bse_api(endpoint)
        
        if result.success and result.data:
            try:
                # Parse search results
                companies = []
                for item in result.data if isinstance(result.data, list) else []:
                    companies.append({
                        "scrip_cd": item.get("scrip_cd"),
                        "short_name": item.get("short_name"),
                        "long_name": item.get("long_name"),
                        "scrip_id": item.get("scrip_id"),
                    })
                result.data = companies
            except Exception as e:
                logger.warning(f"Error parsing BSE search results: {e}")
        
        return result
