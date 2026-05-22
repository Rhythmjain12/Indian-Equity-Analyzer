"""
Currency conversion utilities.

All analysis is done in INR, but some sources may provide data in USD.
"""

import logging
from datetime import datetime
from typing import Any

import httpx


logger = logging.getLogger(__name__)


class CurrencyConverter:
    """
    Currency conversion to INR.
    
    For this system, all values are assumed to be in INR since
    we're analyzing Indian equities. This class is provided for
    edge cases where USD data might be encountered.
    """
    
    # Default exchange rate (fallback if API fails)
    DEFAULT_USD_INR = 83.0
    
    def __init__(self):
        self._rates_cache: dict[str, float] = {}
        self._cache_time: datetime | None = None
        self._cache_ttl_hours = 24
    
    async def get_usd_inr_rate(self) -> float:
        """Get current USD to INR exchange rate."""
        # Check cache
        if self._rates_cache and self._cache_time:
            elapsed = (datetime.utcnow() - self._cache_time).total_seconds() / 3600
            if elapsed < self._cache_ttl_hours and "USD_INR" in self._rates_cache:
                return self._rates_cache["USD_INR"]
        
        try:
            # Try to fetch from a free API
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "https://api.exchangerate-api.com/v4/latest/USD",
                    timeout=10.0,
                )
                
                if response.status_code == 200:
                    data = response.json()
                    rate = data.get("rates", {}).get("INR", self.DEFAULT_USD_INR)
                    
                    self._rates_cache["USD_INR"] = rate
                    self._cache_time = datetime.utcnow()
                    
                    return rate
        
        except Exception as e:
            logger.warning(f"Failed to fetch exchange rate: {e}")
        
        return self.DEFAULT_USD_INR
    
    def convert_to_inr(
        self,
        value: float,
        from_currency: str = "INR",
        rate: float | None = None,
    ) -> float:
        """
        Convert a value to INR.
        
        Args:
            value: Value to convert
            from_currency: Source currency code
            rate: Override exchange rate
        
        Returns:
            Value in INR
        """
        if from_currency == "INR":
            return value
        
        if from_currency == "USD":
            if rate is None:
                rate = self._rates_cache.get("USD_INR", self.DEFAULT_USD_INR)
            return value * rate
        
        # For other currencies, return as-is with warning
        logger.warning(f"Unknown currency {from_currency}, returning value as-is")
        return value
    
    def detect_currency(self, value: float, context: str = "") -> str:
        """
        Try to detect if a value is in INR or USD based on magnitude.
        
        This is a heuristic - not guaranteed to be correct.
        """
        # Market cap in crores (INR) would typically be 100+ for listed companies
        # Market cap in USD would be in millions/billions
        
        if "market_cap" in context.lower():
            # If value is very small (< 100), it might be in USD billions
            if value < 100:
                return "USD"
            return "INR"
        
        return "INR"  # Default to INR for Indian equities
