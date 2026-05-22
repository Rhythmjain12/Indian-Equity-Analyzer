"""
Competitive/Moat Analysis Engine (20% weight).

Analyzes competitive positioning including:
- Relative scale vs peers
- Margin superiority
- ROCE stability
- Qualitative moat indicators
"""

import logging
from typing import Any

import numpy as np

from equity_analyzer.config import get_settings
from equity_analyzer.features.peer_selection import PeerSelector


logger = logging.getLogger(__name__)


class CompetitiveAnalyzer:
    """
    Competitive/Moat Analysis Engine.
    
    Weight: 20% of combined score
    
    Metrics analyzed:
    - Relative scale (revenue, market cap)
    - Margin superiority vs peers
    - ROCE stability (coefficient of variation)
    - Industry concentration
    - Qualitative moat indicators (via Gemini)
    """
    
    WEIGHT = 0.20
    
    def __init__(self):
        self.settings = get_settings()
        self.peer_selector = PeerSelector()
    
    def analyze(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]],
        peers: list[dict[str, Any]],
        qualitative_moat: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Perform competitive analysis on a stock.
        
        Args:
            stock_data: Current stock data
            historical_data: Historical data for stability analysis
            peers: List of peer companies
            qualitative_moat: Optional Gemini-generated moat analysis
        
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
        
        # Component scores
        component_scores = {}
        
        # 1. Relative Scale Score (25%)
        scale_score = self._score_relative_scale(stock_data, peers)
        component_scores["scale"] = scale_score
        
        # 2. Margin Superiority Score (30%)
        margin_score = self._score_margin_superiority(stock_data, peers)
        component_scores["margins"] = margin_score
        
        # 3. ROCE Stability Score (25%)
        stability_score = self._score_roce_stability(stock_data, historical_data, peers)
        component_scores["stability"] = stability_score
        
        # 4. Qualitative Moat Score (20%)
        moat_score = self._score_qualitative_moat(qualitative_moat)
        component_scores["moat"] = moat_score
        
        # Calculate weighted score
        weights = {
            "scale": 0.25,
            "margins": 0.30,
            "stability": 0.25,
            "moat": 0.20,
        }
        
        total_score = sum(
            component_scores[k]["score"] * weights[k]
            for k in component_scores
        )
        
        analysis["score"] = round(total_score, 1)
        analysis["breakdown"] = component_scores
        
        # Record peer comparison
        analysis["peer_comparison"] = self._get_peer_comparison_summary(stock_data, peers)
        
        # Collect positives and warnings
        for key, comp in component_scores.items():
            analysis["positives"].extend(comp.get("positives", []))
            analysis["warnings"].extend(comp.get("warnings", []))
        
        return analysis
    
    def _score_relative_scale(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score based on relative scale vs peers."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        market_cap = data.get("market_cap", 0)
        revenue = data.get("revenue", 0)
        
        if not peers:
            return result
        
        peer_caps = [p.get("market_cap", 0) for p in peers if p.get("market_cap")]
        peer_revenues = [p.get("revenue", 0) for p in peers if p.get("revenue")]
        
        scale_points = 50
        
        # Market cap ranking
        if market_cap and peer_caps:
            cap_percentile = self.peer_selector.calculate_peer_percentile(
                market_cap, peer_caps, higher_is_better=True
            )
            result["components"]["market_cap_percentile"] = cap_percentile
            
            if cap_percentile and cap_percentile > 80:
                scale_points += 25
                result["positives"].append("Market leader in peer group")
            elif cap_percentile and cap_percentile > 60:
                scale_points += 15
            elif cap_percentile and cap_percentile < 30:
                scale_points -= 15
                result["warnings"].append("Smaller scale vs peers")
        
        # Revenue ranking
        if revenue and peer_revenues:
            rev_percentile = self.peer_selector.calculate_peer_percentile(
                revenue, peer_revenues, higher_is_better=True
            )
            result["components"]["revenue_percentile"] = rev_percentile
            
            if rev_percentile and rev_percentile > 75:
                scale_points += 15
                result["positives"].append("Revenue leader in peer group")
        
        result["score"] = min(100, max(0, scale_points))
        
        return result
    
    def _score_margin_superiority(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score based on margin superiority vs peers."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        ebitda_margin = data.get("ebitda_margin")
        net_margin = data.get("net_margin")
        
        if not peers:
            return result
        
        peer_ebitda_margins = [
            p.get("ebitda_margin") for p in peers 
            if p.get("ebitda_margin") is not None
        ]
        peer_net_margins = [
            p.get("net_margin") for p in peers 
            if p.get("net_margin") is not None
        ]
        
        margin_points = 50
        
        # EBITDA margin comparison
        if ebitda_margin is not None and peer_ebitda_margins:
            margin_percentile = self.peer_selector.calculate_peer_percentile(
                ebitda_margin, peer_ebitda_margins, higher_is_better=True
            )
            result["components"]["ebitda_margin_percentile"] = margin_percentile
            
            peer_median = np.median(peer_ebitda_margins)
            margin_premium = (ebitda_margin - peer_median) / peer_median * 100 if peer_median else 0
            result["components"]["margin_premium_pct"] = margin_premium
            
            if margin_percentile > 80:
                margin_points += 30
                result["positives"].append(f"Best-in-class margins ({margin_premium:.0f}% premium)")
            elif margin_percentile > 60:
                margin_points += 15
                result["positives"].append("Above-average margins")
            elif margin_percentile < 30:
                margin_points -= 20
                result["warnings"].append("Below-average margins vs peers")
        
        # Net margin comparison
        if net_margin is not None and peer_net_margins:
            net_percentile = self.peer_selector.calculate_peer_percentile(
                net_margin, peer_net_margins, higher_is_better=True
            )
            result["components"]["net_margin_percentile"] = net_percentile
            
            if net_percentile > 75:
                margin_points += 10
        
        result["score"] = min(100, max(0, margin_points))
        
        return result
    
    def _score_roce_stability(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Score based on ROCE stability over time."""
        result = {
            "score": 50,
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        # Get historical ROCE values
        current_roce = data.get("roce")
        historical_roces = [h.get("roce") for h in historical if h.get("roce") is not None]
        
        if current_roce is not None:
            historical_roces.insert(0, current_roce)
        
        stability_points = 50
        
        if len(historical_roces) >= 3:
            # Calculate coefficient of variation
            mean_roce = np.mean(historical_roces)
            std_roce = np.std(historical_roces)
            cv = std_roce / mean_roce if mean_roce > 0 else float("inf")
            
            result["components"]["roce_mean"] = mean_roce
            result["components"]["roce_std"] = std_roce
            result["components"]["roce_cv"] = cv
            
            if cv < 0.15:
                stability_points += 30
                result["positives"].append(f"Very stable ROCE (CV={cv:.2f})")
            elif cv < 0.25:
                stability_points += 20
                result["positives"].append("Stable ROCE over time")
            elif cv < 0.40:
                stability_points += 10
            elif cv > 0.60:
                stability_points -= 20
                result["warnings"].append(f"Volatile ROCE (CV={cv:.2f})")
            
            # Check for ROCE trend
            if len(historical_roces) >= 3:
                recent_avg = np.mean(historical_roces[:2])
                older_avg = np.mean(historical_roces[2:])
                
                if recent_avg > older_avg * 1.1:
                    stability_points += 10
                    result["positives"].append("Improving ROCE trend")
                elif recent_avg < older_avg * 0.85:
                    stability_points -= 10
                    result["warnings"].append("Declining ROCE trend")
        
        # Compare to peers
        if current_roce is not None and peers:
            peer_roces = [p.get("roce") for p in peers if p.get("roce")]
            if peer_roces:
                roce_percentile = self.peer_selector.calculate_peer_percentile(
                    current_roce, peer_roces, higher_is_better=True
                )
                result["components"]["roce_percentile"] = roce_percentile
                
                if roce_percentile > 75:
                    stability_points += 10
        
        result["score"] = min(100, max(0, stability_points))
        
        return result
    
    def _score_qualitative_moat(
        self,
        moat_data: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Score based on qualitative moat analysis (from Gemini)."""
        result = {
            "score": 50,  # Neutral if no data
            "components": {},
            "positives": [],
            "warnings": [],
        }
        
        if not moat_data:
            result["components"]["moat_type"] = "unknown"
            result["warnings"].append("Qualitative moat data unavailable")
            return result
        
        moat_type = moat_data.get("moat", "unknown")
        confidence = moat_data.get("confidence_pct", 0)
        evidence = moat_data.get("evidence", [])
        
        result["components"]["moat_type"] = moat_type
        result["components"]["moat_confidence"] = confidence
        
        moat_points = 50
        
        # Score based on moat type
        moat_scores = {
            "wide": 40,
            "narrow": 25,
            "none": -10,
            "unknown": 0,
        }
        
        moat_adjustment = moat_scores.get(moat_type.lower(), 0)
        moat_points += moat_adjustment
        
        if moat_type.lower() == "wide":
            result["positives"].append("Wide competitive moat identified")
        elif moat_type.lower() == "narrow":
            result["positives"].append("Narrow competitive moat")
        elif moat_type.lower() == "none":
            result["warnings"].append("No significant moat identified")
        
        # Adjust based on confidence
        if confidence < 50:
            moat_points = 50 + (moat_adjustment * 0.5)  # Reduce impact if low confidence
            result["warnings"].append(f"Low confidence moat assessment ({confidence}%)")
        
        # Evidence count affects score
        if len(evidence) >= 3:
            moat_points += 10
            result["positives"].append("Strong evidence base for moat")
        
        result["score"] = min(100, max(0, moat_points))
        
        return result
    
    def _get_peer_comparison_summary(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Create a summary of peer comparison metrics."""
        if not peers:
            return {"peer_count": 0, "metrics": {}}
        
        summary = {
            "peer_count": len(peers),
            "peer_tickers": [p.get("ticker") for p in peers[:10]],
            "metrics": {},
        }
        
        # Key metrics to compare
        metrics = ["market_cap", "revenue", "ebitda_margin", "roce", "roe"]
        
        for metric in metrics:
            subject_value = data.get(metric)
            peer_values = [p.get(metric) for p in peers if p.get(metric) is not None]
            
            if peer_values:
                summary["metrics"][metric] = {
                    "subject": subject_value,
                    "peer_median": float(np.median(peer_values)),
                    "peer_min": float(min(peer_values)),
                    "peer_max": float(max(peer_values)),
                    "percentile": self.peer_selector.calculate_peer_percentile(
                        subject_value, peer_values
                    ) if subject_value is not None else None,
                }
        
        return summary
