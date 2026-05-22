"""
Yahoo Finance connector using yfinance library.

Fetches historical prices, key statistics, and financial data.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Any

import yfinance as yf
import pandas as pd

from equity_analyzer.ingestion.base_connector import BaseConnector, ConnectorResult


logger = logging.getLogger(__name__)


class YahooFinanceConnector(BaseConnector):
    """
    Connector for Yahoo Finance data via yfinance.
    
    Provides:
    - Historical OHLCV data
    - Key statistics
    - Beta calculations
    - Basic financials
    """
    
    SOURCE_NAME = "yahoo_finance"
    BASE_URL = "https://finance.yahoo.com"
    DEFAULT_RATE_LIMIT = 60
    
    def _get_yahoo_ticker(self, ticker: str) -> str:
        """Convert ticker to Yahoo Finance format (add .NS for NSE)."""
        if not ticker.endswith(".NS") and not ticker.endswith(".BO"):
            return f"{ticker}.NS"
        return ticker
    
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Fetch basic stock information from Yahoo Finance."""
        yahoo_ticker = self._get_yahoo_ticker(ticker)
        start_time = datetime.utcnow()
        
        try:
            # Rate limiting
            await self.rate_limiter.acquire()
            
            stock = yf.Ticker(yahoo_ticker)
            info = stock.info
            
            if not info or "symbol" not in info:
                return ConnectorResult(
                    success=False,
                    error=f"No data found for {ticker}",
                    source_name=self.SOURCE_NAME,
                    source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}",
                )
            
            # Extract relevant fields
            data = {
                "ticker": ticker,
                "yahoo_ticker": yahoo_ticker,
                "company_name": info.get("longName", info.get("shortName", ticker)),
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "market_cap": info.get("marketCap"),
                "current_price": info.get("currentPrice", info.get("regularMarketPrice")),
                "previous_close": info.get("previousClose"),
                "open": info.get("open"),
                "day_high": info.get("dayHigh"),
                "day_low": info.get("dayLow"),
                "volume": info.get("volume"),
                "avg_volume": info.get("averageVolume"),
                "52_week_high": info.get("fiftyTwoWeekHigh"),
                "52_week_low": info.get("fiftyTwoWeekLow"),
                "beta": info.get("beta"),
                "pe_ratio": info.get("trailingPE"),
                "forward_pe": info.get("forwardPE"),
                "pb_ratio": info.get("priceToBook"),
                "dividend_yield": info.get("dividendYield"),
                "eps": info.get("trailingEps"),
                "book_value": info.get("bookValue"),
                # Quality Metrics
                "roe": info.get("returnOnEquity"),
                "roa": info.get("returnOnAssets"),
                "ebitda_margin": info.get("ebitdaMargins"),
                "net_margin": info.get("profitMargins"),
                "operating_margin": info.get("operatingMargins"),
                "debt_to_equity": info.get("debtToEquity", 0) / 100 if info.get("debtToEquity") else None,
                "current_ratio": info.get("currentRatio"),
                "quick_ratio": info.get("quickRatio"),
                "total_cash": info.get("totalCash"),
                "total_debt": info.get("totalDebt"),
                "revenue_growth": info.get("revenueGrowth"),
                "earnings_growth": info.get("earningsGrowth"),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=info,
                content_type="json",
                metadata={"endpoint": "info"},
            )
            
            return ConnectorResult(
                success=True,
                data=data,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error fetching stock info for {ticker}")
            return ConnectorResult(
                success=False,
                error=str(e),
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}",
            )
    
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch financial statements from Yahoo Finance."""
        yahoo_ticker = self._get_yahoo_ticker(ticker)
        start_time = datetime.utcnow()
        
        # Check cache (24 hour TTL)
        cache_key = f"financials_{yahoo_ticker}"
        cached_data = self.get_cached(cache_key, ttl_seconds=86400)
        
        if cached_data:
            logger.debug(f"Cache hit for {ticker} financials")
            return ConnectorResult(
                success=True,
                data=cached_data,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/financials",
                fetch_duration_ms=0,
                content_hash="cached",
            )

        try:
            await self.rate_limiter.acquire()
            
            stock = yf.Ticker(yahoo_ticker)
            
            # Get financial statements
            income_stmt = stock.income_stmt
            balance_sheet = stock.balance_sheet
            cash_flow = stock.cashflow
            
            # Convert to JSON-serializable format
            financials = {
                "ticker": ticker,
                "income_statement": self._df_to_dict(income_stmt),
                "balance_sheet": self._df_to_dict(balance_sheet),
                "cash_flow": self._df_to_dict(cash_flow),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=financials,
                content_type="json",
                metadata={"endpoint": "financials"},
            )
            
            # Cache the result
            self.set_cached(cache_key, financials, ttl_seconds=86400)
            
            return ConnectorResult(
                success=True,
                data=financials,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/financials",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error fetching financials for {ticker}")
            return ConnectorResult(
                success=False,
                error=str(e),
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/financials",
            )
    
    async def fetch_historical_prices(
        self,
        ticker: str,
        period: str = "5y",
        interval: str = "1d",
    ) -> ConnectorResult:
        """
        Fetch historical price data.
        
        Args:
            ticker: Stock ticker
            period: Time period (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max)
            interval: Data interval (1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo)
        """
        yahoo_ticker = self._get_yahoo_ticker(ticker)
        start_time = datetime.utcnow()
        
        try:
            await self.rate_limiter.acquire()
            
            stock = yf.Ticker(yahoo_ticker)
            history = stock.history(period=period, interval=interval)
            
            if history.empty:
                return ConnectorResult(
                    success=False,
                    error=f"No historical data found for {ticker}",
                    source_name=self.SOURCE_NAME,
                    source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/history",
                )
            
            # Convert to JSON-serializable format
            history_data = {
                "ticker": ticker,
                "period": period,
                "interval": interval,
                "data": self._df_to_dict(history),
                "start_date": history.index[0].isoformat() if len(history) > 0 else None,
                "end_date": history.index[-1].isoformat() if len(history) > 0 else None,
                "num_records": len(history),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=ticker,
                content=history_data,
                content_type="json",
                metadata={"endpoint": "history", "period": period, "interval": interval},
            )
            
            return ConnectorResult(
                success=True,
                data=history_data,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/history",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error fetching historical prices for {ticker}")
            return ConnectorResult(
                success=False,
                error=str(e),
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{yahoo_ticker}/history",
            )
    
    async def fetch_index_data(
        self,
        index: str = "^NSEI",
        period: str = "5y",
        interval: str = "1wk",
    ) -> ConnectorResult:
        """Fetch index data (for beta calculation)."""
        start_time = datetime.utcnow()
        
        try:
            await self.rate_limiter.acquire()
            
            index_ticker = yf.Ticker(index)
            history = index_ticker.history(period=period, interval=interval)
            
            if history.empty:
                return ConnectorResult(
                    success=False,
                    error=f"No data found for index {index}",
                    source_name=self.SOURCE_NAME,
                    source_url=f"{self.BASE_URL}/quote/{index}",
                )
            
            # Calculate returns
            history["Returns"] = history["Close"].pct_change()
            
            index_data = {
                "index": index,
                "period": period,
                "interval": interval,
                "data": self._df_to_dict(history),
                "num_records": len(history),
            }
            
            duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            # Store raw data
            raw_result = self.store_raw_data(
                ticker=index,
                content=index_data,
                content_type="json",
                metadata={"endpoint": "index_history", "index": index},
            )
            
            return ConnectorResult(
                success=True,
                data=index_data,
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{index}",
                fetch_duration_ms=duration_ms,
                raw_file_path=raw_result.get("file_path"),
                content_hash=raw_result.get("content_hash"),
            )
            
        except Exception as e:
            logger.exception(f"Error fetching index data for {index}")
            return ConnectorResult(
                success=False,
                error=str(e),
                source_name=self.SOURCE_NAME,
                source_url=f"{self.BASE_URL}/quote/{index}",
            )
    
    def _df_to_dict(self, df: pd.DataFrame) -> dict[str, Any]:
        """Convert DataFrame to JSON-serializable dictionary."""
        if df is None or df.empty:
            return {}
        
        # Ensure column names are strings (yfinance returns Timestamps for columns)
        df_copy = df.copy()
        df_copy.columns = [
            col.strftime("%Y-%m-%d") if pd.api.types.is_datetime64_any_dtype(pd.Index([col])) 
            else str(col) 
            for col in df_copy.columns
        ]
        
        # Reset index to make it a column
        df_reset = df_copy.reset_index()
        
        # Convert datetime columns to strings
        for col in df_reset.select_dtypes(include=["datetime64[ns]"]).columns:
            df_reset[col] = df_reset[col].dt.strftime("%Y-%m-%d")
        
        # Convert to dictionary
        result = df_reset.to_dict(orient="records")
        
        # Handle NaN values
        for record in result:
            for key, value in list(record.items()):
                if pd.isna(value):
                    record[key] = None
        
        return result
