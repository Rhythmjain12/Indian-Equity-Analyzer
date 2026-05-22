"""Pytest configuration and fixtures."""

import os
import pytest
from pathlib import Path


@pytest.fixture(scope="session", autouse=True)
def setup_test_environment():
    """Set up test environment variables."""
    os.environ["EQUITY_ANALYZER_ENV"] = "test"
    os.environ["EQUITY_ANALYZER_LOG_LEVEL"] = "WARNING"
    
    # Use in-memory SQLite for tests
    os.environ["EQUITY_ANALYZER_DB_URL"] = "sqlite:///:memory:"
    
    yield
    
    # Cleanup if needed


@pytest.fixture
def sample_stock_data():
    """Provide sample stock data for testing."""
    return {
        "ticker": "TEST",
        "company_name": "Test Company Ltd",
        "sector": "Technology",
        "industry": "IT Services",
        "market_cap": 100000000000,
        "current_price": 500.0,
        "revenue": 50000000000,
        "ebitda": 15000000000,
        "ebitda_margin": 30.0,
        "net_profit": 8000000000,
        "eps": 40.0,
        "roe": 22.0,
        "roce": 28.0,
        "roic": 25.0,
        "cfo": 12000000000,
        "fcf": 8000000000,
        "capex": 4000000000,
        "total_assets": 80000000000,
        "total_equity": 40000000000,
        "total_debt": 10000000000,
        "debt_to_equity": 0.25,
        "interest_coverage": 15.0,
        "promoter_holding": 55.0,
        "promoter_pledge": 0.0,
        "pe_ratio": 12.5,
        "pb_ratio": 2.5,
        "book_value": 200.0,
    }


@pytest.fixture
def sample_historical_data():
    """Provide sample historical data for testing."""
    return [
        {
            "year": "2024",
            "revenue": 50000000000,
            "net_profit": 8000000000,
            "roce": 28,
            "cfo": 12000000000,
        },
        {
            "year": "2023",
            "revenue": 42000000000,
            "net_profit": 6500000000,
            "roce": 26,
            "cfo": 10000000000,
        },
        {
            "year": "2022",
            "revenue": 36000000000,
            "net_profit": 5200000000,
            "roce": 24,
            "cfo": 8500000000,
        },
        {
            "year": "2021",
            "revenue": 31000000000,
            "net_profit": 4200000000,
            "roce": 22,
            "cfo": 7000000000,
        },
        {
            "year": "2020",
            "revenue": 28000000000,
            "net_profit": 3500000000,
            "roce": 20,
            "cfo": 6000000000,
        },
    ]


@pytest.fixture
def sample_peer_data():
    """Provide sample peer data for testing."""
    return [
        {
            "ticker": "PEER1",
            "company_name": "Peer Company 1",
            "market_cap": 80000000000,
            "ebitda_margin": 25.0,
            "roce": 22.0,
            "pe_ratio": 15.0,
        },
        {
            "ticker": "PEER2",
            "company_name": "Peer Company 2",
            "market_cap": 120000000000,
            "ebitda_margin": 32.0,
            "roce": 30.0,
            "pe_ratio": 18.0,
        },
        {
            "ticker": "PEER3",
            "company_name": "Peer Company 3",
            "market_cap": 90000000000,
            "ebitda_margin": 28.0,
            "roce": 25.0,
            "pe_ratio": 14.0,
        },
    ]
