"""
Corporate actions adjustments for historical price data.
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd
import numpy as np


logger = logging.getLogger(__name__)


class CorporateActionsAdjuster:
    """
    Adjusts historical prices for corporate actions.
    
    Handles:
    - Stock splits
    - Bonus issues
    - Rights issues
    - Dividends (optional)
    """
    
    def adjust_for_splits(
        self,
        prices: pd.DataFrame,
        splits: list[dict[str, Any]],
        price_column: str = "close",
    ) -> pd.DataFrame:
        """
        Adjust prices for stock splits.
        
        Args:
            prices: DataFrame with date index and price columns
            splits: List of split events with date and ratio
            price_column: Column to adjust
        
        Returns:
            Adjusted DataFrame
        """
        if not splits:
            return prices
        
        df = prices.copy()
        
        for split in sorted(splits, key=lambda x: x.get("date", ""), reverse=True):
            split_date = pd.to_datetime(split.get("date"))
            ratio = split.get("ratio", 1)
            
            if ratio == 1 or ratio == 0:
                continue
            
            # Adjust prices before split date
            mask = df.index < split_date
            
            for col in [price_column, "open", "high", "low", "adj_close"]:
                if col in df.columns:
                    df.loc[mask, col] = df.loc[mask, col] / ratio
            
            # Adjust volume inversely
            if "volume" in df.columns:
                df.loc[mask, "volume"] = df.loc[mask, "volume"] * ratio
            
            logger.debug(f"Adjusted for split: {split_date} ratio {ratio}")
        
        return df
    
    def adjust_for_bonus(
        self,
        prices: pd.DataFrame,
        bonuses: list[dict[str, Any]],
    ) -> pd.DataFrame:
        """
        Adjust prices for bonus issues.
        
        Bonus 1:1 means 1 free share for every 1 held.
        Adjustment factor = old_shares / (old_shares + new_shares)
        """
        if not bonuses:
            return prices
        
        df = prices.copy()
        
        for bonus in sorted(bonuses, key=lambda x: x.get("date", ""), reverse=True):
            bonus_date = pd.to_datetime(bonus.get("date"))
            ratio = bonus.get("ratio", "1:1")
            
            # Parse ratio (e.g., "1:1" = 1 free share per 1 held)
            try:
                if isinstance(ratio, str) and ":" in ratio:
                    parts = ratio.split(":")
                    new_shares = float(parts[0])
                    old_shares = float(parts[1])
                else:
                    new_shares = float(ratio)
                    old_shares = 1
                
                adjustment_factor = old_shares / (old_shares + new_shares)
            except (ValueError, ZeroDivisionError):
                continue
            
            if adjustment_factor == 1:
                continue
            
            mask = df.index < bonus_date
            
            for col in ["close", "open", "high", "low", "adj_close"]:
                if col in df.columns:
                    df.loc[mask, col] = df.loc[mask, col] * adjustment_factor
            
            if "volume" in df.columns:
                df.loc[mask, "volume"] = df.loc[mask, "volume"] / adjustment_factor
        
        return df
    
    def calculate_adjustment_factor(
        self,
        split_ratio: float = 1.0,
        bonus_ratio: str = "0:1",
    ) -> float:
        """Calculate combined adjustment factor."""
        factor = 1.0
        
        # Split adjustment
        if split_ratio != 1.0 and split_ratio != 0:
            factor /= split_ratio
        
        # Bonus adjustment
        if ":" in str(bonus_ratio):
            try:
                parts = bonus_ratio.split(":")
                new_shares = float(parts[0])
                old_shares = float(parts[1])
                factor *= old_shares / (old_shares + new_shares)
            except (ValueError, ZeroDivisionError):
                pass
        
        return factor
