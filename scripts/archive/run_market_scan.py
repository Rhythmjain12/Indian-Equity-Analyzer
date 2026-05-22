import asyncio
import csv
import json
import logging
import subprocess
import sys
from pathlib import Path
from datetime import datetime
import time

import httpx
import pandas as pd
import yfinance as yf
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
logger = logging.getLogger("market_scan")
console = Console()

NSE_EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
MCAP_THRESHOLD_INR = 2000 * 10000000  # 2000 Crores
CACHE_DIR = Path("data/cache/market_scan")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

def fetch_nse_tickers():
    """Download list of all active NSE equity tickers."""
    cache_file = CACHE_DIR / f"nse_equity_L_{datetime.now().date()}.csv"
    
    if cache_file.exists():
        console.print(f"[green]Using cached NSE Equity List: {cache_file}[/green]")
        df = pd.read_csv(cache_file)
    else:
        console.print("[yellow]Fetching NSE Equity List from nsearchives...[/yellow]")
        try:
            with httpx.Client(headers=HEADERS, timeout=30.0) as client:
                resp = client.get(NSE_EQUITY_URL)
                resp.raise_for_status()
                with open(cache_file, "wb") as f:
                    f.write(resp.content)
            df = pd.read_csv(cache_file)
        except Exception as e:
            console.print(f"[red]Failed to fetch NSE list: {e}[/red]")
            return []

    # Filter out ETFs/Bonds if possible, but EQUITY_L is mostly stocks.
    # Expected columns: SYMBOL, NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT, ISIN, FACE VALUE
    # Filter for SERIES = 'EQ' or 'BE' (Equity)
    if 'SERIES' in df.columns:
        df = df[df['SERIES'].isin(['EQ', 'BE'])]
    
    tickers = [f"{sym}.NS" for sym in df['SYMBOL'].tolist()]
    console.print(f"[green]Found {len(tickers)} equity tickers.[/green]")
    return tickers

def chunks(lst, n):
    """Yield successive n-sized chunks from lst."""
    for i in range(0, len(lst), n):
        yield lst[i:i + n]

def filter_by_mcap(tickers):
    """Filter tickers with Market Cap > Threshold using yfinance."""
    qualified_file = CACHE_DIR / "qualified_tickers_2000cr.json"
    
    if qualified_file.exists():
        console.print(f"[green]Using existing qualified list from {qualified_file}[/green]")
        with open(qualified_file) as f:
            return json.load(f)

    console.print(f"[yellow]Filtering {len(tickers)} stocks for Market Cap > ₹2000 Cr...[/yellow]")
    
    qualified = []
    
    # Process in chunks to avoid overwhelming yfinance
    chunk_size = 50
    total_chunks = (len(tickers) + chunk_size - 1) // chunk_size
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
    ) as progress:
        task = progress.add_task("[cyan]Filtering...", total=len(tickers))
        
        for chunk in chunks(tickers, chunk_size):
            try:
                # yfinance batch fetch
                # 'tickers' obj doesn't fetch immediately, we need to access .tickers
                # Using Tickers(list) is faster than loop
                tkrs = yf.Tickers(" ".join(chunk))
                
                # Fetch info in a loop because Tickers.info isn't a direct batch property for filtering efficiently
                # Wait, retrieving .info for all might be slow.
                # 'download' gets price, but we need shares outstanding for mcap.
                # Optimization: info is slow. 
                # Alternative: Use fast_info approach?
                
                for ticker_symbol in chunk:
                    try:
                        ticker = tkrs.tickers[ticker_symbol]
                        # Use fast_info if available (newer yfinance)
                        mcap = None
                        if hasattr(ticker, 'fast_info'):
                            mcap = ticker.fast_info.market_cap
                        
                        if mcap is None:
                            # Fallback to info (slower)
                            mcap = ticker.info.get("marketCap")
                        
                        if mcap and mcap >= MCAP_THRESHOLD_INR:
                            qualified.append(ticker_symbol)
                    except Exception:
                        pass # Ignore fetch errors
                    
                    progress.advance(task)
            
            except Exception as e:
                console.print(f"[red]Batch error: {e}[/red]")
            
            # Rate limit mitigation
            time.sleep(1) 

    console.print(f"[green]Found {len(qualified)} stocks matching criteria![/green]")
    
    # Save result
    with open(qualified_file, "w") as f:
        json.dump(qualified, f)
        
    return qualified

def run_analysis(qualified_tickers):
    """Run equity-analyzer batch command in chunks."""
    
    chunk_size = 20
    total = len(qualified_tickers)
    console.print(f"[bold cyan]Starting Analysis for {total} stocks...[/bold cyan]")
    
    # Load progress if exists
    processed_file = CACHE_DIR / "processed_tickers.json"
    processed = set()
    if processed_file.exists():
        with open(processed_file) as f:
            processed = set(json.load(f))
            
    remaining = [t for t in qualified_tickers if t not in processed]
    console.print(f"[yellow]Skipping {len(processed)} already processed stocks. {len(remaining)} remaining.[/yellow]")
    
    batch_count = 0
    
    for chunk in chunks(remaining, chunk_size):
        ticker_str = ",".join(chunk)
        cmd = [
            "equity-analyzer", "batch", ticker_str, "--workers", "3", "--no-ai"
        ]
        
        console.print(f"\n[bold]Processing Batch {batch_count + 1} ({len(chunk)} stocks)[/bold]")
        subprocess.run(cmd)
        
        # Mark as processed
        processed.update(chunk)
        with open(processed_file, "w") as f:
            json.dump(list(processed), f)
            
        batch_count += 1
        
        # Show leaderboard every ~3 batches (60 stocks)
        if batch_count % 3 == 0:
            console.print("\n[bold green]Current Leaderboard Snapshot:[/bold green]")
            subprocess.run(["equity-analyzer", "leaderboard", "--limit", "20"])
            time.sleep(5) # Cool down

if __name__ == "__main__":
    tickers = fetch_nse_tickers()
    if not tickers:
        sys.exit(1)
        
    qualified = filter_by_mcap(tickers)
    if not qualified:
        console.print("[red]No stocks qualified![/red]")
        sys.exit(1)
        
    run_analysis(qualified)
