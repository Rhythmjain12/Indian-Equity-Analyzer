import asyncio
import csv
import json
import logging
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime

import httpx
import pandas as pd
from rich.console import Console

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
console = Console()

CACHE_DIR = Path("data/cache/market_scan")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

INDICES = {
    "NIFTY 500": "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    "NIFTY MICROCAP 250": "https://nsearchives.nseindia.com/content/indices/ind_niftymicrocap250list.csv"
}

def fetch_tickers_from_csv(url, name):
    """Download and parse NSE Index CSV."""
    cache_file = CACHE_DIR / f"{name.replace(' ', '_')}_{datetime.now().date()}.csv"
    
    if not cache_file.exists():
        console.print(f"[yellow]Fetching {name} list...[/yellow]")
        try:
            with httpx.Client(headers=HEADERS, timeout=30.0) as client:
                resp = client.get(url)
                resp.raise_for_status()
                with open(cache_file, "wb") as f:
                    f.write(resp.content)
        except Exception as e:
            console.print(f"[red]Failed to fetch {name}: {e}[/red]")
            return []
    
    try:
        df = pd.read_csv(cache_file)
        # Verify column name (usually 'Symbol')
        col = 'Symbol' if 'Symbol' in df.columns else 'mkt' # Fallback check needed
        if 'Symbol' not in df.columns:
             # Try finding the column
             possible = [c for c in df.columns if 'Symbol' in c or 'Ticker' in c]
             if possible: col = possible[0]
        
        tickers = [f"{sym}.NS" for sym in df[col].tolist()]
        console.print(f"[green]Loaded {len(tickers)} tickers from {name}[/green]")
        return tickers
    except Exception as e:
        console.print(f"[red]Error parsing {name}: {e}[/red]")
        return []

def chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]

def run_analysis_pipeline():
    all_tickers = set()
    for name, url in INDICES.items():
        tickers = fetch_tickers_from_csv(url, name)
        all_tickers.update(tickers)
    
    unique_tickers = sorted(list(all_tickers))
    console.print(f"[bold cyan]Total Universe Identified: {len(unique_tickers)} stocks[/bold cyan]")
    
    processed_file = CACHE_DIR / "processed_tickers_fast.json"
    processed = set()
    if processed_file.exists():
        with open(processed_file) as f:
            processed = set(json.load(f))
            
    remaining = [t for t in unique_tickers if t not in processed]
    console.print(f"[yellow]Skipping {len(processed)} already processed. {len(remaining)} to go.[/yellow]")
    
    if not remaining:
        console.print("[green]All stocks processed![/green]")
        return

    # Process in batches
    chunk_size = 20
    batch_count = 0
    total_chunks = (len(remaining) + chunk_size - 1) // chunk_size
    
    for chunk in chunks(remaining, chunk_size):
        ticker_str = ",".join(chunk)
        console.print(f"\n[bold]Processing Batch {batch_count + 1}/{total_chunks} ({len(chunk)} stocks)[/bold]")
        
        cmd = [
            "equity-analyzer", "batch", ticker_str, "--workers", "3", "--no-ai"
        ]
        
        try:
            subprocess.run(cmd, check=True)
            
            # Save progress
            processed.update(chunk)
            with open(processed_file, "w") as f:
                json.dump(list(processed), f)
            
            batch_count += 1
            
            # Update Leaderboard every 3 batches (60 stocks)
            if batch_count % 3 == 0:
                console.print("\n[bold green]--- Leaderboard Update ---[/bold green]")
                subprocess.run(["equity-analyzer", "leaderboard", "--limit", "15"])
                time.sleep(2)
                
        except Exception as e:
            console.print(f"[red]Batch failed: {e}[/red]")
            # Continue to next batch? or stop?
            # Ideally stop to fix, but for bulk scan, maybe continue
            pass

if __name__ == "__main__":
    run_analysis_pipeline()
