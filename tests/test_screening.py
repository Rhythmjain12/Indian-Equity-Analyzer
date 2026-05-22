"""Tests for the screening module."""

import pytest
from equity_analyzer.screening.filters import ScreeningEngine, create_filter
from equity_analyzer.screening.presets import ScreenPresets


class TestScreeningEngine:
    """Test the Screening Engine."""
    
    def setup_method(self):
        self.engine = ScreeningEngine()
        self.sample_stocks = [
            {
                "ticker": "RELIANCE",
                "sector": "Oil & Gas",
                "market_cap": 1500000000000,
                "combined_score": 75,
                "roce": 12,
                "debt_to_equity": 0.5,
                "pe_ratio": 22,
            },
            {
                "ticker": "TCS",
                "sector": "IT Services",
                "market_cap": 1200000000000,
                "combined_score": 82,
                "roce": 45,
                "debt_to_equity": 0.1,
                "pe_ratio": 28,
            },
            {
                "ticker": "INFY",
                "sector": "IT Services",
                "market_cap": 600000000000,
                "combined_score": 78,
                "roce": 35,
                "debt_to_equity": 0.05,
                "pe_ratio": 25,
            },
            {
                "ticker": "HDFC",
                "sector": "Banking",
                "market_cap": 900000000000,
                "combined_score": 68,
                "roce": 15,
                "debt_to_equity": 6.0,
                "pe_ratio": 18,
            },
            {
                "ticker": "SMALL_CO",
                "sector": "Manufacturing",
                "market_cap": 50000000000,
                "combined_score": 55,
                "roce": 8,
                "debt_to_equity": 1.2,
                "pe_ratio": 15,
            },
        ]
    
    def test_screen_no_filters(self):
        """Test screening with no filters returns all stocks."""
        result = self.engine.screen(self.sample_stocks, [])
        
        assert result["total"] == 5
        assert len(result["results"]) == 5
    
    def test_screen_single_filter_gte(self):
        """Test screening with single >= filter."""
        filters = [create_filter("combined_score", "gte", 75)]
        
        result = self.engine.screen(self.sample_stocks, filters)
        
        assert result["total"] == 3  # RELIANCE, TCS, INFY
        assert all(s["combined_score"] >= 75 for s in result["results"])
    
    def test_screen_single_filter_lte(self):
        """Test screening with single <= filter."""
        filters = [create_filter("debt_to_equity", "lte", 0.5)]
        
        result = self.engine.screen(self.sample_stocks, filters)
        
        assert result["total"] == 3  # RELIANCE, TCS, INFY
    
    def test_screen_exact_filter(self):
        """Test screening with exact match filter."""
        filters = [create_filter("sector", "eq", "IT Services")]
        
        result = self.engine.screen(self.sample_stocks, filters)
        
        assert result["total"] == 2  # TCS, INFY
        assert all(s["sector"] == "IT Services" for s in result["results"])
    
    def test_screen_and_logic(self):
        """Test screening with AND logic (multiple filters)."""
        filters = [
            create_filter("roce", "gte", 15),
            create_filter("debt_to_equity", "lte", 1.0),
        ]
        
        result = self.engine.screen(self.sample_stocks, filters, logic="AND")
        
        # TCS (45, 0.1), INFY (35, 0.05), HDFC (15, 6.0 - excluded)
        assert result["total"] == 2
        assert all(
            s["roce"] >= 15 and s["debt_to_equity"] <= 1.0
            for s in result["results"]
        )
    
    def test_screen_or_logic(self):
        """Test screening with OR logic."""
        filters = [
            create_filter("sector", "eq", "IT Services"),
            create_filter("sector", "eq", "Banking"),
        ]
        
        result = self.engine.screen(self.sample_stocks, filters, logic="OR")
        
        assert result["total"] == 3  # TCS, INFY, HDFC
    
    def test_screen_between_filter(self):
        """Test screening with between filter."""
        filters = [create_filter("pe_ratio", "between", [20, 26])]
        
        result = self.engine.screen(self.sample_stocks, filters)
        
        assert result["total"] == 2  # RELIANCE (22), INFY (25)
    
    def test_screen_sorting(self):
        """Test result sorting."""
        result = self.engine.screen(
            self.sample_stocks,
            [],
            sort_by="combined_score",
            sort_order="desc",
        )
        
        scores = [s["combined_score"] for s in result["results"]]
        assert scores == sorted(scores, reverse=True)
    
    def test_screen_pagination(self):
        """Test pagination."""
        result = self.engine.screen(
            self.sample_stocks,
            [],
            page=1,
            page_size=2,
        )
        
        assert len(result["results"]) == 2
        assert result["page"] == 1
        assert result["total_pages"] == 3
    
    def test_validate_filters_valid(self):
        """Test filter validation with valid filters."""
        filters = [
            create_filter("combined_score", "gte", 50),
            create_filter("sector", "eq", "IT"),
        ]
        
        errors = self.engine.validate_filters(filters)
        
        assert len(errors) == 0
    
    def test_validate_filters_invalid_field(self):
        """Test filter validation with invalid field."""
        filters = [create_filter("invalid_field", "gte", 50)]
        
        errors = self.engine.validate_filters(filters)
        
        assert len(errors) > 0
        assert "unknown field" in errors[0].lower()


class TestScreenPresets:
    """Test screening presets."""
    
    def test_list_presets(self):
        """Test listing all presets."""
        presets = ScreenPresets.list_presets()
        
        assert len(presets) >= 5
        assert all("key" in p for p in presets)
        assert all("name" in p for p in presets)
    
    def test_get_preset(self):
        """Test getting a specific preset."""
        preset = ScreenPresets.get_preset("high_roce_low_debt")
        
        assert preset is not None
        assert "filters" in preset
        assert len(preset["filters"]) > 0
    
    def test_get_preset_invalid(self):
        """Test getting invalid preset."""
        preset = ScreenPresets.get_preset("nonexistent_preset")
        
        assert preset is None
    
    def test_value_preset(self):
        """Test value preset structure."""
        preset = ScreenPresets.value()
        
        assert preset["name"] == "Value"
        assert len(preset["filters"]) > 0
        assert preset["sort_by"] == "upside_pct"
    
    def test_quality_preset(self):
        """Test quality preset structure."""
        preset = ScreenPresets.quality()
        
        assert preset["name"] == "Quality"
        # Should filter on fundamental and risk scores
        filter_fields = [f["field"] for f in preset["filters"]]
        assert "fundamental_score" in filter_fields or "roe" in filter_fields
