"""Analysis results and leaderboard endpoints."""

import json
from datetime import datetime
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from equity_analyzer.storage.models import Stock, AnalysisResult, get_session


router = APIRouter()


class PillarScores(BaseModel):
    fundamental: Optional[float]
    competitive: Optional[float]
    risk: Optional[float]
    valuation: Optional[float]
    forecast: Optional[float]


class RatingInfo(BaseModel):
    category: Optional[str]
    emoji: Optional[str]
    confidence_pct: Optional[int]


class AnalysisResultResponse(BaseModel):
    id: int
    ticker: str
    company_name: Optional[str]
    analysis_date: Optional[datetime]
    combined_score: float
    pillar_scores: PillarScores
    rating: RatingInfo
    fair_value: Optional[float]
    current_price: Optional[float]
    upside_pct: Optional[float]
    data_completeness: Optional[float]
    data_confidence: Optional[str]
    rationale: Optional[str]
    top_positives: list[str]
    top_risks: list[str]


class LeaderboardEntry(BaseModel):
    rank: int
    ticker: str
    company_name: Optional[str]
    sector: Optional[str]
    combined_score: float
    rating_category: Optional[str]
    rating_emoji: Optional[str]
    fair_value: Optional[float]
    upside_pct: Optional[float]


class LeaderboardResponse(BaseModel):
    leaderboard: list[LeaderboardEntry]
    total: int
    generated_at: datetime


@router.get("/{ticker}/latest", response_model=AnalysisResultResponse)
async def get_latest_analysis(ticker: str):
    """
    Get the latest analysis result for a stock.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        stock = session.query(Stock).filter_by(ticker=ticker.upper()).first()
        
        if not stock:
            raise HTTPException(status_code=404, detail=f"Stock {ticker} not found")
        
        analysis = session.query(AnalysisResult).filter_by(
            stock_id=stock.id
        ).order_by(
            AnalysisResult.analysis_date.desc()
        ).first()
        
        if not analysis:
            raise HTTPException(
                status_code=404,
                detail=f"No analysis found for {ticker}. Run POST /stocks/analyze first."
            )
        
        return AnalysisResultResponse(
            id=analysis.id,
            ticker=stock.ticker,
            company_name=stock.company_name,
            analysis_date=analysis.analysis_date,
            combined_score=analysis.combined_score,
            pillar_scores=PillarScores(
                fundamental=analysis.fundamental_score,
                competitive=analysis.competitive_score,
                risk=analysis.risk_score,
                valuation=analysis.valuation_score,
                forecast=analysis.forecast_score,
            ),
            rating=RatingInfo(
                category=analysis.rating_category,
                emoji=analysis.rating_emoji,
                confidence_pct=None,
            ),
            fair_value=analysis.fair_value,
            current_price=analysis.current_price,
            upside_pct=analysis.upside_pct,
            data_completeness=analysis.data_completeness,
            data_confidence=analysis.data_confidence,
            rationale=analysis.rationale,
            top_positives=json.loads(analysis.top_positives) if analysis.top_positives else [],
            top_risks=json.loads(analysis.top_risks) if analysis.top_risks else [],
        )
    finally:
        session.close()


@router.get("/{ticker}/history")
async def get_analysis_history(
    ticker: str,
    limit: int = Query(10, ge=1, le=100),
):
    """
    Get analysis history for a stock.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        stock = session.query(Stock).filter_by(ticker=ticker.upper()).first()
        
        if not stock:
            raise HTTPException(status_code=404, detail=f"Stock {ticker} not found")
        
        analyses = session.query(AnalysisResult).filter_by(
            stock_id=stock.id
        ).order_by(
            AnalysisResult.analysis_date.desc()
        ).limit(limit).all()
        
        return {
            "ticker": ticker,
            "history": [
                {
                    "id": a.id,
                    "analysis_date": a.analysis_date,
                    "combined_score": a.combined_score,
                    "rating_category": a.rating_category,
                }
                for a in analyses
            ],
        }
    finally:
        session.close()


@router.get("/{ticker}/breakdown")
async def get_analysis_breakdown(ticker: str):
    """
    Get detailed pillar breakdown for latest analysis.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        stock = session.query(Stock).filter_by(ticker=ticker.upper()).first()
        
        if not stock:
            raise HTTPException(status_code=404, detail=f"Stock {ticker} not found")
        
        analysis = session.query(AnalysisResult).filter_by(
            stock_id=stock.id
        ).order_by(
            AnalysisResult.analysis_date.desc()
        ).first()
        
        if not analysis:
            raise HTTPException(status_code=404, detail=f"No analysis found for {ticker}")
        
        return {
            "ticker": ticker,
            "analysis_date": analysis.analysis_date,
            "combined_score": analysis.combined_score,
            "breakdowns": {
                "fundamental": json.loads(analysis.fundamental_breakdown) if analysis.fundamental_breakdown else {},
                "competitive": json.loads(analysis.competitive_breakdown) if analysis.competitive_breakdown else {},
                "risk": json.loads(analysis.risk_breakdown) if analysis.risk_breakdown else {},
                "valuation": json.loads(analysis.valuation_breakdown) if analysis.valuation_breakdown else {},
                "forecast": json.loads(analysis.forecast_breakdown) if analysis.forecast_breakdown else {},
            },
            "ai_summary": json.loads(analysis.ai_summary) if analysis.ai_summary else None,
        }
    finally:
        session.close()


@router.get("/leaderboard", response_model=LeaderboardResponse)
async def get_leaderboard(
    sector: Optional[str] = Query(None, description="Filter by sector"),
    min_score: Optional[float] = Query(None, ge=0, le=100),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """
    Get the investment leaderboard.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        query = session.query(AnalysisResult).join(Stock)
        
        if sector:
            query = query.filter(Stock.sector == sector)
        
        if min_score is not None:
            query = query.filter(AnalysisResult.combined_score >= min_score)
        
        # Get latest analysis per stock
        from sqlalchemy import func
        
        subquery = session.query(
            AnalysisResult.stock_id,
            func.max(AnalysisResult.analysis_date).label("max_date")
        ).group_by(AnalysisResult.stock_id).subquery()
        
        query = session.query(AnalysisResult).join(
            subquery,
            (AnalysisResult.stock_id == subquery.c.stock_id) &
            (AnalysisResult.analysis_date == subquery.c.max_date)
        ).join(Stock)
        
        if sector:
            query = query.filter(Stock.sector == sector)
        
        if min_score is not None:
            query = query.filter(AnalysisResult.combined_score >= min_score)
        
        query = query.order_by(AnalysisResult.combined_score.desc())
        
        total = query.count()
        results = query.offset(offset).limit(limit).all()
        
        leaderboard = []
        for rank, r in enumerate(results, offset + 1):
            leaderboard.append(LeaderboardEntry(
                rank=rank,
                ticker=r.stock.ticker,
                company_name=r.stock.company_name,
                sector=r.stock.sector,
                combined_score=r.combined_score,
                rating_category=r.rating_category,
                rating_emoji=r.rating_emoji,
                fair_value=r.fair_value,
                upside_pct=r.upside_pct,
            ))
        
        return LeaderboardResponse(
            leaderboard=leaderboard,
            total=total,
            generated_at=datetime.utcnow(),
        )
    finally:
        session.close()


@router.get("/statistics")
async def get_analysis_statistics():
    """
    Get overall analysis statistics.
    """
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        from sqlalchemy import func
        
        total_stocks = session.query(func.count(Stock.id)).scalar()
        total_analyses = session.query(func.count(AnalysisResult.id)).scalar()
        
        avg_score = session.query(func.avg(AnalysisResult.combined_score)).scalar()
        
        # Rating distribution
        rating_dist = session.query(
            AnalysisResult.rating_category,
            func.count(AnalysisResult.id)
        ).group_by(AnalysisResult.rating_category).all()
        
        return {
            "total_stocks": total_stocks,
            "total_analyses": total_analyses,
            "average_score": round(avg_score, 1) if avg_score else None,
            "rating_distribution": {r[0]: r[1] for r in rating_dist if r[0]},
        }
    finally:
        session.close()
