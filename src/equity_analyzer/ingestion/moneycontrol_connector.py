"""
Moneycontrol connector for supplementary financial data.

Secondary source used when primary sources are unavailable.
"""

import json
import logging
import re
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class MoneycontrolConnector(BaseConnector):
    """
    Connector for Moneycontrol data (secondary source).
    
    Used as fallback for:
    - Financial ratios
    - News and announcements
    - Analyst ratings
    """
    
    SOURCE_NAME = "moneycontrol"
    BASE_URL = "https://www.moneycontrol.com"
    DEFAULT_RATE_LIMIT = 20
    
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Fetch stock information from Moneycontrol."""
        # First search for the company
        search_result = await self._search_company(ticker)
        
        if not search_result.success or not search_result.data:
            return ConnectorResult(
                success=False,
                error=f"Could not find {ticker} on Moneycontrol",
                source_name=self.SOURCE_NAME,
                source_url=self.BASE_URL,
            )
        
        # Get the stock page URL
        stock_url = search_result.data.get("url")
        if not stock_url:
            return ConnectorResult(
                success=False,
                error="No stock URL found",
                source_name=self.SOURCE_NAME,
                source_url=self.BASE_URL,
            )
        
        # Fetch the stock page
        result = await self.fetch_with_retry(stock_url)
        
        if not result.success:
            return result
        
        try:
            data = self._parse_stock_page(result.data, ticker)
            data["moneycontrol_url"] = stock_url
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="html",
                metadata={"endpoint": "stock_page", "url": stock_url},
            )
            
            return ConnectorResult(
                success=True,
                data=data,
                source_name=self.SOURCE_NAME,
                source_url=stock_url,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error parsing Moneycontrol page for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=stock_url,
            )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch financial data from Moneycontrol."""
        # Search for company first
        search_result = await self._search_company(ticker)
        
        if not search_result.success or not search_result.data:
            return ConnectorResult(
                success=False,
                error=f"Could not find {ticker} on Moneycontrol",
                source_name=self.SOURCE_NAME,
                source_url=self.BASE_URL,
            )
        
        base_url = search_result.data.get("url", "")
        
        # Try to get financials page
        financials_url = base_url.replace("/stockpricequote/", "/financials/")
        if not financials_url.endswith("/"):
            financials_url += "/"
        
        result = await self.fetch_with_retry(financials_url)
        
        if result.success:
            # Store and return
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=result.data,
                content_type="html",
                metadata={"endpoint": "financials"},
            )
            
            return ConnectorResult(
                success=True,
                data={"html": result.data, "url": financials_url},
                source_name=self.SOURCE_NAME,
                source_url=financials_url,
                raw_file_path=raw_result.get("file_path"),
            )
        
        return result
    
    async def _search_company(self, ticker: str) -> ConnectorResult:
        """Search for a company on Moneycontrol."""
        search_url = f"{self.BASE_URL}/stocks/cptmarket/compsearchnew.php?search_data=&cid=&mbession=&tession=&seession=&t=2&search_str={ticker}"
        
        result = await self.fetch_with_retry(search_url)
        
        if not result.success:
            return result
        
        try:
            # Parse JSON response
            data = json.loads(result.data)
            
            if data and isinstance(data, list) and len(data) > 0:
                first_result = data[0]
                return ConnectorResult(
                    success=True,
                    data={
                        "name": first_result.get("stock_name"),
                        "url": f"{self.BASE_URL}{first_result.get('link_src', '')}",
                        "sc_id": first_result.get("sc_id"),
                    },
                    source_name=self.SOURCE_NAME,
                    source_url=search_url,
                )
            
            return ConnectorResult(
                success=False,
                error="No results found",
                source_name=self.SOURCE_NAME,
                source_url=search_url,
            )
            
        except json.JSONDecodeError:
            # Try HTML parsing as fallback
            soup = BeautifulSoup(result.data, "lxml")
            
            # Look for stock links
            stock_link = soup.select_one("a[href*='/stockpricequote/']")
            if stock_link:
                href = stock_link.get("href", "")
                if not href.startswith("http"):
                    href = f"{self.BASE_URL}{href}"
                
                return ConnectorResult(
                    success=True,
                    data={
                        "name": stock_link.get_text(strip=True),
                        "url": href,
                    },
                    source_name=self.SOURCE_NAME,
                    source_url=search_url,
                )
            
            return ConnectorResult(
                success=False,
                error="Could not parse search results",
                source_name=self.SOURCE_NAME,
                source_url=search_url,
            )
    
    def _parse_stock_page(self, html: str, ticker: str) -> dict[str, Any]:
        """Parse Moneycontrol stock page."""
        soup = BeautifulSoup(html, "lxml")
        
        data = {
            "ticker": ticker,
            "company_name": None,
            "current_price": None,
            "change": None,
            "pct_change": None,
            "market_cap": None,
            "pe_ratio": None,
            "pb_ratio": None,
            "book_value": None,
            "dividend_yield": None,
            "industry_pe": None,
            "eps": None,
            "face_value": None,
            "52_week_high": None,
            "52_week_low": None,
        }
        
        # Parse company name
        name_elem = soup.select_one("h1.pcstname, .company_name h1")
        if name_elem:
            data["company_name"] = name_elem.get_text(strip=True)
        
        # Parse current price
        price_elem = soup.select_one("#nsespotval span, .nsespot .priceValue")
        if price_elem:
            data["current_price"] = self._parse_number(price_elem.get_text(strip=True))
        
        # Parse key stats
        stats = soup.select(".bseriselist li, .nscriselist li, #stockdet_div li")
        for stat in stats:
            text = stat.get_text(strip=True).lower()
            value_elem = stat.select_one(".vlaue, .val, span:last-child")
            
            if value_elem:
                value = self._parse_number(value_elem.get_text(strip=True))
                
                if "p/e" in text or "pe" in text:
                    if "industry" not in text:
                        data["pe_ratio"] = value
                    else:
                        data["industry_pe"] = value
                elif "p/b" in text or "pb" in text:
                    data["pb_ratio"] = value
                elif "book" in text:
                    data["book_value"] = value
                elif "dividend" in text and "yield" in text:
                    data["dividend_yield"] = value
                elif "eps" in text:
                    data["eps"] = value
                elif "face" in text:
                    data["face_value"] = value
                elif "market cap" in text:
                    data["market_cap"] = value
                elif "52" in text or "week" in text:
                    if "high" in text:
                        data["52_week_high"] = value
                    elif "low" in text:
                        data["52_week_low"] = value
        
        return data
    
    def _parse_number(self, text: str) -> float | None:
        """Parse a number from text."""
        if not text:
            return None
        
        text = text.strip().replace(",", "").replace("₹", "")
        
        # Handle Cr (crores)
        multiplier = 1
        if "Cr" in text:
            multiplier = 10_000_000
            text = text.replace("Cr", "").replace("Cr.", "")
        elif "L" in text or "Lac" in text:
            multiplier = 100_000
            text = text.replace("L", "").replace("Lac", "")
        
        # Handle percentage
        text = text.replace("%", "")
        
        try:
            return float(text) * multiplier
        except ValueError:
            return None
    
    async def fetch_news(self, ticker: str, limit: int = 10) -> ConnectorResult:
        """Fetch recent news for a stock."""
        search_result = await self._search_company(ticker)
        
        if not search_result.success:
            return search_result
        
        base_url = search_result.data.get("url", "")
        news_url = base_url.replace("/stockpricequote/", "/news/")
        
        result = await self.fetch_with_retry(news_url)
        
        if not result.success:
            return result
        
        try:
            soup = BeautifulSoup(result.data, "lxml")
            
            news_items = []
            articles = soup.select(".news_list li, .FL.list_dt, article")[:limit]
            
            for article in articles:
                title_elem = article.select_one("a, h2")
                date_elem = article.select_one(".date, time, .news_dt")
                
                if title_elem:
                    news_items.append({
                        "title": title_elem.get_text(strip=True),
                        "url": title_elem.get("href", ""),
                        "date": date_elem.get_text(strip=True) if date_elem else None,
                    })
            
            return ConnectorResult(
                success=True,
                data=news_items,
                source_name=self.SOURCE_NAME,
                source_url=news_url,
            )
            
        except Exception as e:
            logger.exception(f"Error parsing news for {ticker}")
            return ConnectorResult(
                success=False,
                error=f"Parse error: {str(e)}",
                source_name=self.SOURCE_NAME,
                source_url=news_url,
            )
