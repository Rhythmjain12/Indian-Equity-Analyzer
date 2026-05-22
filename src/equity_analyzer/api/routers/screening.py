"""Screening and filtering endpoints."""

import json
from datetime import datetime
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from equity_analyzer.screening import ScreeningEngine, ScreenPresets, SavedScreenManager
from equity_analyzer.storage.models import Stock, AnalysisResult, get_session


router = APIRouter()


class FilterCondition(BaseModel):
    field: str = Field(..., description="Field to filter on")
    operator: str = Field(..., description="Comparison operator (eq, gt, lt, gte, lte, between)")
    value: Any = Field(..., description="Value to compare against")


class ScreenRequest(BaseModel):
    filters: list[FilterCondition] = Field(default_factory=list)
    logic: str = Field("AND", description="Filter logic (AND/OR)")
    sort_by: str = Field("combined_score", description="Field to sort by")
    sort_order: str = Field("desc", description="Sort order (asc/desc)")
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)


class ScreenResult(BaseModel):
    ticker: str
    company_name: Optional[str]
    sector: Optional[str]
    combined_score: float
    rating_category: Optional[str]
    rank: int


class ScreenResponse(BaseModel):
    results: list[ScreenResult]
    total: int
    page: int
    page_size: int
    total_pages: int
    execution_time_ms: int


class SaveScreenRequest(BaseModel):
    name: str = Field(..., description="Unique name for the screen")
    description: Optional[str] = None
    filters: list[FilterCondition]
    logic: str = "AND"
    sort_by: str = "combined_score"
    sort_order: str = "desc"


@router.get("/presets")
async def list_presets():
    """
    List available screening presets.
    """
    presets = ScreenPresets.list_presets()
    return {"presets": presets}


@router.get("/presets/{preset_name}")
async def run_preset(
    preset_name: str,
    limit: int = Query(50, ge=1, le=200),
):
    """
    Run a screening preset.
    """
    preset = ScreenPresets.get_preset(preset_name)
    
    if not preset:
        raise HTTPException(status_code=404, detail=f"Preset '{preset_name}' not found")
    
    # Load analysis data
    stocks_data = _load_analysis_data()
    
    if not stocks_data:
        return {
            "preset": preset_name,
            "results": [],
            "total": 0,
            "message": "No analysis data available. Run analysis first."
        }
    
    # Run screen
    engine = ScreeningEngine()
    result = engine.screen(
        stocks=stocks_data,
        filters=preset["filters"],
        logic=preset.get("logic", "AND"),
        sort_by=preset.get("sort_by", "combined_score"),
        sort_order=preset.get("sort_order", "desc"),
        page_size=limit,
    )
    
    return {
        "preset": preset_name,
        "description": preset.get("description"),
        "results": [
            ScreenResult(
                ticker=r.get("ticker", ""),
                company_name=r.get("company_name"),
                sector=r.get("sector"),
                combined_score=r.get("combined_score", 0),
                rating_category=r.get("rating_category"),
                rank=r.get("rank", 0),
            )
            for r in result.get("results", [])
        ],
        "total": result.get("total", 0),
        "execution_time_ms": result.get("execution_time_ms", 0),
    }


@router.post("", response_model=ScreenResponse)
async def run_custom_screen(request: ScreenRequest):
    """
    Run a custom screening query.
    """
    # Load analysis data
    stocks_data = _load_analysis_data()
    
    if not stocks_data:
        return ScreenResponse(
            results=[],
            total=0,
            page=request.page,
            page_size=request.page_size,
            total_pages=0,
            execution_time_ms=0,
        )
    
    # Convert filters to expected format
    filters = [
        {
            "field": f.field,
            "operator": f.operator,
            "value": f.value,
        }
        for f in request.filters
    ]
    
    # Validate filters
    engine = ScreeningEngine()
    errors = engine.validate_filters(filters)
    
    if errors:
        raise HTTPException(status_code=400, detail={"errors": errors})
    
    # Run screen
    result = engine.screen(
        stocks=stocks_data,
        filters=filters,
        logic=request.logic,
        sort_by=request.sort_by,
        sort_order=request.sort_order,
        page=request.page,
        page_size=request.page_size,
    )
    
    return ScreenResponse(
        results=[
            ScreenResult(
                ticker=r.get("ticker", ""),
                company_name=r.get("company_name"),
                sector=r.get("sector"),
                combined_score=r.get("combined_score", 0),
                rating_category=r.get("rating_category"),
                rank=r.get("rank", 0),
            )
            for r in result.get("results", [])
        ],
        total=result.get("total", 0),
        page=result.get("page", 1),
        page_size=result.get("page_size", 50),
        total_pages=result.get("total_pages", 0),
        execution_time_ms=result.get("execution_time_ms", 0),
    )


@router.get("/filters")
async def get_available_filters():
    """
    Get list of available filter fields and operators.
    """
    engine = ScreeningEngine()
    filters = engine.get_available_filters()
    
    return {
        "filters": filters,
        "operators": {
            "range": ["eq", "ne", "gt", "gte", "lt", "lte", "between"],
            "exact": ["eq", "ne", "in"],
            "boolean": ["eq"],
        },
    }


@router.post("/saved")
async def save_screen(request: SaveScreenRequest):
    """
    Save a custom screen for later use.
    """
    manager = SavedScreenManager()
    
    filters = [
        {
            "field": f.field,
            "operator": f.operator,
            "value": f.value,
        }
        for f in request.filters
    ]
    
    result = manager.save_screen(
        name=request.name,
        filters=filters,
        description=request.description,
        logic=request.logic,
        sort_by=request.sort_by,
        sort_order=request.sort_order,
    )
    
    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error"))
    
    return result


@router.get("/saved")
async def list_saved_screens():
    """
    List all saved screens.
    """
    manager = SavedScreenManager()
    screens = manager.list_screens()
    return {"screens": screens}


@router.get("/saved/{name}")
async def get_saved_screen(name: str):
    """
    Get a saved screen definition.
    """
    manager = SavedScreenManager()
    screen = manager.get_screen(name)
    
    if not screen:
        raise HTTPException(status_code=404, detail=f"Screen '{name}' not found")
    
    return screen


@router.delete("/saved/{name}")
async def delete_saved_screen(name: str):
    """
    Delete a saved screen.
    """
    manager = SavedScreenManager()
    deleted = manager.delete_screen(name)
    
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Screen '{name}' not found")
    
    return {"deleted": True, "name": name}


def _load_analysis_data() -> list[dict]:
    """Load analysis data from database."""
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        results = session.query(AnalysisResult).join(Stock).order_by(
            AnalysisResult.analysis_date.desc()
        ).all()
        
        # Deduplicate by ticker (keep latest)
        seen = set()
        stocks_data = []
        
        for r in results:
            if r.stock.ticker in seen:
                continue
            seen.add(r.stock.ticker)
            
            stocks_data.append({
                "ticker": r.stock.ticker,
                "company_name": r.stock.company_name,
                "sector": r.stock.sector,
                "industry": r.stock.industry,
                "market_cap": r.stock.market_cap,
                "combined_score": r.combined_score,
                "fundamental_score": r.fundamental_score,
                "competitive_score": r.competitive_score,
                "risk_score": r.risk_score,
                "valuation_score": r.valuation_score,
                "forecast_score": r.forecast_score,
                "rating_category": r.rating_category,
                "current_price": r.current_price,
                "fair_value": r.fair_value,
                "upside_pct": r.upside_pct,
                "data_completeness": r.data_completeness,
                "data_confidence": r.data_confidence,
            })
        
        return stocks_data
    
    finally:
        session.close()
