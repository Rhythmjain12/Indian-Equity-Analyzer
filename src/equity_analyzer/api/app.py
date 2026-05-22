"""
FastAPI application for the Indian Equity Analyzer.

Endpoints:
- /stocks - Stock CRUD and analysis
- /analysis - Analysis results and leaderboards
- /screen - Screening and filtering
- /health - Health check
"""

import json
import logging
from datetime import datetime
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    
    app = FastAPI(
        title="Indian Equity Analyzer API",
        description="Five-pillar fundamental analysis system for Indian NIFTY 500 equities",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    
    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Include routers
    from equity_analyzer.api.routers import stocks, analysis, screening, health
    
    app.include_router(stocks.router, prefix="/stocks", tags=["Stocks"])
    app.include_router(analysis.router, prefix="/analysis", tags=["Analysis"])
    app.include_router(screening.router, prefix="/screen", tags=["Screening"])
    app.include_router(health.router, tags=["Health"])
    
    @app.on_event("startup")
    async def startup():
        logger.info("Starting Indian Equity Analyzer API...")
        # Initialize database
        from equity_analyzer.storage.models import Base, engine
        Base.metadata.create_all(engine)
    
    @app.on_event("shutdown")
    async def shutdown():
        logger.info("Shutting down API...")
    
    return app


# Create app instance for uvicorn
app = create_app()
