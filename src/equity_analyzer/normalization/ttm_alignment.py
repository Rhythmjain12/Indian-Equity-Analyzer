"""
Trailing Twelve Months (TTM) alignment for financial data.
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd
import numpy as np


logger = logging.getLogger(__name__)


class TTMAligner:
    """
    Aligns financial data to Trailing Twelve Months (TTM) basis.
    
    Handles:
    - Converting quarterly data to TTM
    - Handling fiscal year variations
    - Interpolating missing quarters
    """
    
    def calculate_ttm(
        self,
        quarterly_data: list[dict[str, Any]],
        metrics: list[str],
        as_of_date: datetime | None = None,
    ) -> dict[str, float | None]:
        """
        Calculate TTM values from quarterly data.
        
        Args:
            quarterly_data: List of quarterly results (newest first)
            metrics: List of metric names to calculate TTM for
            as_of_date: Reference date (default: now)
        
        Returns:
            Dictionary of TTM values
        """
        if not quarterly_data:
            return {m: None for m in metrics}
        
        if as_of_date is None:
            as_of_date = datetime.utcnow()
        
        # Sort by date (newest first)
        df = pd.DataFrame(quarterly_data)
        
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date", ascending=False)
        elif "period" in df.columns:
            # Try to parse period (e.g., "Q1 2024")
            df["date"] = df["period"].apply(self._parse_period)
            df = df.sort_values("date", ascending=False)
        
        ttm_values = {}
        
        for metric in metrics:
            if metric not in df.columns:
                ttm_values[metric] = None
                continue
            
            # Take last 4 quarters
            recent = df.head(4)
            
            if len(recent) < 4:
                # Not enough data for TTM, return latest available
                ttm_values[metric] = recent[metric].sum() if len(recent) > 0 else None
            else:
                ttm_values[metric] = recent[metric].sum()
        
        return ttm_values
    
    def align_to_fiscal_year(
        self,
        annual_data: list[dict[str, Any]],
        target_year: int,
    ) -> dict[str, Any]:
        """
        Get data aligned to a specific fiscal year.
        
        Args:
            annual_data: List of annual results
            target_year: Fiscal year to align to
        
        Returns:
            Data for the target fiscal year
        """
        for record in annual_data:
            fy = record.get("fiscal_year") or record.get("year")
            if fy == target_year:
                return record
        
        return {}
    
    def interpolate_missing_quarters(
        self,
        quarterly_data: list[dict[str, Any]],
        metrics: list[str],
    ) -> list[dict[str, Any]]:
        """
        Interpolate values for missing quarters.
        
        Args:
            quarterly_data: Quarterly data with possible gaps
            metrics: Metrics to interpolate
        
        Returns:
            Data with interpolated values
        """
        if len(quarterly_data) < 2:
            return quarterly_data
        
        df = pd.DataFrame(quarterly_data)
        
        if "date" not in df.columns:
            return quarterly_data
        
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date").sort_index()
        
        # Resample to quarterly frequency
        df = df.resample("Q").asfreq()
        
        # Interpolate missing values
        for metric in metrics:
            if metric in df.columns:
                df[metric] = df[metric].interpolate(method="linear")
        
        return df.reset_index().to_dict("records")
    
    def get_yoy_growth(
        self,
        current_value: float | None,
        previous_value: float | None,
    ) -> float | None:
        """Calculate Year-over-Year growth rate."""
        if current_value is None or previous_value is None:
            return None
        
        if previous_value == 0:
            return None
        
        return (current_value - previous_value) / abs(previous_value) * 100
    
    def get_qoq_growth(
        self,
        current_value: float | None,
        previous_value: float | None,
    ) -> float | None:
        """Calculate Quarter-over-Quarter growth rate."""
        return self.get_yoy_growth(current_value, previous_value)
    
    def _parse_period(self, period: str) -> datetime:
        """Parse period string like 'Q1 2024' or 'Mar 2024'."""
        period = str(period).strip()
        
        # Try Q1 2024 format
        if period.startswith("Q"):
            try:
                parts = period.split()
                quarter = int(parts[0][1])
                year = int(parts[1])
                month = quarter * 3
                return datetime(year, month, 1)
            except (ValueError, IndexError):
                pass
        
        # Try Mar 2024 format
        month_map = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4,
            "may": 5, "jun": 6, "jul": 7, "aug": 8,
            "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }
        
        try:
            parts = period.lower().split()
            month_str = parts[0][:3]
            month = month_map.get(month_str, 1)
            year = int(parts[1])
            return datetime(year, month, 1)
        except (ValueError, IndexError):
            pass
        
        # Default to current date
        return datetime.utcnow()
