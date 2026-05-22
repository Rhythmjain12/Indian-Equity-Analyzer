"""
RBI connector for fetching macroeconomic data.

Primary use is fetching the 10-Year Government Security yield
for DCF risk-free rate calculations.
"""

import json
import logging
import re
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class RBIConnector(BaseConnector):
    """
    Connector for RBI (Reserve Bank of India) data.
    
    Provides access to:
    - 10-Year Government Security yield
    - Other macroeconomic indicators
    """
    
    SOURCE_NAME = "rbi"
    BASE_URL = "https://www.rbi.org.in"
    DEFAULT_RATE_LIMIT = 5
    
    # Alternative data sources for G-Sec yields
    YIELD_SOURCES = [
        "https://www.rbi.org.in/scripts/BS_NSDPDisplay.aspx?param=4",  # RBI official
        "https://in.investing.com/rates-bonds/india-10-year-bond-yield",  # Investing.com backup
    ]
    
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Not applicable for RBI - macro data only."""
        return ConnectorResult(
            success=False,
            error="RBI connector is for macro data only, not stock info",
            source_name=self.SOURCE_NAME,
            source_url=self.BASE_URL,
        )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Not applicable for RBI - macro data only."""
        return ConnectorResult(
            success=False,
            error="RBI connector is for macro data only, not financial data",
            source_name=self.SOURCE_NAME,
            source_url=self.BASE_URL,
        )
    
    async def fetch_10y_gsec_yield(self) -> ConnectorResult:
        """
        Fetch the current 10-Year Government Security yield.
        
        This is used as the risk-free rate in DCF calculations.
        """
        start_time = datetime.utcnow()
        
        # Try RBI official source first
        result = await self._fetch_rbi_gsec_yield()
        
        if result.success:
            return result
        
        # Fallback: Try to get from alternative sources
        result = await self._fetch_investing_com_yield()
        
        if result.success:
            return result
        
        # Final fallback: Use default rate from config
        logger.warning("Could not fetch live G-Sec yield, using default")
        settings = self.settings
        default_rate = 7.0  # Default 7% if not in config
        
        return ConnectorResult(
            success=True,
            data={
                "yield_10y": default_rate,
                "source": "default",
                "as_of": datetime.utcnow().isoformat(),
                "note": "Using default rate - live fetch failed",
            },
            source_name=self.SOURCE_NAME,
            source_url=self.BASE_URL,
        )
    
    async def _fetch_rbi_gsec_yield(self) -> ConnectorResult:
        """Try to fetch G-Sec yield from RBI website."""
        url = self.YIELD_SOURCES[0]
        
        result = await self.fetch_with_retry(url)
        
        if not result.success:
            return result
        
        try:
            soup = BeautifulSoup(result.data, "lxml")
            
            # Look for yield data in tables
            tables = soup.select("table")
            
            for table in tables:
                rows = table.select("tr")
                for row in rows:
                    cells = row.select("td")
                    text = row.get_text().lower()
                    
                    # Look for 10-year or 10Y references
                    if "10" in text and ("year" in text or "yr" in text):
                        # Try to extract yield value
                        for cell in cells:
                            cell_text = cell.get_text(strip=True)
                            # Look for percentage values
                            match = re.search(r"(\d+\.?\d*)\s*%?", cell_text)
                            if match:
                                yield_value = float(match.group(1))
                                if 4 <= yield_value <= 15:  # Sanity check
                                    duration_ms = int(
                                        (datetime.utcnow() - datetime.utcnow()).total_seconds() * 1000
                                    )
                                    
                                    raw_result = self.store_raw_data(
                                        ticker=None,
                                        content=result.data,
                                        content_type="html",
                                        metadata={"endpoint": "gsec_yield"},
                                    )
                                    
                                    return ConnectorResult(
                                        success=True,
                                        data={
                                            "yield_10y": yield_value,
                                            "source": "rbi_official",
                                            "as_of": datetime.utcnow().isoformat(),
                                        },
                                        source_name=self.SOURCE_NAME,
                                        source_url=url,
                                        fetch_duration_ms=duration_ms,
                                        raw_file_path=raw_result.get("file_path"),
                                    )
            
            return ConnectorResult(
                success=False,
                error="Could not parse G-Sec yield from RBI page",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
            
        except Exception as e:
            logger.exception("Error parsing RBI G-Sec yield")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
    
    async def _fetch_investing_com_yield(self) -> ConnectorResult:
        """Fallback: fetch from Investing.com."""
        url = self.YIELD_SOURCES[1]
        
        result = await self.fetch_with_retry(url)
        
        if not result.success:
            return result
        
        try:
            soup = BeautifulSoup(result.data, "lxml")
            
            # Look for the yield value on the page
            # Investing.com typically has it in a specific element
            yield_elem = soup.select_one("[data-test='instrument-price-last']")
            
            if yield_elem:
                yield_text = yield_elem.get_text(strip=True)
                match = re.search(r"(\d+\.?\d*)", yield_text)
                
                if match:
                    yield_value = float(match.group(1))
                    
                    if 4 <= yield_value <= 15:  # Sanity check
                        raw_result = self.store_raw_data(
                            ticker=None,
                            content=result.data,
                            content_type="html",
                            metadata={"endpoint": "investing_com_yield"},
                        )
                        
                        return ConnectorResult(
                            success=True,
                            data={
                                "yield_10y": yield_value,
                                "source": "investing_com",
                                "as_of": datetime.utcnow().isoformat(),
                            },
                            source_name=self.SOURCE_NAME,
                            source_url=url,
                            raw_file_path=raw_result.get("file_path"),
                        )
            
            # Alternative parsing
            for elem in soup.select("[class*='last'], [class*='price']"):
                text = elem.get_text(strip=True)
                match = re.search(r"^(\d+\.?\d*)$", text)
                if match:
                    value = float(match.group(1))
                    if 4 <= value <= 15:
                        return ConnectorResult(
                            success=True,
                            data={
                                "yield_10y": value,
                                "source": "investing_com",
                                "as_of": datetime.utcnow().isoformat(),
                            },
                            source_name=self.SOURCE_NAME,
                            source_url=url,
                        )
            
            return ConnectorResult(
                success=False,
                error="Could not parse yield from Investing.com",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
            
        except Exception as e:
            logger.exception("Error parsing Investing.com yield")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
    
    async def fetch_repo_rate(self) -> ConnectorResult:
        """Fetch the current RBI repo rate."""
        url = "https://www.rbi.org.in/scripts/BS_ViewBulletin.aspx"
        
        result = await self.fetch_with_retry(url)
        
        if not result.success:
            # Return default
            return ConnectorResult(
                success=True,
                data={
                    "repo_rate": 6.50,  # Default
                    "source": "default",
                    "as_of": datetime.utcnow().isoformat(),
                },
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
        
        # Try to parse repo rate from page
        try:
            soup = BeautifulSoup(result.data, "lxml")
            
            # Look for repo rate mentions
            text = soup.get_text()
            match = re.search(r"repo\s*rate[^\d]*(\d+\.?\d*)\s*%", text, re.IGNORECASE)
            
            if match:
                repo_rate = float(match.group(1))
                
                if 3 <= repo_rate <= 15:
                    return ConnectorResult(
                        success=True,
                        data={
                            "repo_rate": repo_rate,
                            "source": "rbi_official",
                            "as_of": datetime.utcnow().isoformat(),
                        },
                        source_name=self.SOURCE_NAME,
                        source_url=url,
                    )
            
            # Return default if parsing fails
            return ConnectorResult(
                success=True,
                data={
                    "repo_rate": 6.50,
                    "source": "default",
                    "as_of": datetime.utcnow().isoformat(),
                },
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
            
        except Exception as e:
            logger.warning(f"Error parsing repo rate: {e}")
            return ConnectorResult(
                success=True,
                data={
                    "repo_rate": 6.50,
                    "source": "default",
                    "as_of": datetime.utcnow().isoformat(),
                },
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
