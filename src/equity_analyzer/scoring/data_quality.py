"""
Data quality assessment for completeness and confidence scoring.
"""

import logging
from typing import Any

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class DataQualityAssessor:
    """
    Assess data quality including completeness and confidence.
    
    Computes:
    - Data Completeness Score (0-100): % of required metrics fetched
    - Data Confidence Flag: HIGH / MEDIUM / LOW
    """
    
    def __init__(self):
        self.settings = get_settings()
        
        # Required metrics by category
        self.required_metrics = {
            "fundamental": [
                "revenue", "ebitda", "net_profit", "eps",
                "cfo", "fcf", "total_assets", "total_equity",
                "total_debt", "roe", "roce", "ebitda_margin",
                "debt_to_equity", "interest_coverage",
            ],
            "competitive": [
                "market_cap", "sector", "industry",
            ],
            "risk": [
                "promoter_holding", "promoter_pledge",
                "debt_to_equity", "volume",
            ],
            "valuation": [
                "current_price", "pe_ratio", "pb_ratio",
                "book_value", "eps",
            ],
            "forecast": [
                "historical_prices",
            ],
        }
    
    def assess(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]] | None = None,
        price_data: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Assess data quality for a stock.
        
        Args:
            stock_data: Current stock data dictionary
            historical_data: Historical financial data
            price_data: Historical price data
        
        Returns:
            Quality assessment with completeness and confidence
        """
        result = {
            "completeness_score": 0,
            "confidence": "MEDIUM",
            "category_scores": {},
            "missing_metrics": {},
            "data_gaps": [],
            "imputation_flags": [],
        }
        
        total_required = 0
        total_present = 0
        
        # Assess each category
        for category, metrics in self.required_metrics.items():
            present = 0
            missing = []
            
            for metric in metrics:
                total_required += 1
                
                # Check for metric presence
                if metric == "historical_prices":
                    if price_data and len(price_data) >= 100:
                        present += 1
                        total_present += 1
                    else:
                        missing.append(metric)
                        result["data_gaps"].append({
                            "field": metric,
                            "category": category,
                            "severity": "medium",
                        })
                else:
                    value = stock_data.get(metric)
                    
                    # Also check historical data for financial metrics
                    if value is None and historical_data:
                        for h in historical_data[:1]:  # Check most recent
                            if h.get(metric) is not None:
                                value = h.get(metric)
                                break
                    
                    if value is not None:
                        present += 1
                        total_present += 1
                    else:
                        missing.append(metric)
                        
                        # Determine severity
                        critical = ["revenue", "net_profit", "current_price", "market_cap"]
                        severity = "high" if metric in critical else "low"
                        
                        result["data_gaps"].append({
                            "field": metric,
                            "category": category,
                            "severity": severity,
                        })
            
            # Category score
            category_score = (present / len(metrics)) * 100 if metrics else 100
            result["category_scores"][category] = round(category_score, 1)
            result["missing_metrics"][category] = missing
        
        # Overall completeness
        completeness = (total_present / total_required) * 100 if total_required else 100
        result["completeness_score"] = round(completeness, 1)
        
        # Determine confidence
        result["confidence"] = self._determine_confidence(
            completeness,
            result["data_gaps"],
        )
        
        # Check for imputation flags from normalization
        if "_imputation_flags" in stock_data:
            result["imputation_flags"] = stock_data["_imputation_flags"]
        
        return result
    
    def _determine_confidence(
        self,
        completeness: float,
        data_gaps: list[dict[str, Any]],
    ) -> str:
        """Determine confidence level based on completeness and gap severity."""
        thresholds = self.settings.data_confidence
        
        # Check for critical gaps
        critical_gaps = [gap for gap in data_gaps if gap.get("severity") == "high"]
        critical_count = len(critical_gaps)
        critical_fields = [gap.get("field") for gap in critical_gaps]
        
        # Essential fields for ANY analysis - if these are missing, truly LOW
        essential_missing = {"current_price", "market_cap"} & set(critical_fields)
        
        # If essential valuation fields are present, be more lenient
        if len(essential_missing) == 0:
            # Has price and market cap - can do meaningful analysis
            # Raise threshold for LOW classification
            if critical_count >= 5:  # Was 3
                return "LOW"
        else:
            # Missing essential data - strict threshold
            if critical_count >= 2:
                return "LOW"
        
        if completeness >= thresholds.high["min_completeness"]:
            if critical_count == 0:
                return "HIGH"
            else:
                return "MEDIUM"
        elif completeness >= thresholds.medium["min_completeness"]:
            return "MEDIUM"
        else:
            return "LOW"
    
    def get_quality_summary(
        self,
        assessment: dict[str, Any],
    ) -> str:
        """Generate human-readable quality summary."""
        completeness = assessment.get("completeness_score", 0)
        confidence = assessment.get("confidence", "UNKNOWN")
        
        summary_lines = [
            f"**Data Completeness:** {completeness:.0f}%",
            f"**Confidence Level:** {confidence}",
        ]
        
        # Add category breakdown
        category_scores = assessment.get("category_scores", {})
        if category_scores:
            summary_lines.append("\n**Category Breakdown:**")
            for cat, score in category_scores.items():
                emoji = "✅" if score >= 80 else "⚠️" if score >= 50 else "❌"
                summary_lines.append(f"  - {cat.capitalize()}: {score:.0f}% {emoji}")
        
        # Add critical gaps warning
        data_gaps = assessment.get("data_gaps", [])
        critical = [g for g in data_gaps if g.get("severity") == "high"]
        
        if critical:
            summary_lines.append("\n**Critical Missing Data:**")
            for gap in critical[:5]:
                summary_lines.append(f"  - {gap['field']}")
        
        return "\n".join(summary_lines)
    
    def should_flag_for_review(
        self,
        assessment: dict[str, Any],
    ) -> tuple[bool, str | None]:
        """
        Determine if stock should be flagged for human review.
        
        Returns:
            Tuple of (should_flag, reason)
        """
        # Critical thresholds
        if assessment.get("completeness_score", 0) < 50:
            return True, "Very low data completeness (<50%)"
        
        if assessment.get("confidence") == "LOW":
            # Check for critical category failures
            category_scores = assessment.get("category_scores", {})
            
            for cat, score in category_scores.items():
                if score < 30:
                    return True, f"Critical data gap in {cat} category"
        
        return False, None
