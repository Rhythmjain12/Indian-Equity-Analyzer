"""
Main data normalizer that orchestrates all normalization steps.
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd
import numpy as np

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class DataNormalizer:
    """
    Main orchestrator for data normalization.
    
    Handles:
    - Missing value imputation
    - Outlier detection
    - Unit standardization
    - NaN handling for percentile calculations
    """
    
    def __init__(self):
        self.settings = get_settings()
    
    def normalize_financial_data(
        self,
        data: dict[str, Any],
        source: str = "unknown",
    ) -> dict[str, Any]:
        """
        Normalize raw financial data.
        
        Args:
            data: Raw financial data dictionary
            source: Source name for provenance
        
        Returns:
            Normalized data with imputation flags
        """
        normalized = data.copy()
        imputation_flags = []
        
        # Try to extract FCF from cash flow statement if missing
        if ("fcf" not in normalized or normalized["fcf"] is None) and "cash_flow" in normalized:
            fcf_val = self._extract_latest_metric(normalized["cash_flow"], ["Free Cash Flow", "FreeCashFlow"])
            if fcf_val is not None:
                normalized["fcf"] = fcf_val

        # List of numeric fields to normalize
        numeric_fields = [
            "revenue", "ebitda", "net_profit", "eps", "cfo", "fcf",
            "total_assets", "total_equity", "total_debt",
            "roe", "roce", "roic", "roa",
            "ebitda_margin", "net_margin", 
            "debt_to_equity", "interest_coverage",
            "pe_ratio", "pb_ratio", "ev_ebitda",
            "promoter_holding", "promoter_pledge",
            "market_cap", "current_price", "book_value",
        ]
        
        for field in numeric_fields:
            if field in normalized:
                value = normalized[field]
                
                # Handle various null representations
                if value is None or value == "" or (isinstance(value, float) and np.isnan(value)):
                    normalized[field] = None
                    imputation_flags.append({
                        "field": field,
                        "reason": "missing_value",
                        "source": source,
                    })
                elif isinstance(value, str):
                    # Try to parse string numbers
                    try:
                        normalized[field] = self._parse_number(value)
                    except ValueError:
                        normalized[field] = None
                        imputation_flags.append({
                            "field": field,
                            "reason": "parse_error",
                            "original": value,
                            "source": source,
                        })
        
        # Ensure ratios are in percentage form (0-100) or decimal form (0-1) consistently
        ratio_fields = ["roe", "roce", "roic", "roa", "ebitda_margin", "net_margin", 
                       "dividend_yield", "promoter_holding", "promoter_pledge"]
        
        for field in ratio_fields:
            if field in normalized and normalized[field] is not None:
                value = normalized[field]
                # If value > 1, assume it's already a percentage
                # If value <= 1, convert to percentage
                if -1 <= value <= 1 and field not in ["dividend_yield"]:
                    normalized[field] = value * 100
        
        normalized["_imputation_flags"] = imputation_flags
        normalized["_normalized_at"] = datetime.utcnow().isoformat()
        normalized["_source"] = source
        
        return normalized
    
    def normalize_time_series(
        self,
        data: list[dict[str, Any]] | pd.DataFrame,
        date_field: str = "date",
        value_fields: list[str] | None = None,
    ) -> pd.DataFrame:
        """
        Normalize time series data.
        
        Args:
            data: Time series data
            date_field: Name of date column
            value_fields: Fields to normalize
        
        Returns:
            Normalized DataFrame
        """
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data.copy()
        
        if df.empty:
            return df
        
        # Ensure date column is datetime
        if date_field in df.columns:
            df[date_field] = pd.to_datetime(df[date_field])
            df = df.sort_values(date_field)
        
        # Handle missing values
        if value_fields:
            for field in value_fields:
                if field in df.columns:
                    # Forward fill then backward fill for gaps
                    df[field] = df[field].fillna(method="ffill").fillna(method="bfill")
        
        return df
    
    def calculate_growth_rates(
        self,
        values: list[float | None],
        periods: int = 3,
    ) -> dict[str, float | None]:
        """
        Calculate CAGR and other growth metrics.
        
        Args:
            values: List of values (oldest to newest)
            periods: Number of periods
        
        Returns:
            Dictionary with growth metrics
        """
        result = {
            "cagr": None,
            "total_growth": None,
            "avg_annual_growth": None,
        }
        
        # Filter out None values
        valid_values = [v for v in values if v is not None and v > 0]
        
        if len(valid_values) < 2:
            return result
        
        start_value = valid_values[0]
        end_value = valid_values[-1]
        n_periods = len(valid_values) - 1
        
        if start_value <= 0 or end_value <= 0:
            return result
        
        # Total growth
        result["total_growth"] = (end_value - start_value) / start_value * 100
        
        # CAGR
        result["cagr"] = ((end_value / start_value) ** (1 / n_periods) - 1) * 100
        
        # Average annual growth
        annual_growths = []
        for i in range(1, len(valid_values)):
            if valid_values[i-1] > 0:
                growth = (valid_values[i] - valid_values[i-1]) / valid_values[i-1] * 100
                annual_growths.append(growth)
        
        if annual_growths:
            result["avg_annual_growth"] = np.mean(annual_growths)
        
        return result
    
    def detect_outliers(
        self,
        values: list[float],
        method: str = "iqr",
        threshold: float = 1.5,
    ) -> list[bool]:
        """
        Detect outliers in a list of values.
        
        Args:
            values: List of numeric values
            method: Detection method ('iqr' or 'zscore')
            threshold: Threshold for outlier detection
        
        Returns:
            List of boolean flags (True = outlier)
        """
        if not values or len(values) < 4:
            return [False] * len(values)
        
        arr = np.array(values, dtype=float)
        mask = ~np.isnan(arr)
        valid_arr = arr[mask]
        
        if len(valid_arr) < 4:
            return [False] * len(values)
        
        if method == "iqr":
            q1 = np.percentile(valid_arr, 25)
            q3 = np.percentile(valid_arr, 75)
            iqr = q3 - q1
            lower_bound = q1 - threshold * iqr
            upper_bound = q3 + threshold * iqr
            
            is_outlier = (arr < lower_bound) | (arr > upper_bound)
            
        elif method == "zscore":
            mean = np.mean(valid_arr)
            std = np.std(valid_arr)
            
            if std == 0:
                return [False] * len(values)
            
            z_scores = np.abs((arr - mean) / std)
            is_outlier = z_scores > threshold
            
        else:
            raise ValueError(f"Unknown outlier detection method: {method}")
        
        return list(is_outlier)
    
    def _parse_number(self, text: str) -> float:
        """Parse a number from text."""
        text = str(text).strip().replace(",", "").replace("₹", "")
        
        # Handle suffixes
        multiplier = 1
        if "Cr" in text:
            multiplier = 10_000_000
            text = text.replace("Cr", "").replace("Cr.", "")
        elif "L" in text:
            multiplier = 100_000
            text = text.replace("L", "")
        elif "K" in text:
            multiplier = 1_000
            text = text.replace("K", "")
        
        # Remove percentage sign
        text = text.replace("%", "")
        
        return float(text) * multiplier

    def _extract_latest_metric(self, statement: list[dict[str, Any]], metric_names: list[str]) -> float | None:
        """Extract the latest value for a metric from a financial statement list."""
        if not statement:
            return None
            
        for record in statement:
            # Check if this record matches any of the metric names (e.g. key 'index' or similar)
            # Yfinance connector stores metric name in 'index' key usually (if reset_index used)
            # Screener connector might differ.
            
            # Find the key that holds the metric name
            metric_key = None
            if "index" in record:
                metric_key = "index"
            elif "metric" in record:
                metric_key = "metric"
            elif "Breakdown" in record: # yfinance raw sometimes
                 metric_key = "Breakdown"
            
            if not metric_key:
                # Try finding a string value that matches
                for k, v in record.items():
                   if isinstance(v, str) and v in metric_names:
                       metric_key = k
                       break
            
            if metric_key and record.get(metric_key) in metric_names:
                # Found the row. Now find the latest date column.
                # Columns are keys that look like dates "YYYY-MM-DD"
                dates = [k for k in record.keys() if k not in [metric_key, "ttm", "TTM"]]
                # Filter for valid dates
                valid_dates = []
                for d in dates:
                    try:
                         # basic check
                         if len(d) == 10 and d[4] == '-':
                             valid_dates.append(d)
                    except:
                        pass
                
                if valid_dates:
                    latest_date = sorted(valid_dates)[-1]
                    val = record.get(latest_date)
                    if val is not None:
                        try:
                            return float(val)
                        except:
                            return None
        return None
