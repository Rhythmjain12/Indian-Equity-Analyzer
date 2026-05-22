"""
Rating assignment with detailed rationale.
"""

import logging
from typing import Any

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class RatingAssigner:
    """
    Assign ratings with detailed rationale, positives, and risks.
    
    Rating Buckets:
    - 80-100: ⭐⭐⭐⭐⭐ Strong Buy
    - 65-79:  ⭐⭐⭐⭐ Buy
    - 50-64:  ⭐⭐⭐ Hold
    - 35-49:  ⭐ Avoid
    - <35:    ❌ High Risk
    """
    
    def __init__(self):
        self.settings = get_settings()
    
    def assign_rating(
        self,
        combined_score: float,
        pillar_scores: dict[str, float],
        pillar_analyses: dict[str, dict[str, Any]],
        data_confidence: str = "HIGH",
    ) -> dict[str, Any]:
        """
        Assign a rating with full rationale.
        
        Args:
            combined_score: Combined investment score
            pillar_scores: Individual pillar scores
            pillar_analyses: Full analysis results from each pillar
            data_confidence: Data confidence flag
        
        Returns:
            Complete rating with rationale
        """
        ratings = self.settings.ratings
        
        # Determine base rating
        if combined_score >= ratings.strong_buy.min:
            base_rating = {
                "category": "strong_buy",
                "label": ratings.strong_buy.label,
                "emoji": ratings.strong_buy.emoji,
                "score_range": f"{ratings.strong_buy.min}-{ratings.strong_buy.max}",
            }
        elif combined_score >= ratings.buy.min:
            base_rating = {
                "category": "buy",
                "label": ratings.buy.label,
                "emoji": ratings.buy.emoji,
                "score_range": f"{ratings.buy.min}-{ratings.buy.max}",
            }
        elif combined_score >= ratings.hold.min:
            base_rating = {
                "category": "hold",
                "label": ratings.hold.label,
                "emoji": ratings.hold.emoji,
                "score_range": f"{ratings.hold.min}-{ratings.hold.max}",
            }
        elif combined_score >= ratings.avoid.min:
            base_rating = {
                "category": "avoid",
                "label": ratings.avoid.label,
                "emoji": ratings.avoid.emoji,
                "score_range": f"{ratings.avoid.min}-{ratings.avoid.max}",
            }
        else:
            base_rating = {
                "category": "high_risk",
                "label": ratings.high_risk.label,
                "emoji": ratings.high_risk.emoji,
                "score_range": f"{ratings.high_risk.min}-{ratings.high_risk.max}",
            }
        
        # Apply confidence adjustment
        if base_rating["category"] == "strong_buy" and data_confidence == "LOW":
            base_rating = {
                "category": "buy",
                "label": "Buy (Low Confidence)",
                "emoji": "⭐⭐⭐⭐",
                "score_range": "65-79",
                "downgrade_reason": "Strong Buy downgraded due to low data confidence",
            }
        
        # Generate rationale
        rationale = self._generate_rationale(
            base_rating["category"],
            pillar_scores,
            pillar_analyses,
        )
        
        # Calculate confidence percentage
        confidence_pct = self._calculate_confidence_pct(
            combined_score,
            pillar_scores,
            data_confidence,
        )
        
        return {
            **base_rating,
            "combined_score": combined_score,
            "rationale": rationale["one_liner"],
            "top_positives": rationale["top_positives"],
            "top_risks": rationale["top_risks"],
            "key_assumptions": rationale["key_assumptions"],
            "confidence_pct": confidence_pct,
            "data_confidence": data_confidence,
        }
    
    def _generate_rationale(
        self,
        category: str,
        pillar_scores: dict[str, float],
        pillar_analyses: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Generate detailed rationale."""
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
            if isinstance(analysis, dict):
                # Get positives
                positives = analysis.get("positives", [])
                if isinstance(positives, list):
                    all_positives.extend(positives)
                
                # Get warnings/risks
                warnings = analysis.get("warnings", [])
                if isinstance(warnings, list):
                    all_risks.extend(warnings)
                
                # Also check breakdown
                breakdown = analysis.get("breakdown", {})
                for key, sub_analysis in breakdown.items():
                    if isinstance(sub_analysis, dict):
                        all_positives.extend(sub_analysis.get("positives", []))
                        all_risks.extend(sub_analysis.get("warnings", []))
        
        # Remove duplicates while preserving order
        seen_pos = set()
        unique_positives = []
        for p in all_positives:
            if p not in seen_pos:
                seen_pos.add(p)
                unique_positives.append(p)
        
        seen_risk = set()
        unique_risks = []
        for r in all_risks:
            if r not in seen_risk:
                seen_risk.add(r)
                unique_risks.append(r)
        
        result["top_positives"] = unique_positives[:3]
        result["top_risks"] = unique_risks[:3]
        
        # Generate one-liner based on category and pillar scores
        result["one_liner"] = self._generate_one_liner(category, pillar_scores)
        
        # Key assumptions
        result["key_assumptions"] = [
            "Analysis based on latest available financial data",
            "Peer comparison using current market caps",
            "Fair value estimates assume stable macro conditions",
        ]
        
        return result
    
    def _generate_one_liner(
        self,
        category: str,
        pillar_scores: dict[str, float],
    ) -> str:
        """Generate a single-line rationale."""
        # Identify strongest and weakest pillars
        if pillar_scores:
            strongest = max(pillar_scores.items(), key=lambda x: x[1] or 0)
            weakest = min(pillar_scores.items(), key=lambda x: x[1] or 100)
        else:
            strongest = ("fundamentals", 50)
            weakest = ("risk", 50)
        
        one_liners = {
            "strong_buy": f"Excellent {strongest[0]} ({strongest[1]:.0f}) combined with attractive valuation presents compelling opportunity.",
            "buy": f"Solid {strongest[0]} ({strongest[1]:.0f}) with manageable risks; suitable for long-term investors.",
            "hold": f"Fair value reflects balanced strengths and weaknesses; hold existing positions.",
            "avoid": f"Concerns in {weakest[0]} ({weakest[1]:.0f}) outweigh positives; better opportunities available.",
            "high_risk": f"Significant {weakest[0]} concerns ({weakest[1]:.0f}); requires careful due diligence.",
        }
        
        return one_liners.get(category, "Rating based on comprehensive five-pillar analysis.")
    
    def _calculate_confidence_pct(
        self,
        combined_score: float,
        pillar_scores: dict[str, float],
        data_confidence: str,
    ) -> int:
        """
        Calculate confidence percentage for the rating.
        
        Based on:
        - How close the score is to threshold boundaries
        - Consistency across pillars
        - Data quality
        """
        import numpy as np
        
        base_confidence = 70
        
        # Score distance from boundaries
        # If close to a boundary, confidence is lower
        boundaries = [35, 50, 65, 80]
        min_distance = min(abs(combined_score - b) for b in boundaries)
        
        if min_distance < 5:
            base_confidence -= 15
        elif min_distance < 10:
            base_confidence -= 5
        else:
            base_confidence += 5
        
        # Pillar consistency
        if pillar_scores:
            scores = [s for s in pillar_scores.values() if s is not None]
            if scores:
                std = np.std(scores)
                if std < 10:
                    base_confidence += 10  # Very consistent
                elif std > 25:
                    base_confidence -= 10  # Highly variable
        
        # Data confidence adjustment
        if data_confidence == "HIGH":
            base_confidence += 10
        elif data_confidence == "LOW":
            base_confidence -= 15
        
        return max(30, min(95, int(base_confidence)))
    
    def get_rating_summary_display(
        self,
        rating: dict[str, Any],
    ) -> str:
        """Generate formatted rating display."""
        lines = [
            f"## {rating.get('emoji', '')} {rating.get('label', 'Unknown')}",
            "",
            f"**Score:** {rating.get('combined_score', 0):.1f} ({rating.get('score_range', '')})",
            f"**Confidence:** {rating.get('confidence_pct', 0)}%",
            "",
            f"*{rating.get('rationale', '')}*",
            "",
        ]
        
        positives = rating.get("top_positives", [])
        if positives:
            lines.append("### ✅ Key Positives")
            for p in positives:
                lines.append(f"- {p}")
            lines.append("")
        
        risks = rating.get("top_risks", [])
        if risks:
            lines.append("### ⚠️ Key Risks")
            for r in risks:
                lines.append(f"- {r}")
            lines.append("")
        
        assumptions = rating.get("key_assumptions", [])
        if assumptions:
            lines.append("### 📋 Key Assumptions")
            for a in assumptions:
                lines.append(f"- {a}")
        
        return "\n".join(lines)
