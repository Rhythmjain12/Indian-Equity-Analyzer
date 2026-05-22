"""
Typer CLI for the Indian Equity Analyzer.

Commands:
- analyze: Analyze a single stock
- batch: Batch analyze multiple stocks
- screen: Run screening queries
- leaderboard: View/export leaderboards
- db: Database management commands
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from equity_analyzer.config import get_settings


app = typer.Typer(
    name="equity-analyzer",
    help="Indian Equity Analyzer - Five-pillar fundamental analysis system",
    add_completion=False,
)

console = Console()


def setup_logging(verbose: bool):
    """Configure logging based on verbosity."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


@app.command()
def analyze(
    ticker: Annotated[str, typer.Argument(help="Stock ticker symbol (e.g., RELIANCE)")],
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Enable verbose logging")] = False,
    no_ai: Annotated[bool, typer.Option("--no-ai", help="Disable AI (Gemini) analysis")] = False,
    output: Annotated[Optional[Path], typer.Option("--output", "-o", help="Output file (JSON)")] = None,
    no_save: Annotated[bool, typer.Option("--no-save", help="Don't save to database")] = False,
):
    """
    Analyze a single stock and display results.
    
    Example: equity-analyzer analyze RELIANCE
    """
    setup_logging(verbose)
    asyncio.run(_analyze_impl(ticker, not no_ai, not no_save, output))


async def _analyze_impl(ticker: str, use_ai: bool, save_to_db: bool, output: Optional[Path]):
    """Internal implementation of analyze command."""
    from equity_analyzer.orchestration.pipeline import AnalysisPipeline
    
    console.print(f"\n[bold blue]Analyzing {ticker}...[/bold blue]\n")
    
    pipeline = AnalysisPipeline(use_ai=use_ai)
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("Running analysis...", total=None)
            result = await pipeline.analyze_stock(ticker, save_to_db=save_to_db)
    except Exception as e:
        console.print(f"\n[red]Analysis Execution failed: {str(e)}[/red]")
        await pipeline.close()
        return

    await pipeline.close()
    
    if result.get("success"):
        _display_analysis_result(result)
        
        if output:
            with open(output, "w") as f:
                json.dump(result, f, indent=2, default=str)
            console.print(f"\n[green]Results saved to {output}[/green]")
    else:
        console.print(f"\n[red]Analysis failed: {result.get('error')}[/red]")
        # raising Exit here breaks the interactive loop if called from there, 
        # so return success status instead?
        # For CLI usage we want non-zero exit code.
        # We'll rely on CLI wrapper to catch valid returns.


@app.command()
def batch(
    tickers: Annotated[Optional[str], typer.Argument(help="Comma-separated tickers or 'universe'")] = "universe",
    workers: Annotated[int, typer.Option("--workers", "-w", help="Max concurrent workers")] = 3,
    no_ai: Annotated[bool, typer.Option("--no-ai", help="Disable AI analysis")] = False,
    output: Annotated[Optional[Path], typer.Option("--output", "-o", help="Output directory")] = None,
    resume: Annotated[bool, typer.Option("--resume", help="Resume from checkpoint")] = True,
    force: Annotated[bool, typer.Option("--force", "-f", help="Force re-analysis (ignore checkpoint)")] = False,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
):
    """
    Batch analyze multiple stocks.
    
    Examples:
        equity-analyzer batch universe
        equity-analyzer batch "RELIANCE,TCS,INFY" --workers 5
    """
    setup_logging(verbose)
    # Force overrides resume
    if force:
        resume = False
        
    asyncio.run(_batch_impl(tickers, workers, not no_ai, output, resume))


async def _batch_impl(tickers: str, workers: int, use_ai: bool, output: Optional[Path], resume: bool):
    """Internal implementation of batch command."""
    from equity_analyzer.orchestration.batch_processor import BatchProcessor
    
    settings = get_settings()
    
    # Parse tickers
    if tickers == "universe":
        universe_path = Path(settings.storage.full_universe_path)
        if universe_path.exists():
            try:
                with open(universe_path, "r") as f:
                    ticker_list = json.load(f)
                console.print(f"[blue]Using full universe from {universe_path}: {len(ticker_list)} stocks[/blue]")
            except Exception as e:
                console.print(f"[yellow]Failed to load full universe: {e}. Falling back to canonical test list.[/yellow]")
                ticker_list = settings.canonical_universe
                console.print(f"[blue]Using canonical universe: {len(ticker_list)} stocks[/blue]")
        else:
            console.print(f"[yellow]Full universe file not found at {universe_path}. Falling back to canonical test list.[/yellow]")
            ticker_list = settings.canonical_universe
            console.print(f"[blue]Using canonical universe: {len(ticker_list)} stocks[/blue]")
    else:
        ticker_list = [t.strip() for t in tickers.split(",")]
        console.print(f"[blue]Processing {len(ticker_list)} stocks[/blue]")
    
    if not resume:
        console.print("[yellow]Forcing fresh analysis (ignoring checkpoint)...[/yellow]")
        
    processor = BatchProcessor(use_ai=use_ai)
    result = await processor.process_universe(
        tickers=ticker_list,
        max_workers=workers,
        resume_from_checkpoint=resume,
    )
    
    # Display summary
    stats = result.get("statistics", {})
    
    console.print("\n[bold green]Batch Processing Complete[/bold green]")
    console.print(f"Total: {result.get('total_tickers', 0)}")
    console.print(f"Successful: {len(result.get('results', []))}")
    console.print(f"Errors: {len(result.get('errors', []))}")
    console.print(f"Duration: {result.get('batch_duration_seconds', 0):.1f}s")
    
    if stats.get("top_5"):
        console.print("\n[bold]Top 5 Performers:[/bold]")
        for item in stats["top_5"]:
            console.print(f"  {item['ticker']}: {item['score']:.1f}")
    
    if output:
        output.mkdir(parents=True, exist_ok=True)
        report_file = output / "batch_report.json"
        with open(report_file, "w") as f:
            json.dump(result, f, indent=2, default=str)
        console.print(f"\n[green]Report saved to {report_file}[/green]")


@app.command()
def screen(
    preset: Annotated[Optional[str], typer.Argument(help="Preset name or custom query")] = None,
    list_presets: Annotated[bool, typer.Option("--list", "-l", help="List available presets")] = False,
    limit: Annotated[int, typer.Option("--limit", "-n", help="Max results")] = 20,
    output: Annotated[Optional[Path], typer.Option("--output", "-o", help="Output file")] = None,
    strong_only: Annotated[bool, typer.Option("--strong-only", help="Show only STRONG compounders (for compounders screen)")] = False,
):
    """
    Screen stocks using predefined or custom filters.
    
    Examples:
        equity-analyzer screen --list
        equity-analyzer screen high_roce_low_debt
        equity-analyzer screen value -n 10
        equity-analyzer screen compounders
        equity-analyzer screen compounders --strong-only
    """
    _screen_impl(preset, list_presets, limit, output, strong_only)


def _screen_impl(preset: Optional[str], list_presets: bool, limit: int, output: Optional[Path], strong_only: bool):
    """Internal implementation of screen command."""
    from equity_analyzer.screening import ScreeningEngine, ScreenPresets
    from equity_analyzer.storage.models import AnalysisResult, Stock, get_session
    
    if list_presets:
        presets = ScreenPresets.list_presets()
        table = Table(title="Available Screen Presets")
        table.add_column("Key", style="cyan")
        table.add_column("Name", style="green")
        table.add_column("Description")
        
        for p in presets:
            table.add_row(p["key"], p["name"], p["description"])
        
        # Add compounders as special screen
        table.add_row("compounders", "Long-Term Compounders", "Structural compounders for 10-20 year holding")
        
        console.print(table)
        return
    
    if not preset:
        console.print("[yellow]Please specify a preset. Use --list to see available presets.[/yellow]")
        # For interactive mode we might want to prompt, but for now just validation
        if not list_presets:
             return
    
    # Special handling for compounders screen
    if preset and preset.lower() == "compounders":
        _run_compounder_screen(limit, strong_only, output)
        return
    
    # Get preset
    preset_def = ScreenPresets.get_preset(preset)
    if not preset_def:
        console.print(f"[red]Unknown preset: {preset}[/red]")
        return
    
    # Load analysis results from DB
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        results = session.query(AnalysisResult).join(Stock).order_by(
            AnalysisResult.analysis_date.desc()
        ).all()
        
        # Convert to dicts
        stocks_data = []
        for r in results:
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
        
        # Apply screen
        engine = ScreeningEngine()
        screen_result = engine.screen(
            stocks=stocks_data,
            filters=preset_def["filters"],
            logic=preset_def.get("logic", "AND"),
            sort_by=preset_def.get("sort_by", "combined_score"),
            sort_order=preset_def.get("sort_order", "desc"),
            page_size=limit,
        )
        
        # Display results
        console.print(f"\n[bold]{preset_def['name']}[/bold]: {preset_def['description']}")
        console.print(f"Found {screen_result['total']} stocks\n")
        
        table = Table()
        table.add_column("Rank", style="cyan", width=5)
        table.add_column("Ticker", style="green")
        table.add_column("Company")
        table.add_column("Score", justify="right")
        table.add_column("Rating")
        table.add_column("Upside", justify="right")
        
        for stock in screen_result["results"]:
            table.add_row(
                str(stock.get("rank", "")),
                stock.get("ticker", ""),
                stock.get("company_name", "")[:25],
                f"{stock.get('combined_score', 0):.1f}",
                stock.get("rating_category", ""),
                f"{stock.get('upside_pct', 0):.1f}%" if stock.get("upside_pct") else "N/A",
            )
        
        console.print(table)
        
        if output:
            with open(output, "w") as f:
                json.dump(screen_result, f, indent=2, default=str)
            console.print(f"\n[green]Results saved to {output}[/green]")
    
    finally:
        session.close()


def _run_compounder_screen(
    limit: int = 20,
    strong_only: bool = False,
    output: Optional[Path] = None,
):
    """
    Run the Long-Term Compounder classification screen.
    
    This is a FILTER, not a score. It classifies stocks as:
    - STRUCTURAL: Reliable long-term compounders
    - CYCLICAL: Returns tied to external cycles
    - OPTIONALITY: High potential but uncertain
    """
    from equity_analyzer.screening.compounder import CompounderClassifier
    from equity_analyzer.screening.historical_fetcher import fetch_batch_historicals
    from equity_analyzer.storage.models import AnalysisResult, Stock, get_session
    
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        # Load latest analysis per stock (avoid duplicates)
        from sqlalchemy import func
        subq = session.query(
            AnalysisResult.stock_id,
            func.max(AnalysisResult.analysis_date).label('max_date')
        ).group_by(AnalysisResult.stock_id).subquery()
        
        results = session.query(AnalysisResult).join(Stock).join(
            subq,
            (AnalysisResult.stock_id == subq.c.stock_id) &
            (AnalysisResult.analysis_date == subq.c.max_date)
        ).order_by(AnalysisResult.combined_score.desc()).all()
        
        # Deduplicate results (handle TCS vs TCS.NS)
        unique_results = {}
        for r in results:
            # Normalize ticker (remove suffix)
            normalized = r.stock.ticker.replace(".NS", "").replace(".BO", "")
            
            # Keep the one with higher score, or if equal, the one with suffix
            if normalized not in unique_results:
                unique_results[normalized] = r
            else:
                existing = unique_results[normalized]
                if r.combined_score > existing.combined_score:
                    unique_results[normalized] = r
                elif r.combined_score == existing.combined_score:
                    # Prefer .NS version if scores equal
                    if ".NS" in r.stock.ticker and ".NS" not in existing.stock.ticker:
                        unique_results[normalized] = r
        
        # Use deduplicated list
        results = list(unique_results.values())
        # Re-sort by score
        results.sort(key=lambda x: x.combined_score or 0, reverse=True)
        
        console.print("\n[bold cyan]🏆 Long-Term Compounder Screen[/bold cyan]")
        console.print("Identifying structural compounders for 10-20 year holding\n")
        
        # 1. Fetch historical data on-demand
        tickers = []
        ticker_map = {}  # ticker -> stock_result
        
        for r in results:
            # Ensure .NS suffix for Yahoo
            ticker = r.stock.ticker
            yahoo_ticker = f"{ticker}.NS" if not ticker.endswith(".NS") and not ticker.endswith(".BO") else ticker
            tickers.append(yahoo_ticker)
            ticker_map[yahoo_ticker] = r
            # Also map original ticker just in case
            ticker_map[ticker] = r
        
        console.print(f"Fetching historical financials for {len(tickers)} stocks...")
        
        # Progress bar is handled inside fetch_batch_historicals
        historical_data_map = asyncio.run(fetch_batch_historicals(tickers))
        
        # 2. Run Classification
        classifier = CompounderClassifier()
        compounders = []
        
        with Progress(transient=True) as progress:
            task = progress.add_task("[cyan]Classifying...", total=len(results))
            
            for r in results:
                # Resolve ticker
                ticker = r.stock.ticker
                yahoo_ticker = f"{ticker}.NS" if not ticker.endswith(".NS") and not ticker.endswith(".BO") else ticker
                historical = historical_data_map.get(yahoo_ticker, [])
                
                # Build stock data dict from analysis result
                stock_data = {
                    "ticker": r.stock.ticker,
                    "company_name": r.stock.company_name,
                    "sector": r.stock.sector,
                    "industry": r.stock.industry,
                    "roce": None,
                    "roe": None,
                    "ebitda_margin": None,
                    "debt_to_equity": None,
                    "combined_score": r.combined_score,
                    "fundamental_score": r.fundamental_score,
                    "risk_score": r.risk_score,
                }
                
                # Try to extract data from breakdowns
                fundamental_breakdown = r.get_fundamental_breakdown()
                if fundamental_breakdown:
                    breakdown = fundamental_breakdown.get("breakdown", {})
                    if "returns" in breakdown and isinstance(breakdown["returns"], dict):
                        stock_data["roce"] = breakdown["returns"].get("roce")
                        stock_data["roe"] = breakdown["returns"].get("roe")
                
                # Fallback heuristics based on scores if data missing
                stock_data["roce"] = stock_data.get("roce") or (
                    15 + (r.fundamental_score - 50) * 0.5 if r.fundamental_score else 12
                )
                stock_data["roe"] = stock_data.get("roe") or stock_data["roce"]
                stock_data["ebitda_margin"] = 20 if r.fundamental_score and r.fundamental_score > 60 else 12
                
                # Run classification with historical data
                result = classifier.classify(stock_data, historical_data=historical)
                
                if result["Compounder_Flag"]:
                    if strong_only and result["Compounder_Strength"] != "STRONG":
                        progress.update(task, advance=1)
                        continue
                    
                    compounders.append({
                        "ticker": r.stock.ticker,
                        "company_name": r.stock.company_name,
                        "sector": r.stock.sector,
                        "score": r.combined_score,
                        "strength": result["Compounder_Strength"],
                        "type": result["Compounder_Type"],
                        "confidence": result.get("Compounder_Confidence", "LOW"),
                        "checks_passed": result["Passed_Checks"],
                        "notes": result["Compounder_Notes"],
                    })
                
                progress.update(task, advance=1)
        
        # Sort by checks passed, then by score
        compounders.sort(key=lambda x: (-x["checks_passed"], -x["score"]))
        compounders = compounders[:limit]
        
        # Display results
        filter_label = "[STRONG only]" if strong_only else ""
        console.print(f"Found [bold green]{len(compounders)}[/bold green] compounders {filter_label}\n")
        
        table = Table()
        table.add_column("Rank", style="cyan", width=5)
        table.add_column("Ticker", style="green")
        table.add_column("Company")
        table.add_column("Sector") # Removed specific width
        table.add_column("Score", justify="right")
        table.add_column("Strength", style="bold")
        table.add_column("Type")
        table.add_column("Conf.", style="bold")
        table.add_column("Checks", justify="right")
        
        for i, comp in enumerate(compounders, 1):
            strength = comp["strength"]
            if strength == "STRONG":
                strength_display = f"[green]{strength}[/green]"
            elif strength == "MODERATE":
                strength_display = f"[yellow]{strength}[/yellow]"
            else:
                strength_display = f"[dim]{strength}[/dim]"
            
            comp_type = comp["type"]
            if comp_type == "STRUCTURAL":
                type_display = f"[cyan]{comp_type}[/cyan]"
            elif comp_type == "OPTIONALITY":
                type_display = f"[magenta]{comp_type}[/magenta]"
            else:
                type_display = f"[dim]{comp_type}[/dim]"
                
            confidence = comp["confidence"]
            if confidence == "HIGH":
                conf_display = f"[green]{confidence}[/green]"
            elif confidence == "MEDIUM":
                conf_display = f"[yellow]{confidence}[/yellow]"
            else:
                conf_display = f"[red]{confidence}[/red]"
            
            table.add_row(
                str(i),
                comp["ticker"],
                (comp["company_name"] or "")[:20],
                (comp["sector"] or "")[:12],
                f"{comp['score']:.1f}",
                strength_display,
                type_display,
                conf_display,
                f"{comp['checks_passed']}/7",
            )
        
        console.print(table)
        
        console.print("\n[dim]Legend:[/dim]")
        console.print("  [green]STRONG[/green] = ≥6 checks passed")
        console.print("  [yellow]MODERATE[/yellow] = 4-5 checks passed")
        console.print("  [cyan]STRUCTURAL[/cyan] = Favorable sector, reliable compounding")
        console.print("  [magenta]OPTIONALITY[/magenta] = Skeptical sector but passes criteria")
        console.print("  [bold]Conf.[/bold] = High (5+ yrs), Medium (3+ yrs), Low (<3 yrs data)")
        
        if output:
            with open(output, "w") as f:
                json.dump(compounders, f, indent=2, default=str)
            console.print(f"\n[green]Results saved to {output}[/green]")
    
    finally:
        session.close()


@app.command()
def leaderboard(
    sector: Annotated[Optional[str], typer.Argument(help="Filter by sector")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", help="Number of results")] = 30,
    output: Annotated[Optional[Path], typer.Option("--output", "-o", help="Export to JSON")] = None,
):
    """
    Display the investment leaderboard.
    
    Examples:
        equity-analyzer leaderboard
        equity-analyzer leaderboard --sector "IT Services" -n 10
    """
    _leaderboard_impl(sector, limit, output)


def _leaderboard_impl(sector: Optional[str], limit: int, output: Optional[Path]):
    """Internal implementation of leaderboard command."""
    from equity_analyzer.ranking import LeaderboardGenerator
    from equity_analyzer.storage.models import AnalysisResult, Stock, get_session
    from sqlalchemy import func
    
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        # Subquery to get latest analysis date for each stock
        latest_dates = session.query(
            AnalysisResult.stock_id,
            func.max(AnalysisResult.analysis_date).label('max_date')
        ).group_by(AnalysisResult.stock_id).subquery()

        # Join to get only latest results
        query = session.query(AnalysisResult).join(Stock).join(
            latest_dates,
            (AnalysisResult.stock_id == latest_dates.c.stock_id) & 
            (AnalysisResult.analysis_date == latest_dates.c.max_date)
        )
        
        if sector:
            query = query.filter(Stock.sector == sector)
        
        # Remove limit from query to allow post-query deduplication
        query = query.order_by(AnalysisResult.combined_score.desc())
        
        results = query.all()
        
        if not results:
            console.print("[yellow]No analysis results found. Run 'equity-analyzer batch' first.[/yellow]")
            return
            
        # Deduplicate results (handle TCS vs TCS.NS)
        unique_results = {}
        for r in results:
            # Normalize ticker (remove suffix)
            normalized = r.stock.ticker.replace(".NS", "").replace(".BO", "")
            
            # Keep the one with higher score, or if equal, the one with suffix
            if normalized not in unique_results:
                unique_results[normalized] = r
            else:
                existing = unique_results[normalized]
                if r.combined_score > existing.combined_score:
                    unique_results[normalized] = r
                elif r.combined_score == existing.combined_score:
                    # Prefer .NS version if scores equal
                    if ".NS" in r.stock.ticker and ".NS" not in existing.stock.ticker:
                        unique_results[normalized] = r
        
        # Use deduplicated list
        results = list(unique_results.values())
        # Re-sort by score
        results.sort(key=lambda x: x.combined_score or 0, reverse=True)
        
        # Apply limit after deduplication
        if limit:
            results = results[:limit]
        
        # Display as table
        table = Table(title=f"Investment Leaderboard{' - ' + sector if sector else ''}")
        table.add_column("Rank", style="cyan", width=5)
        table.add_column("Ticker", style="green")
        table.add_column("Company", max_width=25)
        table.add_column("Sector", max_width=15)
        table.add_column("Score", justify="right")
        table.add_column("Rating", justify="center")
        table.add_column("Fair Value", justify="right")
        table.add_column("Upside", justify="right")
        table.add_column("Confidence")
        
        for rank, r in enumerate(results, 1):
            rating_display = f"{r.rating_emoji or ''} {r.rating_category or ''}"
            upside = f"{r.upside_pct:.1f}%" if r.upside_pct else "N/A"
            fair_val = f"₹{r.fair_value:.0f}" if r.fair_value else "N/A"
            
            table.add_row(
                str(rank),
                r.stock.ticker,
                r.stock.company_name[:25] if r.stock.company_name else "",
                r.stock.sector[:15] if r.stock.sector else "",
                f"{r.combined_score:.1f}",
                rating_display,
                fair_val,
                upside,
                r.data_confidence or "N/A",
            )
        
        console.print(table)
        
        if output:
            # Export full data
            data = []
            for r in results:
                data.append({
                    "ticker": r.stock.ticker,
                    "company_name": r.stock.company_name,
                    "sector": r.stock.sector,
                    "combined_score": r.combined_score,
                    "rating_category": r.rating_category,
                    "fair_value": r.fair_value,
                    "upside_pct": r.upside_pct,
                    "analysis_date": r.analysis_date.isoformat() if r.analysis_date else None,
                })
            
            with open(output, "w") as f:
                json.dump(data, f, indent=2, default=str)
            console.print(f"\n[green]Leaderboard exported to {output}[/green]")
    
    finally:
        session.close()


@app.command()
def info(
    ticker: Annotated[str, typer.Argument(help="Stock ticker")],
    detailed: Annotated[bool, typer.Option("--detailed", "-d", help="Show full pillar breakdowns")] = False,
):
    """
    Display detailed analysis info for a stock.
    
    Examples:
        equity-analyzer info TCS.NS
        equity-analyzer info TCS.NS --detailed
    """
    _info_impl(ticker, detailed)


def _info_impl(ticker: str, detailed: bool):
    """Internal implementation of info command."""
    from equity_analyzer.storage.models import AnalysisResult, Stock, get_session
    
    session_gen = get_session()
    session = next(session_gen)
    
    try:
        stock = session.query(Stock).filter_by(ticker=ticker.upper()).first()
        
        if not stock:
            console.print(f"[red]Stock {ticker} not found in database.[/red]")
            console.print("Run 'equity-analyzer analyze {ticker}' first.")
            return

        # Get latest analysis
        analysis = session.query(AnalysisResult).filter_by(
            stock_id=stock.id
        ).order_by(
            AnalysisResult.analysis_date.desc()
        ).first()
        
        if not analysis:
            console.print(f"[yellow]No analysis found for {ticker}.[/yellow]")
            return
        
        if detailed:
            _display_full_detailed_breakdown(stock, analysis)
        else:
            _display_detailed_info(stock, analysis)
    
    finally:
        session.close()


@app.command()
def init_db():
    """
    Initialize the database tables.
    """
    from equity_analyzer.storage.models import Base, engine
    
    console.print("[blue]Initializing database...[/blue]")
    Base.metadata.create_all(engine)
    console.print("[green]Database initialized successfully![/green]")


def _display_analysis_result(result: dict):
    """Display analysis result in rich format."""
    rating = result.get("rating", {})
    
    # Header panel
    header = f"""
[bold]{result.get('company_name', result.get('ticker'))}[/bold] ({result.get('ticker')})
Sector: {result.get('sector', 'N/A')} | Industry: {result.get('industry', 'N/A')}
Market Cap: ₹{result.get('market_cap', 0)/10000000:.0f} Cr | Price: ₹{result.get('current_price', 0):.2f}
    """
    console.print(Panel(header.strip(), title="Stock Info"))
    
    # Rating panel
    rating_text = f"""
{rating.get('emoji', '')} [bold]{rating.get('label', 'N/A')}[/bold]

Combined Score: [bold cyan]{result.get('combined_score', 0):.1f}[/bold cyan] / 100
Fair Value: {f"₹{result['fair_value']:.2f}" if result.get('fair_value') else "N/A"} | Upside: {f"{result['upside_pct']:.1f}%" if result.get('upside_pct') else "N/A"}
Confidence: {result.get('data_confidence', 'N/A')} ({result.get('data_completeness', 0):.0f}% complete)

[italic]{rating.get('rationale', '')}[/italic]
    """
    console.print(Panel(rating_text.strip(), title="Investment Rating"))
    
    # Score breakdown table
    table = Table(title="Five-Pillar Breakdown")
    table.add_column("Pillar", style="cyan")
    table.add_column("Score", justify="right")
    table.add_column("Weight", justify="right")
    table.add_column("Contribution", justify="right")
    
    weights = {"fundamental": 40, "competitive": 0, "risk": 25, "valuation": 25, "forecast": 10}
    
    for pillar, weight in weights.items():
        score = result.get(f"{pillar}_score", 0) or 0
        contribution = score * weight / 100
        table.add_row(
            pillar.capitalize(),
            f"{score:.1f}",
            f"{weight}%",
            f"{contribution:.1f}",
        )
    
    console.print(table)
    
    # Key points
    positives = result.get("top_positives", [])
    risks = result.get("top_risks", [])
    
    if positives:
        console.print("\n[bold green]✅ Key Positives:[/bold green]")
        for p in positives[:3]:
            console.print(f"  • {p}")
    
    if risks:
        console.print("\n[bold yellow]⚠️ Key Risks:[/bold yellow]")
        for r in risks[:3]:
            console.print(f"  • {r}")


def _display_detailed_info(stock, analysis):
    """Display detailed stock info."""
    console.print(f"\n[bold cyan]{stock.ticker}[/bold cyan] - {stock.company_name or ''}")
    console.print(f"Sector: {stock.sector} | Industry: {stock.industry}")
    console.print(f"Analysis Date: {analysis.analysis_date}")
    console.print()
    
    console.print("[bold]Scores:[/bold]")
    console.print(f"  Combined: {analysis.combined_score:.1f}")
    console.print(f"  Fundamental: {analysis.fundamental_score:.1f}")
    console.print(f"  Competitive: {analysis.competitive_score:.1f}")
    console.print(f"  Risk: {analysis.risk_score:.1f}")
    console.print(f"  Valuation: {analysis.valuation_score:.1f}")
    console.print(f"  Forecast: {analysis.forecast_score:.1f}")
    console.print()
    
    console.print(f"[bold]Rating:[/bold] {analysis.rating_emoji} {analysis.rating_category}")
    console.print(f"[bold]Fair Value:[/bold] ₹{analysis.fair_value:.2f}" if analysis.fair_value else "")
    console.print(f"[bold]Upside:[/bold] {analysis.upside_pct:.1f}%" if analysis.upside_pct else "")
    console.print()
    
    if analysis.rationale:
        console.print(f"[bold]Rationale:[/bold] {analysis.rationale}")


def _display_full_detailed_breakdown(stock, analysis):
    """Display comprehensive analysis breakdown with all pillar details."""
    import json
    
    console.print("\n" + "=" * 80)
    console.print(f"[bold cyan]📊 {stock.ticker} - FULL DETAILED ANALYSIS[/bold cyan]")
    console.print("=" * 80)
    
    # Company Info
    console.print(f"\n[bold]🏢 COMPANY INFO[/bold]")
    console.print(f"   Name: {stock.company_name or 'N/A'}")
    console.print(f"   Sector: {stock.sector or 'N/A'}")
    console.print(f"   Industry: {stock.industry or 'N/A'}")
    console.print(f"   Analysis Date: {analysis.analysis_date}")
    
    # Combined Score Summary
    console.print(f"\n[bold]📈 COMBINED SCORE: {analysis.combined_score:.1f}[/bold]")
    console.print(f"   Rating: {analysis.rating_emoji} {analysis.rating_category}")
    console.print(f"   Fair Value: ₹{analysis.fair_value:.2f}" if analysis.fair_value else "   Fair Value: N/A")
    console.print(f"   Current Price: ₹{analysis.current_price:.2f}" if analysis.current_price else "   Current Price: N/A")
    console.print(f"   Upside: {analysis.upside_pct:.1f}%" if analysis.upside_pct else "   Upside: N/A")
    console.print(f"   Data Confidence: {analysis.data_confidence or 'N/A'}")
    
    # Score Overview Table
    table = Table(title="Score Overview", show_header=True)
    table.add_column("Pillar", style="cyan")
    table.add_column("Score", justify="right", style="bold")
    table.add_column("Weight", justify="right")
    
    weights = {"Fundamental": "40%", "Competitive": "0%", "Risk": "25%", "Valuation": "25%", "Forecast": "10%"}
    scores = {
        "Fundamental": analysis.fundamental_score,
        "Competitive": analysis.competitive_score,
        "Risk": analysis.risk_score,
        "Valuation": analysis.valuation_score,
        "Forecast": analysis.forecast_score,
    }
    
    for pillar, weight in weights.items():
        score = scores.get(pillar)
        score_str = f"{score:.1f}" if score else "N/A"
        table.add_row(pillar, score_str, weight)
    
    console.print(table)
    
    # Helper function to display pillar breakdown
    def display_pillar_breakdown(title: str, breakdown: dict, emoji: str):
        console.print(f"\n[bold]{emoji} {title} (Score: {breakdown.get('score', 'N/A')})[/bold]")
        console.print("   " + "─" * 50)
        
        # Display sub-scores/breakdown
        if breakdown.get("breakdown"):
            console.print("   [bold]Sub-scores:[/bold]")
            for key, value in breakdown["breakdown"].items():
                if isinstance(value, dict):
                    sub_score = value.get("score", "N/A")
                    console.print(f"      {key}: {sub_score}")
                else:
                    console.print(f"      {key}: {value}")
        
        # Display positives
        if breakdown.get("positives"):
            console.print("   [bold green]✅ Positives:[/bold green]")
            for p in breakdown["positives"][:5]:
                console.print(f"      • {p}")
        
        # Display negatives
        if breakdown.get("negatives"):
            console.print("   [bold red]❌ Negatives:[/bold red]")
            for n in breakdown["negatives"][:5]:
                console.print(f"      • {n}")
        
        # Display warnings
        if breakdown.get("warnings"):
            console.print("   [bold yellow]⚠️ Warnings:[/bold yellow]")
            for w in breakdown["warnings"][:3]:
                console.print(f"      • {w}")
    
    # Parse and display each pillar breakdown
    fundamental = analysis.get_fundamental_breakdown()
    if fundamental:
        display_pillar_breakdown("FUNDAMENTAL ANALYSIS", fundamental, "📊")
    
    competitive = analysis.get_competitive_breakdown()
    if competitive:
        display_pillar_breakdown("COMPETITIVE ANALYSIS", competitive, "🏆")
    
    risk = analysis.get_risk_breakdown()
    if risk:
        display_pillar_breakdown("RISK ANALYSIS", risk, "⚠️")
    
    valuation = analysis.get_valuation_breakdown()
    if valuation:
        display_pillar_breakdown("VALUATION ANALYSIS", valuation, "💰")
        # Extra valuation details
        if valuation.get("fair_value"):
            console.print(f"      Fair Value: ₹{valuation['fair_value']}")
        if valuation.get("upside_pct") is not None:
            console.print(f"      Upside %: {valuation['upside_pct']:.1f}%")
        if valuation.get("effective_upside_pct") is not None:
            console.print(f"      Effective Upside: {valuation['effective_upside_pct']:.1f}%")
    
    forecast = analysis.get_forecast_breakdown()
    if forecast:
        display_pillar_breakdown("FORECAST ANALYSIS", forecast, "🔮")
        # Model forecasts
        if forecast.get("model_forecasts"):
            console.print("   [bold]Model Predictions:[/bold]")
            for model, pred in forecast["model_forecasts"].items():
                console.print(f"      {model}: {pred}")
        if forecast.get("ensemble_prediction"):
            console.print(f"      Ensemble: {forecast['ensemble_prediction']}")
    
    # Top Positives and Risks
    if analysis.top_positives:
        try:
            positives = json.loads(analysis.top_positives)
            if positives:
                console.print("\n[bold green]🌟 TOP INVESTMENT POSITIVES[/bold green]")
                for p in positives[:5]:
                    console.print(f"   • {p}")
        except json.JSONDecodeError:
            pass
    
    if analysis.top_risks:
        try:
            risks = json.loads(analysis.top_risks)
            if risks:
                console.print("\n[bold yellow]⚠️ TOP RISKS[/bold yellow]")
                for r in risks[:5]:
                    console.print(f"   • {r}")
        except json.JSONDecodeError:
            pass
    
    # Key Assumptions
    if analysis.key_assumptions:
        try:
            assumptions = json.loads(analysis.key_assumptions)
            if assumptions:
                console.print("\n[bold]📋 KEY ASSUMPTIONS[/bold]")
                for a in assumptions[:3]:
                    console.print(f"   • {a}")
        except json.JSONDecodeError:
            pass
    
    # Data Gaps
    if analysis.data_gaps:
        try:
            gaps = json.loads(analysis.data_gaps)
            if gaps:
                console.print("\n[bold yellow]📊 DATA GAPS[/bold yellow]")
                for g in gaps[:5]:
                    console.print(f"   • {g}")
        except json.JSONDecodeError:
            pass
    
    # AI Summary
    if analysis.ai_summary:
        try:
            ai_data = json.loads(analysis.ai_summary)
            if ai_data:
                console.print("\n[bold]🤖 AI MOAT ANALYSIS[/bold]")
                if isinstance(ai_data, dict):
                    if ai_data.get("moat_strength"):
                        console.print(f"   Moat Strength: {ai_data['moat_strength']}")
                    if ai_data.get("summary"):
                        console.print(f"   Summary: {ai_data['summary']}")
                else:
                    console.print(f"   {ai_data}")
        except json.JSONDecodeError:
            pass
    
    console.print("\n" + "=" * 80)


@app.command()
def run():
    """
    Launch the interactive analysis menu.
    """
    from rich.prompt import Prompt, Confirm
    
    # Show header
    header = Panel(
        "\n[bold green]Welcome to the Indian Equity Analyzer[/bold green]\n"
        "An agentic system for fundamental stock analysis.\n"
        "\n[italic]Type 'exit' at any prompt to quit.[/italic]",
        title="👋 Welcome",
        expand=False,
        border_style="green"
    )
    console.print(header)

    while True:
        console.print("\n[bold cyan]What would you like to do?[/bold cyan]")
        console.print("1. 🔍 Analyze Stocks (Fresh Analysis)")
        console.print("2. 📊 View Leaderboard")
        console.print("3. 🏆 Run Long-Term Compounder Screen")
        console.print("4. ℹ️  View Stock Details")
        console.print("5. 📜 List/Run Screens")
        console.print("6. ❓ Help / Info")
        console.print("7. 🚪 Exit")
        
        choice = Prompt.ask("Select an option", choices=["1", "2", "3", "4", "5", "6", "7"], default="2")
        
        try:
            if choice == "1":
                mode = Prompt.ask("Analysis Mode", choices=["Single", "Batch"], default="Single")
                if mode == "Single":
                    ticker = Prompt.ask("Enter Ticker (e.g. TCS.NS)")
                    if ticker and ticker.lower() != 'exit':
                        use_ai = Confirm.ask("Enable AI Analysis?", default=True)
                        asyncio.run(_analyze_impl(ticker, use_ai=use_ai, save_to_db=True, output=None))
                else:
                    tickers_input = Prompt.ask("Enter Tickers (comma separated) or 'universe'", default="universe")
                    if tickers_input.lower() != 'exit':
                        workers = int(Prompt.ask("Concurrent Workers", default="3"))
                        use_ai = Confirm.ask("Enable AI Analysis?", default=True)
                        force = Confirm.ask("Force fresh analysis (ignore checkpoints)?", default=False)
                        asyncio.run(_batch_impl(tickers_input, workers=workers, use_ai=use_ai, output=None, resume=not force))
                    
            elif choice == "2":
                sector = Prompt.ask("Filter by Sector (Optional, press Enter to skip)")
                limit_str = Prompt.ask("Limit results", default="20")
                if sector == "": sector = None
                if limit_str.lower() != 'exit':
                    _leaderboard_impl(sector=sector, limit=int(limit_str), output=None)
                
            elif choice == "3":
                strong_only = Confirm.ask("Show STRONGEST compounders only?", default=False)
                _run_compounder_screen(limit=30, strong_only=strong_only, output=None)
                
            elif choice == "4":
                ticker = Prompt.ask("Enter Ticker to View")
                if ticker and ticker.lower() != 'exit':
                    detailed = Confirm.ask("Show Detailed Breakdown?", default=True)
                    _info_impl(ticker, detailed)
            
            elif choice == "5":
                _screen_impl(None, list_presets=True, limit=20, output=None, strong_only=False)
                preset = Prompt.ask("Enter Preset Name to Run (or press Enter to cancel)")
                if preset and preset.lower() != 'exit':
                     _screen_impl(preset, list_presets=False, limit=20, output=None, strong_only=False)
                     
            elif choice == "6":
                help_text = """
[bold]System Overview[/bold]
This tool performs fundamental analysis on Indian stocks using a "Survival-First" approach.

[bold]Key Concepts[/bold]
- [bold]Combined Score (0-100)[/bold]: Weighted average of Fundamentals, Risk, Valuation, and Forecast.
- [bold]Rating[/bold]: BUY (>65), HOLD (50-65), AVOID (<45).
- [bold]Compounder[/bold]: High-quality business suitable for 10yr+ holding.

[bold]Outputs[/bold]
- Results are saved to a local database (`data/equity_analysis.db`).
- Visual reports are shown in the console.
- You can export JSONs via the CLI commands.
                """
                console.print(Panel(help_text.strip(), title="Help & System Info"))

            elif choice == "7":
                console.print("[green]Goodbye![/green]")
                break
        
        except Exception as e:
            console.print(f"[red]Error in menu action: {e}[/red]")
        
        console.print("\n[dim]Press Enter to continue...[/dim]")
        input()


if __name__ == "__main__":
    app()
