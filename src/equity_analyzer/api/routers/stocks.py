"""Stock-related API endpoints."""

import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel, Field

from equity_analyzer.storage.models import Stock, AnalysisResult, get_session


router = APIRouter()


class StockResponse(BaseModel):
    ticker: str
    company_name: Optional[str]
    sector: Optional[str]
    industry: Optional[str]
    market_cap: Optional[float]
    isin: Optional[str]
    created_at: Optional[datetime]


class StockListResponse(BaseModel):
    stocks: list[StockResponse]
    total: int


class AnalyzeRequest(BaseModel):
    ticker: str = Field(..., description="Stock ticker symbol")
    use_ai: bool = Field(True, description="Use AI for qualitative analysis")


class AnalyzeResponse(BaseModel):
    ticker: str
    status: str
    message: str
    task_id: Optional[str] = None


# Background task for analysis
async def run_analysis_background(ticker: str, use_ai: bool):
    """Run analysis in background."""
    from equity_analyzer.orchestration.pipeline import AnalysisPipeline
    
    pipeline = AnalysisPipeline(use_ai=use_ai)
    try:
        await pipeline.analyze_stock(ticker, save_to_db=True)
    finally:
        await pipeline.close()


@router.get("", response_model=StockListResponse)
async def list_stocks(
    sector: Optional[str] = Query(None, description="Filter by sector"),
    industry: Optional[str] = Query(None, description="Filter by industry"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """
    List all stocks in the database.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        query = session.query(Stock)
        
        if sector:
            query = query.filter(Stock.sector == sector)
        if industry:
            query = query.filter(Stock.industry == industry)
        
        total = query.count()
        stocks = query.offset(offset).limit(limit).all()
        
        return StockListResponse(
            stocks=[
                StockResponse(
                    ticker=s.ticker,
                    company_name=s.company_name,
                    sector=s.sector,
                    industry=s.industry,
                    market_cap=s.market_cap,
                    isin=s.isin,
                    created_at=s.created_at,
                )
                for s in stocks
            ],
            total=total,
        )
    finally:
        session.close()


@router.get("/{ticker}", response_model=StockResponse)
async def get_stock(ticker: str):
    """
    Get a specific stock by ticker.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        stock = session.query(Stock).filter_by(ticker=ticker.upper()).first()
        
        if not stock:
            raise HTTPException(status_code=404, detail=f"Stock {ticker} not found")
        
        return StockResponse(
            ticker=stock.ticker,
            company_name=stock.company_name,
            sector=stock.sector,
            industry=stock.industry,
            market_cap=stock.market_cap,
            isin=stock.isin,
            created_at=stock.created_at,
        )
    finally:
        session.close()


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_stock(
    request: AnalyzeRequest,
    background_tasks: BackgroundTasks,
):
    """
    Trigger analysis for a stock.
    
    Analysis runs in background. Poll /analysis/{ticker}/latest for results.
    """
    ticker = request.ticker.upper()
    
    # Add to background tasks
    background_tasks.add_task(
        run_analysis_background,
        ticker,
        request.use_ai,
    )
    
    return AnalyzeResponse(
        ticker=ticker,
        status="queued",
        message=f"Analysis for {ticker} queued. Check /analysis/{ticker}/latest for results.",
    )


@router.get("/sectors")
async def get_sectors():
    """Get list of all sectors."""
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        sectors = session.query(Stock.sector).distinct().all()
        return {"sectors": [s[0] for s in sectors if s[0]]}
    finally:
        session.close()


@router.get("/industries")
async def get_industries(
    sector: Optional[str] = Query(None, description="Filter by sector"),
):
    """Get list of all industries."""
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        query = session.query(Stock.industry).distinct()
        
        if sector:
            query = query.filter(Stock.sector == sector)
        
        industries = query.all()
        return {"industries": [i[0] for i in industries if i[0]]}
    finally:
        session.close()
