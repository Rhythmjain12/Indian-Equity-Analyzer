"""
Screener.in connector for fetching comprehensive financial data.

Screener.in is a primary source for:
- Historical financial statements (5-10 years)
- Key financial ratios
- Industry classification
- Peer identification
"""

import json
import logging
import re
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class ScreenerConnector(BaseConnector):
    """
    Connector for Screener.in data.
    
    Provides comprehensive financial data including:
    - Multi-year financial statements
    - Key ratios
    - Industry/sector classification
    - Peer companies
    """
    
    SOURCE_NAME = "screener"
    BASE_URL = "https://www.screener.in"
    DEFAULT_RATE_LIMIT = 30
    
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Fetch company page from Screener.in."""
        url = f"{self.BASE_URL}/company/{ticker}/"
        result = await self.fetch_with_retry(url)
        
        if not result.success:
            # Try consolidated version
            url = f"{self.BASE_URL}/company/{ticker}/consolidated/"
            result = await self.fetch_with_retry(url)
        
        if not result.success:
            return result
        
        try:
            start_time = datetime.utcnow()
            data = self._parse_company_page(result.data, ticker)
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw HTML
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="html",
                metadata={"endpoint": "company_page"},
            )
            
            return ConnectorResult(
                success=True,
                data=data,
                source_name=self.SOURCE_NAME,
                source_url=url,
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error parsing Screener page for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch detailed financials from Screener.in."""
        # First get the main company page
        info_result = await self.fetch_stock_info(ticker)
        
        if not info_result.success:
            return info_result
        
        # The financial data is included in the main page parse
        return info_result
    
    def _parse_company_page(self, html: str, ticker: str) -> dict[str, Any]:
        """Parse Screener.in company page HTML."""
        soup = BeautifulSoup(html, "lxml")
        
        data = {
            "ticker": ticker,
            "company_name": None,
            "sector": None,
            "industry": None,
            "market_cap": None,
            "current_price": None,
            "book_value": None,
            "pe_ratio": None,
            "pb_ratio": None,
            "dividend_yield": None,
            "roce": None,
            "roe": None,
            "face_value": None,
            "ratios": {},
            "quarterly_results": [],
            "annual_results": [],
            "balance_sheet": [],
            "cash_flow": [],
            "peers": [],
            "shareholding": {},
        }
        
        # Parse company name
        name_elem = soup.select_one("h1.margin-0")
        if name_elem:
            data["company_name"] = name_elem.get_text(strip=True)
        
        # Parse top ratios
        ratios_list = soup.select("#top-ratios li")
        for li in ratios_list:
            name_elem = li.select_one(".name")
            value_elem = li.select_one(".value, .number")
            
            if name_elem and value_elem:
                name = name_elem.get_text(strip=True).lower().replace(" ", "_")
                value = self._parse_number(value_elem.get_text(strip=True))
                data["ratios"][name] = value
                
                # Map known fields
                if "market_cap" in name:
                    data["market_cap"] = value
                elif "current_price" in name or name == "price":
                    data["current_price"] = value
                elif "book_value" in name:
                    data["book_value"] = value
                elif name == "stock_p/e" or name == "pe":
                    data["pe_ratio"] = value
                elif name == "roce":
                    data["roce"] = value
                elif name == "roe":
                    data["roe"] = value
                elif "dividend" in name:
                    data["dividend_yield"] = value
                elif "face_value" in name:
                    data["face_value"] = value
        
        # Parse sector/industry from links
        sector_links = soup.select("a[href*='/screen/']")
        for link in sector_links[:2]:  # Usually first two are sector/industry
            text = link.get_text(strip=True)
            if not data["sector"]:
                data["sector"] = text
            elif not data["industry"]:
                data["industry"] = text
        
        # Parse quarterly results table
        quarterly_table = soup.select_one("#quarters")
        if quarterly_table:
            data["quarterly_results"] = self._parse_financial_table(quarterly_table)
        
        # Parse annual results table
        annual_table = soup.select_one("#profit-loss")
        if annual_table:
            data["annual_results"] = self._parse_financial_table(annual_table)
        
        # Parse balance sheet
        balance_table = soup.select_one("#balance-sheet")
        if balance_table:
            data["balance_sheet"] = self._parse_financial_table(balance_table)
        
        # Parse cash flow
        cashflow_table = soup.select_one("#cash-flow")
        if cashflow_table:
            data["cash_flow"] = self._parse_financial_table(cashflow_table)
        
        # Parse peers
        peers_section = soup.select_one("#peers")
        if peers_section:
            peer_links = peers_section.select("a[href*='/company/']")
            for link in peer_links[:20]:  # Limit to 20 peers
                href = link.get("href", "")
                peer_ticker = href.split("/company/")[-1].rstrip("/").split("/")[0]
                if peer_ticker and peer_ticker != ticker:
                    data["peers"].append({
                        "ticker": peer_ticker,
                        "name": link.get_text(strip=True),
                    })
        
        # Parse shareholding pattern
        shareholding_section = soup.select_one("#shareholding")
        if shareholding_section:
            data["shareholding"] = self._parse_shareholding(shareholding_section)
        
        # Calculate P/B if we have price and book value
        if data["current_price"] and data["book_value"]:
            try:
                data["pb_ratio"] = data["current_price"] / data["book_value"]
            except (ZeroDivisionError, TypeError):
                pass
        
        return data
    
    def _parse_financial_table(self, table_elem) -> list[dict[str, Any]]:
        """Parse a financial data table."""
        results = []
        
        # Get headers (years/quarters)
        header_row = table_elem.select_one("thead tr")
        if not header_row:
            return results
        
        headers = []
        for th in header_row.select("th"):
            text = th.get_text(strip=True)
            if text:
                headers.append(text)
        
        # Parse data rows
        for row in table_elem.select("tbody tr"):
            cells = row.select("td")
            if len(cells) < 2:
                continue
            
            # First cell is the metric name
            metric_name = cells[0].get_text(strip=True)
            if not metric_name:
                continue
            
            # Create entry for each period
            values = {}
            for i, cell in enumerate(cells[1:], 1):
                if i < len(headers):
                    period = headers[i] if i < len(headers) else f"period_{i}"
                    value = self._parse_number(cell.get_text(strip=True))
                    values[period] = value
            
            results.append({
                "metric": metric_name,
                "values": values,
            })
        
        return results
    
    def _parse_shareholding(self, section) -> dict[str, Any]:
        """Parse shareholding pattern section."""
        shareholding = {
            "promoter_holding": None,
            "pledge_pct": None,
            "fii_holding": None,
            "dii_holding": None,
            "public_holding": None,
        }
        
        rows = section.select("tr")
        for row in rows:
            cells = row.select("td")
            if len(cells) >= 2:
                label = cells[0].get_text(strip=True).lower()
                value = self._parse_number(cells[-1].get_text(strip=True))
                
                if "promoter" in label and "pledge" not in label:
                    shareholding["promoter_holding"] = value
                elif "pledge" in label:
                    shareholding["pledge_pct"] = value
                elif "fii" in label or "foreign" in label:
                    shareholding["fii_holding"] = value
                elif "dii" in label or "domestic" in label:
                    shareholding["dii_holding"] = value
                elif "public" in label:
                    shareholding["public_holding"] = value
        
        return shareholding
    
    def _parse_number(self, text: str) -> float | None:
        """Parse a number from text, handling Cr, L, % suffixes."""
        if not text:
            return None
        
        text = text.strip().replace(",", "").replace("₹", "")
        
        # Handle percentage
        if "%" in text:
            text = text.replace("%", "")
            try:
                return float(text)
            except ValueError:
                return None
        
        # Handle Cr (crores)
        multiplier = 1
        if "Cr" in text:
            multiplier = 10_000_000  # 1 crore = 10 million
            text = text.replace("Cr", "").replace("Cr.", "")
        elif "L" in text:  # Lakhs
            multiplier = 100_000
            text = text.replace("L", "")
        
        try:
            return float(text) * multiplier
        except ValueError:
            return None
    
    async def search_company(self, query: str) -> ConnectorResult:
        """Search for companies on Screener.in."""
        url = f"{self.BASE_URL}/api/company/search/?q={query}"
        
        result = await self.fetch_with_retry(url)
        
        if result.success and result.data:
            try:
                data = json.loads(result.data)
                result.data = data
            except json.JSONDecodeError:
                result.success = False
                result.error = "Invalid JSON response"
        
        return result
    
    async def get_peers(self, ticker: str) -> ConnectorResult:
        """Get peer companies for a ticker."""
        info_result = await self.fetch_stock_info(ticker)
        
        if not info_result.success:
            return info_result
        
        peers = info_result.data.get("peers", [])
        
        return ConnectorResult(
            success=True,
            data=peers,
            source_name=self.SOURCE_NAME,
            source_url=f"{self.BASE_URL}/company/{ticker}/",
        )
