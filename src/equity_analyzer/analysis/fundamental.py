"""
Fundamental Analysis Engine (30% weight).

Analyzes company fundamentals including:
- Revenue growth and profitability
- Return metrics (ROE, ROCE, ROIC)
- Cash flow quality
- Financial health (leverage, coverage)
- Piotroski F-Score & Altman Z-Score
"""

import logging
from typing import Any

import numpy as np

from equity_analyzer.config import get_settings
from equity_analyzer.features.derived_metrics import DerivedMetricsCalculator
from equity_analyzer.features.peer_selection import PeerSelector


logger = logging.getLogger(__name__)


class FundamentalAnalyzer:
    """
    Fundamental Analysis Engine.
    
    Weight: 30% of combined score
    
    Metrics analyzed:
    - Revenue CAGR (3Y, 5Y)
    - EBITDA margin & trend
    - ROE, ROCE, ROIC
    - CFO vs Net Profit (accrual quality)
    - Free Cash Flow & FCF margin
    - Debt/Equity, Net Debt/EBITDA
    - Interest Coverage
    - Piotroski F-Score
    - Altman Z-Score
    """
    
    WEIGHT = 0.30
    
    def __init__(self):
        self.settings = get_settings()
        self.metrics_calculator = DerivedMetricsCalculator()
        self.peer_selector = PeerSelector()
    
    def analyze(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Perform fundamental analysis on a stock.
        
        Args:
            stock_data: Current stock data
            historical_data: Historical financial data (5+ years preferred)
            peers: List of peer companies for comparison
        
        Returns:
            Analysis result with score breakdown
        """
        analysis = {
            "score": 0,
            "max_score": 100,
            "metrics": {},
            "peer_comparison": {},
            "breakdown": {},
            "warnings": [],
            "positives": [],
        }
        
        # Calculate derived metrics
        derived = self.metrics_calculator.calculate_all_derived_metrics(
            stock_data,
            historical_data,
        )
        
        analysis["metrics"] = derived
        
        # Component scores (each out of 100, then weighted)
        component_scores = {}
        
        # 1. Growth Score (20% of fundamental)
        growth_score = self._score_growth(stock_data, historical_data, peers)
        component_scores["growth"] = growth_score
        
        # 2. Profitability Score (25% of fundamental)
        profitability_score = self._score_profitability(stock_data, peers)
        component_scores["profitability"] = profitability_score
        
        # 3. Return Metrics Score (20% of fundamental)
        returns_score = self._score_returns(stock_data, peers)
        component_scores["returns"] = returns_score
        
        # 4. Cash Flow Quality Score (15% of fundamental)
        cashflow_score = self._score_cashflow_quality(stock_data, historical_data)
        component_scores["cashflow"] = cashflow_score
        
        # 5. Financial Health Score (20% of fundamental)
        health_score = self._score_financial_health(stock_data, derived, historical_data)
        component_scores["financial_health"] = health_score
        
        # Calculate weighted fundamental score
        weights = {
            "growth": 0.20,
            "profitability": 0.25,
            "returns": 0.20,
            "cashflow": 0.15,
            "financial_health": 0.20,
        }
        
        total_score = sum(
            component_scores[k]["score"] * weights[k]
            for k in component_scores
        )
        
        # Apply penalties
        penalties = self._calculate_penalties(stock_data, historical_data, derived)
        total_score = max(0, total_score - penalties["total_penalty"])
        
        analysis["score"] = round(total_score, 1)
        analysis["breakdown"] = component_scores
        analysis["penalties"] = penalties
        
        # Collect positives and warnings
        for key, comp in component_scores.items():
            analysis["positives"].extend(comp.get("positives", []))
            analysis["warnings"].extend(comp.get("warnings", []))
        
        analysis["warnings"].extend(penalties.get("warnings", []))
        
        return analysis
    
    def _score_growth(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score revenue and earnings growth."""
        result = {
            "score": 50,  # Default to neutral
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        # Calculate CAGRs
        # Historical is sorted Ascending (Oldest -> Newest) by pipeline
        hist_revs = [h.get("revenue") for h in historical if h.get("revenue")]
        current_rev = data.get("revenue")
        
        # Combine: Historical + Current
        revenues = hist_revs
        if current_rev:
             # Prevent duplicate if current year is already in historical
             if not revenues or abs(revenues[-1] - current_rev) > 1: # Diff > 1 to allow rounding diffs
                 revenues.append(current_rev)
                 
        # Ensure we have enough data points
        if not revenues:
             return result
             
        # List is now Oldest -> Newest (Ascending)
        # CAGR needs [Old, ..., New]
        
        # Calculate 3Y CAGR (needs 4 points: Y-3, Y-2, Y-1, Y-0)
        cagr_3y = None
        if len(revenues) >= 4:
            cagr_3y = self.metrics_calculator.calculate_cagr(revenues[-4:])
            
        # Calculate 5Y CAGR (needs 6 points)
        cagr_5y = None
        if len(revenues) >= 6:
            cagr_5y = self.metrics_calculator.calculate_cagr(revenues[-6:])
        
        result["components"]["revenue_cagr_3y"] = cagr_3y
        result["components"]["revenue_cagr_5y"] = cagr_5y
        
        # Get peer percentiles
        peer_cagrs = []
        for peer in peers:
            peer_rev = [peer.get("revenue")] if isinstance(peer, dict) else []
            if peer_rev and peer_rev[0]:
                peer_cagrs.append(peer_rev[0])
        
        # Score based on absolute and relative performance
        growth_points = 50  # Start at median
        
        if cagr_3y is not None:
            if cagr_3y > 25:
                growth_points += 30
                result["positives"].append(f"Strong 3Y revenue CAGR: {cagr_3y:.1f}%")
            elif cagr_3y > 15:
                growth_points += 20
                result["positives"].append(f"Good 3Y revenue CAGR: {cagr_3y:.1f}%")
            elif cagr_3y > 8:
                growth_points += 10
            elif cagr_3y < 0:
                growth_points -= 20
                result["warnings"].append(f"Negative 3Y revenue CAGR: {cagr_3y:.1f}%")
        
        # Bonus for consistent growth
        if cagr_5y is not None and cagr_3y is not None:
            if cagr_5y > 10 and cagr_3y > 10:
                growth_points += 10
                result["positives"].append("Consistent long-term growth")
        
        result["score"] = min(100, max(0, growth_points))
        
        return result
    
    def _score_profitability(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score profitability metrics."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        ebitda_margin = data.get("ebitda_margin")
        net_margin = data.get("net_margin")
        
        result["components"]["ebitda_margin"] = ebitda_margin
        result["components"]["net_margin"] = net_margin
        
        # Get peer margins for comparison
        peer_margins = [p.get("ebitda_margin") for p in peers if p.get("ebitda_margin")]
        
        profit_points = 50
        
        if ebitda_margin is not None:
            if ebitda_margin > 30:
                profit_points += 30
                result["positives"].append(f"Excellent EBITDA margin: {ebitda_margin:.1f}%")
            elif ebitda_margin > 20:
                profit_points += 20
                result["positives"].append(f"Good EBITDA margin: {ebitda_margin:.1f}%")
            elif ebitda_margin > 10:
                profit_points += 10
            elif ebitda_margin < 5:
                profit_points -= 20
                result["warnings"].append(f"Low EBITDA margin: {ebitda_margin:.1f}%")
            
            # Compare to peers
            if peer_margins:
                peer_median = np.median(peer_margins)
                if ebitda_margin > peer_median * 1.2:
                    profit_points += 5
                    result["positives"].append("Margin superior to peers")
                elif ebitda_margin < peer_median * 0.8:
                    profit_points -= 5
        
        # Net Margin Score (Crucial for debt-heavy companies)
        if net_margin is not None:
            if net_margin > 20:
                profit_points += 15
                result["positives"].append(f"Excellent Net Margin: {net_margin:.1f}%")
            elif net_margin > 10:
                profit_points += 10
            elif net_margin < 0:
                profit_points -= 30  # Heavy penalty for loss making
                result["warnings"].append(f"Loss Making (Net Margin: {net_margin:.1f}%)")
            elif net_margin < 5:
                 profit_points -= 10
        
        result["score"] = min(100, max(0, profit_points))
        
        return result
    
    def _score_returns(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score return metrics (ROE, ROCE, ROIC)."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        roe = data.get("roe")
        roce = data.get("roce")
        roic = data.get("roic")
        
        result["components"]["roe"] = roe
        result["components"]["roce"] = roce
        result["components"]["roic"] = roic
        
        return_points = 50
        
        # ROCE is often the most important return metric
        if roce is not None:
            if roce > 25:
                return_points += 30
                result["positives"].append(f"Excellent ROCE: {roce:.1f}%")
            elif roce > 18:
                return_points += 20
                result["positives"].append(f"Good ROCE: {roce:.1f}%")
            elif roce > 12:
                return_points += 10
            elif roce < 8:
                return_points -= 20
                result["warnings"].append(f"Low ROCE: {roce:.1f}%")
        
        # ROE bonus
        if roe is not None and roe > 20:
            return_points += 10
            result["positives"].append(f"Strong ROE: {roe:.1f}%")
        
        # Compare to peers
        peer_roces = [p.get("roce") for p in peers if p.get("roce")]
        if peer_roces and roce:
            percentile = self.peer_selector.calculate_peer_percentile(roce, peer_roces)
            if percentile and percentile > 75:
                return_points += 10
        
        result["score"] = min(100, max(0, return_points))
        
        return result
    
    def _score_cashflow_quality(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score cash flow quality (CFO vs Net Profit, FCF)."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        cfo = data.get("cfo")
        net_profit = data.get("net_profit")
        fcf = data.get("fcf")
        
        result["components"]["cfo"] = cfo
        result["components"]["net_profit"] = net_profit
        result["components"]["fcf"] = fcf
        
        cf_points = 50
        
        # Accrual quality
        if cfo is not None and net_profit is not None:
            if net_profit > 0:
                accrual_ratio = cfo / net_profit if net_profit != 0 else 0
                result["components"]["accrual_ratio"] = accrual_ratio
                
                if accrual_ratio >= 1.0:
                    cf_points += 25
                    result["positives"].append("High quality earnings (CFO ≥ Net Profit)")
                elif accrual_ratio >= 0.8:
                    cf_points += 15
                elif accrual_ratio < 0.5:
                    cf_points -= 20
                    result["warnings"].append("Poor accrual quality (CFO << Net Profit)")
        
        # Free Cash Flow
        if fcf is not None:
            if fcf > 0:
                cf_points += 15
                result["positives"].append("Positive Free Cash Flow")
            else:
                cf_points -= 10
                result["warnings"].append("Negative Free Cash Flow")
        
        # Check historical CFO pattern
        cfo_issues = 0
        for h in historical[:3]:
            h_cfo = h.get("cfo")
            h_np = h.get("net_profit")
            if h_cfo is not None and h_np is not None and h_np > 0:
                if h_cfo < h_np:
                    cfo_issues += 1
        
        if cfo_issues >= 2:
            cf_points -= 15
            result["warnings"].append("CFO < Net Profit for 2+ years")
        
        result["score"] = min(100, max(0, cf_points))
        
        return result
    
    def _score_financial_health(
        self,
        data: dict[str, Any],
        derived: dict[str, Any],
        historical: list[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Score financial health using F-Score and Z-Score."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        debt_equity = data.get("debt_to_equity")
        interest_coverage = data.get("interest_coverage")
        f_score = derived.get("piotroski_f_score")
        z_score = derived.get("altman_z_score")
        total_equity = data.get("total_equity")
        
        # Fallback to historical if total_equity missing in snapshot
        if total_equity is None and historical:
            # Historical is sorted Oldest -> Newest
            latest = historical[-1]
            total_equity = latest.get("total_equity")
        
        result["components"]["debt_equity"] = debt_equity
        result["components"]["interest_coverage"] = interest_coverage
        result["components"]["f_score"] = f_score
        result["components"]["z_score"] = z_score
        result["components"]["total_equity"] = total_equity
        
        health_points = 50
        
        # Check for Negative Equity first (Bankrupt/Distressed)
        if total_equity is not None and total_equity < 0:
            health_points = 0
            result["warnings"].append(f"Negative Equity: {total_equity} (Insolvency Risk)")
            result["score"] = 0
            return result
        
        # Debt/Equity
        if debt_equity is not None:
            if debt_equity < 0.3:
                health_points += 20
                result["positives"].append(f"Low leverage: D/E = {debt_equity:.2f}")
            elif debt_equity < 0.7:
                health_points += 10
            elif debt_equity > 2.0:  # Higher threshold
                health_points -= 25
                result["warnings"].append(f"High leverage: D/E = {debt_equity:.2f}")
            elif debt_equity > 1.5:
                health_points -= 15
        
        # Interest Coverage
        if interest_coverage is not None:
            if interest_coverage > 5:
                health_points += 15
                result["positives"].append(f"Strong interest coverage: {interest_coverage:.1f}x")
            elif interest_coverage < 1.5:
                health_points -= 25  # Increased penalty
                result["warnings"].append(f"Critical interest coverage: {interest_coverage:.1f}x")
            elif interest_coverage < 3:
                health_points -= 10
        
        # Piotroski F-Score
        if f_score is not None:
            if f_score >= 7:
                health_points += 15
                result["positives"].append(f"High Piotroski F-Score: {f_score}/9")
            elif f_score <= 3:
                health_points -= 15
                result["warnings"].append(f"Low Piotroski F-Score: {f_score}/9")
        
        # Altman Z-Score
        if z_score is not None:
            if z_score > 2.99:
                health_points += 10
                result["positives"].append(f"Safe Altman Z-Score: {z_score:.2f}")
            elif z_score < 1.81:
                health_points -= 15
                result["warnings"].append(f"Distress Z-Score: {z_score:.2f}")
        
        result["score"] = min(100, max(0, health_points))
        
        return result
    
    def _calculate_penalties(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]],
        derived: dict[str, Any],
    ) -> dict[str, Any]:
        """Calculate penalties for red flags."""
        penalties = {
            "total_penalty": 0,
            "items": [],
            "warnings": [],
        }
        
        # CFO < Net Profit for 2+ years
        cfo_issues = 0
        for h in historical[:3]:
            # Handle None values safely
            cfo = h.get("cfo")
            cfo = cfo if cfo is not None else 0
            
            net_profit = h.get("net_profit")
            net_profit = net_profit if net_profit is not None else 0
            
            if cfo < net_profit:
                cfo_issues += 1
        
        if cfo_issues >= 2:
            penalty = self.settings.penalties.cfo_accrual_penalty
            penalties["total_penalty"] += penalty
            penalties["items"].append({
                "reason": "CFO < Net Profit for 2+ years",
                "penalty": penalty,
            })
            penalties["warnings"].append("Persistent low cash conversion")
        
        # Persistent negative FCF for mature business
        market_cap = data.get("market_cap", 0)
        if market_cap and market_cap > 10_000_000_000:  # > 10,000 Cr
            neg_fcf_years = sum(1 for h in historical[:3] if (h.get("fcf") or 0) < 0)
            if neg_fcf_years >= 2:
                penalty = self.settings.penalties.negative_fcf_penalty
                penalties["total_penalty"] += penalty
                penalties["items"].append({
                    "reason": "Persistent negative FCF for mature business",
                    "penalty": penalty,
                })
                penalties["warnings"].append("Negative FCF despite maturity")
        
        return penalties
