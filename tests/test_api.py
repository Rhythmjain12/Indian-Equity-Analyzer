"""Tests for API endpoints."""

import pytest
from fastapi.testclient import TestClient

from equity_analyzer.api.app import create_app


@pytest.fixture
def client():
    """Create test client."""
    app = create_app()
    return TestClient(app)


class TestHealthEndpoint:
    """Test health check endpoint."""
    
    def test_health_check(self, client):
        """Test health endpoint returns OK."""
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "version" in data


class TestStocksEndpoint:
    """Test stock endpoints."""
    
    def test_list_stocks(self, client):
        """Test listing stocks."""
        response = client.get("/stocks")
        
        assert response.status_code == 200
        data = response.json()
        assert "stocks" in data
        assert "total" in data
    
    def test_list_stocks_with_sector_filter(self, client):
        """Test filtering stocks by sector."""
        response = client.get("/stocks?sector=IT%20Services")
        
        assert response.status_code == 200
    
    def test_get_sectors(self, client):
        """Test getting sector list."""
        response = client.get("/stocks/sectors")
        
        assert response.status_code == 200
        data = response.json()
        assert "sectors" in data


class TestScreeningEndpoint:
    """Test screening endpoints."""
    
    def test_list_presets(self, client):
        """Test listing screen presets."""
        response = client.get("/screen/presets")
        
        assert response.status_code == 200
        data = response.json()
        assert "presets" in data
    
    def test_get_available_filters(self, client):
        """Test getting available filters."""
        response = client.get("/screen/filters")
        
        assert response.status_code == 200
        data = response.json()
        assert "filters" in data
        assert "operators" in data
    
    def test_custom_screen(self, client):
        """Test running custom screen."""
        request_data = {
            "filters": [
                {"field": "combined_score", "operator": "gte", "value": 50}
            ],
            "logic": "AND",
            "sort_by": "combined_score",
            "sort_order": "desc",
            "page": 1,
            "page_size": 10,
        }
        
        response = client.post("/screen", json=request_data)
        
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        assert "total" in data


class TestAnalysisEndpoint:
    """Test analysis endpoints."""
    
    def test_get_leaderboard(self, client):
        """Test getting leaderboard."""
        response = client.get("/analysis/leaderboard")
        
        assert response.status_code == 200
        data = response.json()
        assert "leaderboard" in data
        assert "total" in data
    
    def test_get_statistics(self, client):
        """Test getting analysis statistics."""
        response = client.get("/analysis/statistics")
        
        assert response.status_code == 200
        data = response.json()
        assert "total_stocks" in data
