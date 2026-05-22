"""
Combined Investment Score calculator.

Computes the final weighted score from all five pillars.
"""

import json
import logging
from datetime import datetime
from typing import Any

from equity_analyzer.config import get_settings
from equity_analyzer.scoring.scorer import Scorer


logger = logging.getLogger(__name__)


class CombinedScoreCalculator:
    """
    Calculate Combined Investment Score from five pillars.
    
    Formula:
    Combined Score = (0.30 × Fundamental Score)
                   + (0.20 × Competitive Score)
                   + (0.20 × Risk Score)
                   + (0.20 × Valuation Score)
                   + (0.10 × Forecast Score)
    """
    
    def __init__(self):
        self.settings = get_settings()
        self.scorer = Scorer()
        
        # Load weights from config
        self.weights = {
            "fundamental": self.settings.weights.fundamental,
            "competitive": self.settings.weights.competitive,
            "risk": self.settings.weights.risk,
            "valuation": self.settings.weights.valuation,
            "forecast": self.settings.weights.forecast,
        }
    
    def calculate(
        self,
        pillar_scores: dict[str, float],
        data_completeness: float = 100.0,
        data_confidence: str = "HIGH",
    ) -> dict[str, Any]:
        """
        Calculate combined investment score.
        
        Args:
            pillar_scores: Dictionary with keys: fundamental, competitive, risk, valuation, forecast
            data_completeness: Data completeness score (0-100)
            data_confidence: Data confidence flag (HIGH/MEDIUM/LOW)
        
        Returns:
            Comprehensive result with score, breakdown, and rating
        """
        result = {
            "combined_score": 0,
            "pillar_scores": pillar_scores.copy(),
            "pillar_contributions": {},
            "weights_used": self.weights.copy(),
            "calculation_math": [],
            "data_completeness": data_completeness,
            "data_confidence": data_confidence,
            "rating": {},
            "calculated_at": datetime.utcnow().isoformat() + "Z",
        }
        
        # Validate pillar scores
        for pillar in ["fundamental", "competitive", "risk", "valuation", "forecast"]:
            if pillar not in pillar_scores:
                pillar_scores[pillar] = 50.0  # Default neutral
                result["calculation_math"].append(f"Missing {pillar} score, using default 50")
        
        # Calculate weighted sum
        combined, contributions = self.scorer.composite_score(
            pillar_scores,
            self.weights,
        )
        
        result["pillar_contributions"] = contributions
        
        # Document math
        for pillar, weight in self.weights.items():
            score = pillar_scores.get(pillar, 50)
            contribution = contributions.get(pillar, 0)
            result["calculation_math"].append(
                f"{pillar.capitalize()}: {score:.1f} × {weight:.2f} = {contribution:.2f}"
            )
        
        result["calculation_math"].append(f"Combined Score = {combined:.1f}")
        
        # Apply data quality adjustment
        if data_completeness < 85:
            penalty = (85 - data_completeness) * 0.1
            combined = max(0, combined - penalty)
            result["calculation_math"].append(
                f"Data completeness penalty: -{penalty:.1f} (completeness={data_completeness:.0f}%)"
            )
        
        result["combined_score"] = round(combined, 1)
        
        # Determine rating
        result["rating"] = self._determine_rating(
            combined,
            data_confidence,
        )
        
        return result
    
    def _determine_rating(
        self,
        score: float,
        data_confidence: str,
    ) -> dict[str, Any]:
        """Determine rating based on score and confidence."""
        ratings = self.settings.ratings
        
        # Find matching rating
        if score >= ratings.strong_buy.min:
            rating = ratings.strong_buy
            category = "strong_buy"
        elif score >= ratings.buy.min:
            rating = ratings.buy
            category = "buy"
        elif score >= ratings.hold.min:
            rating = ratings.hold
            category = "hold"
        elif score >= ratings.avoid.min:
            rating = ratings.avoid
            category = "avoid"
        else:
            rating = ratings.high_risk
            category = "high_risk"
        
        result = {
            "category": category,
            "label": rating.label,
            "emoji": rating.emoji,
            "score_range": f"{rating.min}-{rating.max}",
        }
        
        # Can't be Strong Buy with low confidence
        if category == "strong_buy" and data_confidence == "LOW":
            result = {
                "category": "buy",
                "label": "Buy (Confidence Limited)",
                "emoji": "⭐⭐⭐⭐",
                "score_range": "65-79",
                "note": "Downgraded from Strong Buy due to low data confidence",
            }
        
        return result
    
    def generate_rationale(
        self,
        pillar_analyses: dict[str, dict[str, Any]],
        rating: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Generate human-readable rationale for the rating.
        
        Args:
            pillar_analyses: Full analysis results from each pillar
            rating: Rating dictionary
        
        Returns:
            Rationale with one-liner, positives, risks, and assumptions
        """
        result = {
            "one_liner": "",
            "top_positives": [],
            "top_risks": [],
            "key_assumptions": [],
        }
        
        # Collect all positives and warnings
        all_positives = []
        all_risks = []
        
        for pillar, analysis in pillar_analyses.items():
            all_positives.extend(analysis.get("positives", []))
            all_risks.extend(analysis.get("warnings", []))
        
        # Take top 3 of each
        result["top_positives"] = all_positives[:3]
        result["top_risks"] = all_risks[:3]
        
        # Generate one-liner based on rating
        category = rating.get("category", "hold")
        
        if category == "strong_buy":
            result["one_liner"] = "Strong fundamentals, attractive valuation, and manageable risks make this a compelling investment."
        elif category == "buy":
            result["one_liner"] = "Solid business with reasonable valuation; suitable for long-term investors."
        elif category == "hold":
            result["one_liner"] = "Fair valuation with balanced risks; hold existing positions."
        elif category == "avoid":
            result["one_liner"] = "Elevated risks or stretched valuation; better opportunities elsewhere."
        else:
            result["one_liner"] = "Significant risks identified; avoid or conduct deep due diligence."
        
        # Key assumptions
        result["key_assumptions"] = [
            "Analysis based on latest available financial data",
            "Peer comparison using current industry classification",
            "DCF assumes stable macroeconomic conditions",
        ]
        
        return result
    
    def get_score_breakdown_display(
        self,
        result: dict[str, Any],
    ) -> str:
        """
        Generate formatted score breakdown for display.
        
        Args:
            result: Result from calculate()
        
        Returns:
            Formatted markdown string
        """
        lines = ["## Score Breakdown\n"]
        
        scores = result.get("pillar_scores", {})
        contributions = result.get("pillar_contributions", {})
        weights = result.get("weights_used", {})
        
        lines.append("| Pillar | Score | Weight | Contribution |")
        lines.append("|--------|-------|--------|--------------|")
        
        for pillar in ["fundamental", "competitive", "risk", "valuation", "forecast"]:
            score = scores.get(pillar, 0)
            weight = weights.get(pillar, 0)
            contrib = contributions.get(pillar, 0)
            
            lines.append(
                f"| {pillar.capitalize()} | {score:.1f} | {weight:.0%} | {contrib:.2f} |"
            )
        
        lines.append(f"\n**Combined Score: {result.get('combined_score', 0):.1f}**")
        
        rating = result.get("rating", {})
        lines.append(f"\n**Rating: {rating.get('emoji', '')} {rating.get('label', '')}**")
        
        return "\n".join(lines)
