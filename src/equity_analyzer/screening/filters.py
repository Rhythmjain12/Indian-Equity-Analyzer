"""
Screener-style filtering engine with AND/OR composition.
"""

import logging
from datetime import datetime
from typing import Any, Callable

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class ScreeningEngine:
    """
    Advanced screening and filtering engine.
    
    Features:
    - AND/OR filter composition
    - Range queries
    - Sorting by any metric
    - Server-side pagination
    """
    
    def __init__(self):
        self.settings = get_settings()
        
        # Define available filter fields
        self.available_filters = {
            # Market data
            "market_cap": {"type": "range", "description": "Market capitalization"},
            "current_price": {"type": "range", "description": "Current stock price"},
            
            # Classification
            "sector": {"type": "exact", "description": "Sector"},
            "industry": {"type": "exact", "description": "Industry"},
            
            # Growth metrics
            "revenue_cagr_3y": {"type": "range", "description": "3-year revenue CAGR (%)"},
            "revenue_cagr_5y": {"type": "range", "description": "5-year revenue CAGR (%)"},
            
            # Profitability
            "roe": {"type": "range", "description": "Return on Equity (%)"},
            "roce": {"type": "range", "description": "Return on Capital Employed (%)"},
            "roic": {"type": "range", "description": "Return on Invested Capital (%)"},
            "ebitda_margin": {"type": "range", "description": "EBITDA Margin (%)"},
            "net_margin": {"type": "range", "description": "Net Profit Margin (%)"},
            
            # Debt
            "debt_to_equity": {"type": "range", "description": "Debt to Equity ratio"},
            "interest_coverage": {"type": "range", "description": "Interest Coverage ratio"},
            
            # Cash flow
            "fcf_positive": {"type": "boolean", "description": "Positive Free Cash Flow"},
            "fcf": {"type": "range", "description": "Free Cash Flow"},
            
            # Ownership
            "promoter_holding": {"type": "range", "description": "Promoter Holding (%)"},
            "promoter_pledge": {"type": "range", "description": "Promoter Pledge (%)"},
            
            # Valuation
            "pe_ratio": {"type": "range", "description": "Price to Earnings ratio"},
            "pb_ratio": {"type": "range", "description": "Price to Book ratio"},
            "ev_ebitda": {"type": "range", "description": "EV/EBITDA"},
            "peg_ratio": {"type": "range", "description": "PEG ratio"},
            
            # Scores
            "combined_score": {"type": "range", "description": "Combined Investment Score"},
            "fundamental_score": {"type": "range", "description": "Fundamental Score"},
            "competitive_score": {"type": "range", "description": "Competitive Score"},
            "risk_score": {"type": "range", "description": "Risk Score"},
            "valuation_score": {"type": "range", "description": "Valuation Score"},
            "forecast_score": {"type": "range", "description": "Forecast Score"},
            
            # Rating
            "rating_category": {"type": "exact", "description": "Rating category"},
            
            # Data quality
            "data_completeness": {"type": "range", "description": "Data Completeness (%)"},
            "data_confidence": {"type": "exact", "description": "Data Confidence level"},
            
            # Upside
            "upside_pct": {"type": "range", "description": "Upside to fair value (%)"},
        }
    
    def screen(
        self,
        stocks: list[dict[str, Any]],
        filters: list[dict[str, Any]],
        logic: str = "AND",
        sort_by: str = "combined_score",
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """
        Apply filters to stock list and return results.
        
        Args:
            stocks: List of stock data dictionaries
            filters: List of filter conditions
            logic: "AND" or "OR" for combining filters
            sort_by: Field to sort by
            sort_order: "asc" or "desc"
            page: Page number (1-indexed)
            page_size: Number of results per page
        
        Returns:
            Filtered and paginated results
        """
        start_time = datetime.utcnow()
        
        # Apply filters
        if filters:
            if logic.upper() == "OR":
                filtered = self._apply_filters_or(stocks, filters)
            else:
                filtered = self._apply_filters_and(stocks, filters)
        else:
            filtered = stocks.copy()
        
        # Sort
        filtered = self._sort_results(filtered, sort_by, sort_order)
        
        # Paginate
        total = len(filtered)
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paginated = filtered[start_idx:end_idx]
        
        # Add ranks
        for i, stock in enumerate(paginated, start_idx + 1):
            stock["rank"] = i
        
        elapsed_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
        
        return {
            "results": paginated,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "filters_applied": filters,
            "logic": logic,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "execution_time_ms": elapsed_ms,
        }
    
    def _apply_filters_and(
        self,
        stocks: list[dict[str, Any]],
        filters: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Apply filters with AND logic."""
        result = stocks
        
        for f in filters:
            result = [s for s in result if self._matches_filter(s, f)]
        
        return result
    
    def _apply_filters_or(
        self,
        stocks: list[dict[str, Any]],
        filters: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Apply filters with OR logic."""
        if not filters:
            return stocks
        
        matching_ids = set()
        
        for f in filters:
            for i, stock in enumerate(stocks):
                if self._matches_filter(stock, f):
                    matching_ids.add(i)
        
        return [stocks[i] for i in sorted(matching_ids)]
    
    def _matches_filter(
        self,
        stock: dict[str, Any],
        filter_def: dict[str, Any],
    ) -> bool:
        """Check if a stock matches a single filter."""
        field = filter_def.get("field")
        operator = filter_def.get("operator", "eq")
        value = filter_def.get("value")
        
        if field not in self.available_filters:
            logger.warning(f"Unknown filter field: {field}")
            return True  # Don't filter on unknown fields
        
        stock_value = stock.get(field)
        filter_type = self.available_filters[field]["type"]
        
        # Handle None values
        if stock_value is None:
            if operator == "is_null":
                return True
            return False  # Can't compare against None
        
        # Apply operator
        if filter_type == "boolean":
            return bool(stock_value) == bool(value)
        
        elif filter_type == "exact":
            if operator == "eq":
                return str(stock_value).lower() == str(value).lower()
            elif operator == "in":
                return str(stock_value).lower() in [v.lower() for v in value]
            elif operator == "ne":
                return str(stock_value).lower() != str(value).lower()
        
        elif filter_type == "range":
            try:
                stock_num = float(stock_value)
                
                if operator == "eq":
                    return stock_num == value
                elif operator == "ne":
                    return stock_num != value
                elif operator == "gt":
                    return stock_num > value
                elif operator == "gte":
                    return stock_num >= value
                elif operator == "lt":
                    return stock_num < value
                elif operator == "lte":
                    return stock_num <= value
                elif operator == "between":
                    min_val, max_val = value
                    return min_val <= stock_num <= max_val
            except (ValueError, TypeError):
                return False
        
        return True
    
    def _sort_results(
        self,
        stocks: list[dict[str, Any]],
        sort_by: str,
        sort_order: str,
    ) -> list[dict[str, Any]]:
        """Sort results by specified field."""
        reverse = sort_order.lower() == "desc"
        
        def sort_key(s):
            val = s.get(sort_by)
            if val is None:
                return float("-inf") if reverse else float("inf")
            return val
        
        return sorted(stocks, key=sort_key, reverse=reverse)
    
    def get_available_filters(self) -> dict[str, Any]:
        """Get list of available filter fields."""
        return self.available_filters.copy()
    
    def validate_filters(
        self,
        filters: list[dict[str, Any]],
    ) -> list[str]:
        """
        Validate filter definitions.
        
        Returns list of error messages (empty if valid).
        """
        errors = []
        
        for i, f in enumerate(filters):
            if "field" not in f:
                errors.append(f"Filter {i}: missing 'field'")
                continue
            
            field = f["field"]
            
            if field not in self.available_filters:
                errors.append(f"Filter {i}: unknown field '{field}'")
                continue
            
            filter_type = self.available_filters[field]["type"]
            operator = f.get("operator", "eq")
            value = f.get("value")
            
            # Validate operator
            valid_operators = {
                "boolean": ["eq"],
                "exact": ["eq", "ne", "in"],
                "range": ["eq", "ne", "gt", "gte", "lt", "lte", "between"],
            }
            
            if operator not in valid_operators.get(filter_type, []):
                errors.append(
                    f"Filter {i}: operator '{operator}' not valid for {filter_type} field"
                )
            
            # Validate value
            if value is None and operator != "is_null":
                errors.append(f"Filter {i}: missing 'value'")
            
            if operator == "between" and (not isinstance(value, (list, tuple)) or len(value) != 2):
                errors.append(f"Filter {i}: 'between' requires [min, max] value")
        
        return errors


def create_filter(
    field: str,
    operator: str,
    value: Any,
) -> dict[str, Any]:
    """Helper function to create filter definitions."""
    return {
        "field": field,
        "operator": operator,
        "value": value,
    }
