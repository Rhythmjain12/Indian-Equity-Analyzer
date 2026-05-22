"""
Derived metrics calculator for financial analysis.

Computes metrics like Piotroski F-Score, Altman Z-Score, and growth rates.
"""

import logging
from typing import Any

import numpy as np


logger = logging.getLogger(__name__)


class DerivedMetricsCalculator:
    """
    Calculates derived financial metrics from raw data.
    
    Metrics include:
    - Piotroski F-Score (0-9)
    - Altman Z-Score
    - Revenue/EBITDA CAGR
    - Free Cash Flow metrics
    - Quality indicators
    """
    
    def calculate_piotroski_f_score(
        self,
        current_year: dict[str, Any],
        previous_year: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Calculate Piotroski F-Score (0-9).
        
        Components:
        1. ROA positive (1 point)
        2. CFO positive (1 point)
        3. ROA increase (1 point)
        4. CFO > Net Income (1 point)
        5. Long-term debt decrease (1 point)
        6. Current ratio increase (1 point)
        7. No new shares issued (1 point)
        8. Gross margin increase (1 point)
        9. Asset turnover increase (1 point)
        """
        score = 0
        breakdown = {
            "roa_positive": False,
            "cfo_positive": False,
            "roa_increase": False,
            "accrual_quality": False,
            "leverage_decrease": False,
            "liquidity_increase": False,
            "no_dilution": False,
            "margin_increase": False,
            "turnover_increase": False,
        }
        
        # 1. ROA positive
        roa = current_year.get("roa") or current_year.get("roe", 0)
        if roa and roa > 0:
            score += 1
            breakdown["roa_positive"] = True
        
        # 2. CFO positive
        cfo = current_year.get("cfo", 0)
        if cfo and cfo > 0:
            score += 1
            breakdown["cfo_positive"] = True
        
        # 3. ROA increase
        prev_roa = previous_year.get("roa") or previous_year.get("roe", 0)
        if roa and prev_roa and roa > prev_roa:
            score += 1
            breakdown["roa_increase"] = True
        
        # 4. Accrual quality (CFO > Net Income)
        net_income = current_year.get("net_profit", 0)
        if cfo and net_income and cfo > net_income:
            score += 1
            breakdown["accrual_quality"] = True
        
        # 5. Leverage decrease (debt/equity decrease)
        current_de = current_year.get("debt_to_equity", 0)
        prev_de = previous_year.get("debt_to_equity", 0)
        if current_de is not None and prev_de is not None:
            if current_de < prev_de or (current_de == 0 and prev_de == 0):
                score += 1
                breakdown["leverage_decrease"] = True
        
        # 6. Liquidity increase (current ratio)
        current_cr = current_year.get("current_ratio", 0)
        prev_cr = previous_year.get("current_ratio", 0)
        if current_cr and prev_cr and current_cr > prev_cr:
            score += 1
            breakdown["liquidity_increase"] = True
        
        # 7. No new shares issued (simplified - assume no dilution)
        # In a full implementation, would check shares outstanding
        current_shares = current_year.get("shares_outstanding", 1)
        prev_shares = previous_year.get("shares_outstanding", 1)
        if current_shares and prev_shares and current_shares <= prev_shares * 1.01:
            score += 1
            breakdown["no_dilution"] = True
        
        # 8. Gross margin increase
        current_margin = current_year.get("ebitda_margin") or current_year.get("gross_margin", 0)
        prev_margin = previous_year.get("ebitda_margin") or previous_year.get("gross_margin", 0)
        if current_margin and prev_margin and current_margin > prev_margin:
            score += 1
            breakdown["margin_increase"] = True
        
        # 9. Asset turnover increase
        current_turnover = current_year.get("asset_turnover", 0)
        prev_turnover = previous_year.get("asset_turnover", 0)
        if current_turnover and prev_turnover and current_turnover > prev_turnover:
            score += 1
            breakdown["turnover_increase"] = True
        
        return {
            "f_score": score,
            "max_score": 9,
            "breakdown": breakdown,
            "interpretation": self._interpret_f_score(score),
        }
    
    def _interpret_f_score(self, score: int) -> str:
        """Interpret Piotroski F-Score."""
        if score >= 8:
            return "Strong fundamentals"
        elif score >= 6:
            return "Good fundamentals"
        elif score >= 4:
            return "Average fundamentals"
        elif score >= 2:
            return "Weak fundamentals"
        else:
            return "Very weak fundamentals"
    
    def calculate_altman_z_score(
        self,
        data: dict[str, Any],
        company_type: str = "manufacturing",
    ) -> dict[str, Any]:
        """
        Calculate Altman Z-Score for bankruptcy prediction.
        
        For manufacturing companies:
        Z = 1.2*A + 1.4*B + 3.3*C + 0.6*D + 1.0*E
        
        Where:
        A = Working Capital / Total Assets
        B = Retained Earnings / Total Assets
        C = EBIT / Total Assets
        D = Market Value of Equity / Total Liabilities
        E = Sales / Total Assets
        """
        total_assets = data.get("total_assets", 0)
        
        if not total_assets or total_assets <= 0:
            return {
                "z_score": None,
                "components": {},
                "interpretation": "Insufficient data",
            }
        
        working_capital = data.get("working_capital", 0) or 0
        retained_earnings = data.get("retained_earnings") or (
            data.get("total_equity", 0) - data.get("share_capital", 0)
        ) or 0
        ebit = data.get("ebit") or data.get("ebitda", 0) or 0
        market_cap = data.get("market_cap", 0) or 0
        total_liabilities = data.get("total_liabilities", 0) or 0
        revenue = data.get("revenue", 0) or 0
        
        # Calculate components
        a = working_capital / total_assets if total_assets else 0
        b = retained_earnings / total_assets if total_assets else 0
        c = ebit / total_assets if total_assets else 0
        d = market_cap / total_liabilities if total_liabilities else 0
        e = revenue / total_assets if total_assets else 0
        
        # Calculate Z-Score
        if company_type == "manufacturing":
            z_score = 1.2 * a + 1.4 * b + 3.3 * c + 0.6 * d + 1.0 * e
        else:
            # Non-manufacturing version
            z_score = 6.56 * a + 3.26 * b + 6.72 * c + 1.05 * d
        
        return {
            "z_score": round(z_score, 2),
            "components": {
                "working_capital_ratio": round(a, 4),
                "retained_earnings_ratio": round(b, 4),
                "ebit_ratio": round(c, 4),
                "market_equity_ratio": round(d, 4),
                "asset_turnover": round(e, 4),
            },
            "interpretation": self._interpret_z_score(z_score, company_type),
        }
    
    def _interpret_z_score(self, z_score: float, company_type: str) -> str:
        """Interpret Altman Z-Score."""
        if company_type == "manufacturing":
            if z_score > 2.99:
                return "Safe zone - Low bankruptcy risk"
            elif z_score >= 1.81:
                return "Grey zone - Moderate risk"
            else:
                return "Distress zone - High bankruptcy risk"
        else:
            if z_score > 2.60:
                return "Safe zone - Low bankruptcy risk"
            elif z_score >= 1.10:
                return "Grey zone - Moderate risk"
            else:
                return "Distress zone - High bankruptcy risk"
    
    def calculate_cagr(
        self,
        values: list[float | None],
        years: int | None = None,
    ) -> float | None:
        """
        Calculate Compound Annual Growth Rate.
        
        Args:
            values: List of values from oldest to newest
            years: Number of years (default: len(values) - 1)
        
        Returns:
            CAGR as percentage
        """
        # Filter out None and non-positive values
        valid_values = [v for v in values if v is not None and v > 0]
        
        if len(valid_values) < 2:
            return None
        
        start_value = valid_values[0]
        end_value = valid_values[-1]
        
        if years is None:
            years = len(valid_values) - 1
        
        if years <= 0:
            return None
        
        try:
            cagr = ((end_value / start_value) ** (1 / years) - 1) * 100
            return round(cagr, 2)
        except (ValueError, ZeroDivisionError):
            return None
    
    def calculate_fcf_metrics(
        self,
        data: dict[str, Any],
    ) -> dict[str, float | None]:
        """
        Calculate Free Cash Flow related metrics.
        
        Returns:
            Dictionary with FCF, FCF margin, FCF yield
        """
        cfo = data.get("cfo", 0) or 0
        capex = abs(data.get("capex", 0) or 0)
        revenue = data.get("revenue", 0) or 0
        market_cap = data.get("market_cap", 0) or 0
        
        fcf = cfo - capex
        
        fcf_margin = (fcf / revenue * 100) if revenue else None
        fcf_yield = (fcf / market_cap * 100) if market_cap else None
        
        return {
            "fcf": fcf,
            "fcf_margin": round(fcf_margin, 2) if fcf_margin else None,
            "fcf_yield": round(fcf_yield, 2) if fcf_yield else None,
        }
    
    def calculate_quality_indicators(
        self,
        current: dict[str, Any],
        historical: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Calculate quality indicators.
        
        Checks for:
        - Accrual quality (CFO vs Net Profit)
        - Earnings consistency
        - ROCE stability
        """
        indicators = {
            "accrual_quality": "unknown",
            "earnings_consistency": "unknown",
            "roce_stability": "unknown",
            "warnings": [],
        }
        
        # Accrual quality
        cfo = current.get("cfo")
        net_profit = current.get("net_profit")
        
        if cfo is not None and net_profit is not None:
            if cfo >= net_profit:
                indicators["accrual_quality"] = "good"
            elif cfo >= net_profit * 0.7:
                indicators["accrual_quality"] = "moderate"
            else:
                indicators["accrual_quality"] = "poor"
                indicators["warnings"].append("CFO significantly below Net Profit")
        
        # Check historical CFO vs Net Profit
        cfo_issues_count = 0
        for h in historical[:3]:  # Last 3 years
            h_cfo = h.get("cfo")
            h_np = h.get("net_profit")
            if h_cfo is not None and h_np is not None:
                if h_cfo < h_np:
                    cfo_issues_count += 1
        
        if cfo_issues_count >= 2:
            indicators["warnings"].append("CFO < Net Profit for 2+ years")
        
        # Earnings consistency
        profits = [h.get("net_profit") for h in historical if h.get("net_profit") is not None]
        if len(profits) >= 3:
            positive_years = sum(1 for p in profits if p > 0)
            if positive_years == len(profits):
                indicators["earnings_consistency"] = "consistent"
            elif positive_years >= len(profits) * 0.7:
                indicators["earnings_consistency"] = "mostly consistent"
            else:
                indicators["earnings_consistency"] = "volatile"
        
        # ROCE stability
        roces = [h.get("roce") for h in historical if h.get("roce") is not None]
        if len(roces) >= 3:
            cv = np.std(roces) / np.mean(roces) if np.mean(roces) > 0 else float("inf")
            if cv < 0.2:
                indicators["roce_stability"] = "stable"
            elif cv < 0.4:
                indicators["roce_stability"] = "moderate"
            else:
                indicators["roce_stability"] = "volatile"
        
        return indicators
    
    def calculate_all_derived_metrics(
        self,
        current_data: dict[str, Any],
        historical_data: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Calculate all derived metrics for a stock.
        
        Args:
            current_data: Current period data
            historical_data: List of historical periods (newest first)
        
        Returns:
            Dictionary with all derived metrics
        """
        metrics = {}
        
        # Piotroski F-Score
        if historical_data:
            f_score_result = self.calculate_piotroski_f_score(
                current_data,
                historical_data[0] if historical_data else {},
            )
            metrics["piotroski_f_score"] = f_score_result["f_score"]
            metrics["piotroski_breakdown"] = f_score_result["breakdown"]
        
        # Altman Z-Score
        z_score_result = self.calculate_altman_z_score(current_data)
        metrics["altman_z_score"] = z_score_result["z_score"]
        metrics["altman_interpretation"] = z_score_result["interpretation"]
        
        # Revenue CAGR
        revenues = [current_data.get("revenue")] + [
            h.get("revenue") for h in historical_data
        ]
        revenues = list(reversed(revenues))  # Oldest to newest
        
        metrics["revenue_cagr_3y"] = self.calculate_cagr(revenues[-4:])
        metrics["revenue_cagr_5y"] = self.calculate_cagr(revenues[-6:])
        
        # FCF metrics
        fcf_metrics = self.calculate_fcf_metrics(current_data)
        metrics.update(fcf_metrics)
        
        # Quality indicators
        quality = self.calculate_quality_indicators(current_data, historical_data)
        metrics["quality_indicators"] = quality
        
        return metrics
