"""
Preset screens for common screening strategies.
"""

from typing import Any

from equity_analyzer.screening.filters import create_filter


class ScreenPresets:
    """
    Built-in screening presets for common strategies.
    
    Presets:
    - High ROCE, Low Debt
    - Value (High Upside)
    - Quality
    - Turnaround
    - Low Risk
    - High Momentum
    """
    
    @staticmethod
    def get_all_presets() -> dict[str, dict[str, Any]]:
        """Get all available presets."""
        return {
            "high_roce_low_debt": ScreenPresets.high_roce_low_debt(),
            "value": ScreenPresets.value(),
            "quality": ScreenPresets.quality(),
            "turnaround": ScreenPresets.turnaround(),
            "low_risk": ScreenPresets.low_risk(),
            "high_momentum": ScreenPresets.high_momentum(),
            "dividend_yield": ScreenPresets.dividend_yield(),
            "small_cap_gems": ScreenPresets.small_cap_gems(),
        }
    
    @staticmethod
    def high_roce_low_debt() -> dict[str, Any]:
        """High ROCE, low debt companies."""
        return {
            "name": "High ROCE, Low Debt",
            "description": "Companies with ROCE > 15% and Debt/Equity < 0.5",
            "filters": [
                create_filter("roce", "gte", 15),
                create_filter("debt_to_equity", "lte", 0.5),
                create_filter("combined_score", "gte", 50),
            ],
            "logic": "AND",
            "sort_by": "roce",
            "sort_order": "desc",
        }
    
    @staticmethod
    def value() -> dict[str, Any]:
        """Value stocks with high upside to fair value."""
        return {
            "name": "Value",
            "description": "Undervalued stocks with significant upside potential",
            "filters": [
                create_filter("upside_pct", "gte", 20),
                create_filter("pe_ratio", "lte", 25),
                create_filter("valuation_score", "gte", 60),
            ],
            "logic": "AND",
            "sort_by": "upside_pct",
            "sort_order": "desc",
        }
    
    @staticmethod
    def quality() -> dict[str, Any]:
        """High quality companies with strong fundamentals."""
        return {
            "name": "Quality",
            "description": "High fundamental and competitive scores with low risk",
            "filters": [
                create_filter("fundamental_score", "gte", 70),
                create_filter("risk_score", "gte", 60),
                create_filter("roe", "gte", 15),
                create_filter("debt_to_equity", "lte", 1.0),
            ],
            "logic": "AND",
            "sort_by": "fundamental_score",
            "sort_order": "desc",
        }
    
    @staticmethod
    def turnaround() -> dict[str, Any]:
        """Potential turnaround candidates."""
        return {
            "name": "Turnaround",
            "description": "Lower scores but with improving trends",
            "filters": [
                create_filter("combined_score", "between", [35, 60]),
                create_filter("forecast_score", "gte", 55),  # Positive momentum
                create_filter("upside_pct", "gte", 30),
            ],
            "logic": "AND",
            "sort_by": "upside_pct",
            "sort_order": "desc",
        }
    
    @staticmethod
    def low_risk() -> dict[str, Any]:
        """Low risk investments."""
        return {
            "name": "Low Risk",
            "description": "Conservative picks with high risk scores",
            "filters": [
                create_filter("risk_score", "gte", 75),
                create_filter("promoter_holding", "gte", 50),
                create_filter("promoter_pledge", "lte", 5),
                create_filter("debt_to_equity", "lte", 0.5),
            ],
            "logic": "AND",
            "sort_by": "risk_score",
            "sort_order": "desc",
        }
    
    @staticmethod
    def high_momentum() -> dict[str, Any]:
        """High momentum stocks."""
        return {
            "name": "High Momentum",
            "description": "Stocks with strong forecast and momentum scores",
            "filters": [
                create_filter("forecast_score", "gte", 65),
                create_filter("combined_score", "gte", 55),
            ],
            "logic": "AND",
            "sort_by": "forecast_score",
            "sort_order": "desc",
        }
    
    @staticmethod
    def dividend_yield() -> dict[str, Any]:
        """High dividend yield stocks."""
        return {
            "name": "Dividend Yield",
            "description": "Stocks with attractive dividend yields",
            "filters": [
                create_filter("combined_score", "gte", 50),
                create_filter("fcf_positive", "eq", True),
                create_filter("debt_to_equity", "lte", 1.0),
            ],
            "logic": "AND",
            "sort_by": "combined_score",
            "sort_order": "desc",
        }
    
    @staticmethod
    def small_cap_gems() -> dict[str, Any]:
        """Quality small cap stocks."""
        return {
            "name": "Small Cap Gems",
            "description": "Quality small caps with growth potential",
            "filters": [
                create_filter("market_cap", "lte", 50_000_000_000),  # < 5000 Cr
                create_filter("market_cap", "gte", 5_000_000_000),   # > 500 Cr
                create_filter("roce", "gte", 15),
                create_filter("revenue_cagr_3y", "gte", 15),
                create_filter("combined_score", "gte", 55),
            ],
            "logic": "AND",
            "sort_by": "combined_score",
            "sort_order": "desc",
        }
    
    @staticmethod
    def get_preset(name: str) -> dict[str, Any] | None:
        """Get a specific preset by name."""
        presets = ScreenPresets.get_all_presets()
        return presets.get(name)
    
    @staticmethod
    def list_presets() -> list[dict[str, str]]:
        """List all available presets with descriptions."""
        result = []
        for key, preset in ScreenPresets.get_all_presets().items():
            result.append({
                "key": key,
                "name": preset["name"],
                "description": preset["description"],
            })
        return result
