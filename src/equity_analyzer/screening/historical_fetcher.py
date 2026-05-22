"""
Fetcher for multi-year historical financials.

Used by the Long-Term Compounder Screen to get reliable 5-7 year data
for ROCE, CFO, Margins, etc.
"""

import asyncio
import logging
from typing import Any, Dict, List

from equity_analyzer.ingestion.yahoo_connector import YahooFinanceConnector


logger = logging.getLogger(__name__)


class HistoricalFinancialsFetcher:
    """Fetches historical financial data for compounder analysis."""
    
    def __init__(self):
        self.yahoo = YahooFinanceConnector()
    
    async def fetch_financials(self, ticker: str) -> List[Dict[str, Any]]:
        """
        Fetch 5-7 years of historical financials.
        
        Returns:
            List of dicts, one per year, sorted by year ascending.
            Each dict contains: year, revenue, pat, cfo, roe, roce, etc.
        """
        try:
            # Fetch financials from Yahoo
            result = await self.yahoo.fetch_financial_data(ticker)
            
            if not result.success or not result.data:
                logger.warning(f"Failed to fetch financials for {ticker}: {result.error}")
                return []
            
            # Extract historical data
            return self._extract_historical(result.data)
            
        except Exception as e:
            logger.error(f"Error fetching historicals for {ticker}: {e}")
            return []
        finally:
            await self.yahoo.close()

    def _extract_historical(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract multi-year data from Yahoo Finance response."""
        # Field mapping: Yahoo -> Our Schema
        field_map = {
            "TotalRevenue": "revenue",
            "Total Revenue": "revenue",
            "OperatingRevenue": "revenue",
            "EBITDA": "ebitda",
            "NormalizedEBITDA": "ebitda",
            "EBIT": "ebit",
            "NetIncome": "net_profit",
            "Net Income": "net_profit",
            "BasicEPS": "eps",
            "TotalAssets": "total_assets",
            "Total Assets": "total_assets",
            "TotalEquity": "total_equity",
            "Total Equity Gross Minority Interest": "total_equity",
            "StockholdersEquity": "total_equity",
            "TotalDebt": "total_debt",
            "Total Debt": "total_debt",
            "OperatingCashFlow": "cfo",
            "FreeCashFlow": "fcf",
            "CapitalExpenditure": "capex",
            "InterestExpense": "interest_expense",
        }

        year_map = {}
        
        # Join all statements
        statements = []
        if data.get("income_statement"):
            statements.extend(data["income_statement"])
        if data.get("balance_sheet"):
            statements.extend(data["balance_sheet"])
        if data.get("cash_flow"):
            statements.extend(data["cash_flow"])
            
        for record in statements:
            metric_name = record.get("index", "")
            if not metric_name:
                continue
            
            # Cleanup metric name for matching
            clean_name = metric_name.replace(" ", "")
            canonical_field = field_map.get(clean_name, field_map.get(metric_name))
            
            if not canonical_field:
                continue
            
            # Iterate over date keys
            for key, value in record.items():
                if key == "index":
                    continue
                    
                # Key should be a date string YYYY-MM-DD
                if len(key) >= 4 and (key.startswith("20") or key.startswith("19")):
                    year = key[:4]
                    if year not in year_map:
                        year_map[year] = {"year": year}
                    
                    year_map[year][canonical_field] = value
        
        historical = list(year_map.values())
        
        # Calculate derived metrics for each year
        for h in historical:
            # Margins
            revenue = h.get("revenue")
            if revenue:
                if h.get("ebitda"):
                    h["ebitda_margin"] = (h["ebitda"] / revenue) * 100
                if h.get("net_profit"):
                    h["net_margin"] = (h["net_profit"] / revenue) * 100
            
            # ROE / ROCE
            equity = h.get("total_equity")
            debt = h.get("total_debt", 0)
            ebit = h.get("ebit")
            pat = h.get("net_profit")
            
            if equity and equity > 0 and pat:
                h["roe"] = (pat / equity) * 100
            
            capital_employed = (equity or 0) + (debt or 0)
            if capital_employed > 0 and ebit:
                h["roce"] = (ebit / capital_employed) * 100
            elif capital_employed > 0 and h.get("ebitda"): # Approximation
                h["roce"] = (h["ebitda"] / capital_employed) * 100

        # Sort by year
        historical.sort(key=lambda x: str(x.get("year", "")))
        
        return historical

async def fetch_batch_historicals(tickers: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Fetch historicals for a batch of tickers concurrently."""
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
    from rich.console import Console

    fetcher = HistoricalFinancialsFetcher()
    results = {}
    console = Console()
    
    # Process in chunks of 25
    chunk_size = 25
    total_chunks = (len(tickers) + chunk_size - 1) // chunk_size
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console,
        transient=True,
    ) as progress:
        task_id = progress.add_task(f"[cyan]Fetching financials for {len(tickers)} stocks...", total=len(tickers))
        
        for i in range(0, len(tickers), chunk_size):
            chunk = tickers[i:i + chunk_size]
            tasks = [fetcher.fetch_financials(t) for t in chunk]
            
            chunk_results = await asyncio.gather(*tasks)
            
            for ticker, data in zip(chunk, chunk_results):
                results[ticker] = data
            
            progress.update(task_id, advance=len(chunk))
            
    await fetcher.yahoo.close()
    return results
