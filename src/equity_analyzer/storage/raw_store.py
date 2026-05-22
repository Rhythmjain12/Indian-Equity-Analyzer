"""
Raw data store for immutable storage of fetched data.

All raw API responses and scraped content are stored here with full provenance.
"""

import hashlib
import json
import gzip
from datetime import datetime
from pathlib import Path
from typing import Any

from equity_analyzer.config import get_settings


class RawDataStore:
    """
    Immutable raw data storage manager.
    
    Stores raw fetches organized by source and date with SHA256 hashing
    for integrity verification.
    """
    
    def __init__(self, base_dir: str | Path | None = None):
        """Initialize the raw data store."""
        if base_dir is None:
            settings = get_settings()
            base_dir = settings.storage.raw_data_dir
        
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
    
    def store(
        self,
        source_name: str,
        ticker: str | None,
        content: str | bytes | dict,
        content_type: str = "json",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Store raw content immutably.
        
        Args:
            source_name: Name of the data source (nse, bse, yahoo, etc.)
            ticker: Stock ticker (optional for general data)
            content: Raw content to store
            content_type: Type of content (json, html, csv)
            metadata: Additional metadata to store
        
        Returns:
            Dictionary with storage details including file path and hash
        """
        timestamp = datetime.utcnow()
        
        # Custom JSON encoder for pandas types
        def json_serializer(obj):
            if hasattr(obj, 'isoformat'):
                return obj.isoformat()
            elif hasattr(obj, 'item'):  # numpy types
                return obj.item()
            elif hasattr(obj, 'tolist'):  # numpy arrays
                return obj.tolist()
            else:
                return str(obj)
        
        # Convert content to bytes
        if isinstance(content, dict):
            content_bytes = json.dumps(content, indent=2, ensure_ascii=False, default=json_serializer).encode("utf-8")
        elif isinstance(content, str):
            content_bytes = content.encode("utf-8")
        else:
            content_bytes = content
        
        # Compute hash
        content_hash = hashlib.sha256(content_bytes).hexdigest()
        
        # Create directory structure: source/YYYY-MM-DD/
        date_str = timestamp.strftime("%Y-%m-%d")
        source_dir = self.base_dir / source_name / date_str
        source_dir.mkdir(parents=True, exist_ok=True)
        
        # Create filename
        time_str = timestamp.strftime("%H%M%S%f")
        ticker_part = f"_{ticker}" if ticker else ""
        filename = f"{time_str}{ticker_part}.{content_type}.gz"
        file_path = source_dir / filename
        
        # Store compressed content
        with gzip.open(file_path, "wb") as f:
            f.write(content_bytes)
        
        # Create metadata file
        meta = {
            "source_name": source_name,
            "ticker": ticker,
            "content_type": content_type,
            "fetched_at": timestamp.isoformat() + "Z",
            "content_hash": content_hash,
            "byte_size": len(content_bytes),
            "compressed_size": file_path.stat().st_size,
            "file_path": str(file_path),
            **(metadata or {}),
        }
        
        meta_path = file_path.with_suffix(".meta.json")
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)
        
        return meta
    
    def retrieve(self, file_path: str | Path) -> tuple[bytes, dict[str, Any]]:
        """
        Retrieve raw content by file path.
        
        Args:
            file_path: Path to the stored file
        
        Returns:
            Tuple of (content_bytes, metadata)
        """
        file_path = Path(file_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"Raw file not found: {file_path}")
        
        # Read compressed content
        with gzip.open(file_path, "rb") as f:
            content = f.read()
        
        # Read metadata
        meta_path = file_path.with_suffix(".meta.json")
        if meta_path.exists():
            with open(meta_path, "r") as f:
                metadata = json.load(f)
        else:
            metadata = {}
        
        # Verify hash if available
        if "content_hash" in metadata:
            computed_hash = hashlib.sha256(content).hexdigest()
            if computed_hash != metadata["content_hash"]:
                raise ValueError(
                    f"Content hash mismatch! Expected {metadata['content_hash']}, "
                    f"got {computed_hash}"
                )
        
        return content, metadata
    
    def retrieve_json(self, file_path: str | Path) -> tuple[dict[str, Any], dict[str, Any]]:
        """Retrieve and parse JSON content."""
        content, metadata = self.retrieve(file_path)
        return json.loads(content.decode("utf-8")), metadata
    
    def list_files(
        self,
        source_name: str | None = None,
        ticker: str | None = None,
        date_start: datetime | None = None,
        date_end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """
        List stored files with optional filters.
        
        Args:
            source_name: Filter by source
            ticker: Filter by ticker
            date_start: Start date filter
            date_end: End date filter
        
        Returns:
            List of file metadata dictionaries
        """
        results = []
        
        # Determine search directories
        if source_name:
            source_dirs = [self.base_dir / source_name]
        else:
            source_dirs = [d for d in self.base_dir.iterdir() if d.is_dir()]
        
        for source_dir in source_dirs:
            if not source_dir.exists():
                continue
            
            for date_dir in source_dir.iterdir():
                if not date_dir.is_dir():
                    continue
                
                # Parse date from directory name
                try:
                    dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d")
                except ValueError:
                    continue
                
                # Apply date filters
                if date_start and dir_date < date_start:
                    continue
                if date_end and dir_date > date_end:
                    continue
                
                # Find metadata files
                for meta_file in date_dir.glob("*.meta.json"):
                    with open(meta_file, "r") as f:
                        metadata = json.load(f)
                    
                    # Apply ticker filter
                    if ticker and metadata.get("ticker") != ticker:
                        continue
                    
                    results.append(metadata)
        
        return sorted(results, key=lambda x: x.get("fetched_at", ""), reverse=True)
    
    def get_latest_fetch(
        self,
        source_name: str,
        ticker: str | None = None,
    ) -> dict[str, Any] | None:
        """Get the most recent fetch for a source/ticker combination."""
        files = self.list_files(source_name=source_name, ticker=ticker)
        return files[0] if files else None
    
    def cleanup_old_files(self, days_to_keep: int = 30) -> int:
        """
        Remove files older than specified days.
        
        Args:
            days_to_keep: Number of days to retain
        
        Returns:
            Number of files removed
        """
        from datetime import timedelta
        
        cutoff = datetime.utcnow() - timedelta(days=days_to_keep)
        removed = 0
        
        for source_dir in self.base_dir.iterdir():
            if not source_dir.is_dir():
                continue
            
            for date_dir in source_dir.iterdir():
                if not date_dir.is_dir():
                    continue
                
                try:
                    dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d")
                except ValueError:
                    continue
                
                if dir_date < cutoff:
                    # Remove all files in directory
                    for file in date_dir.iterdir():
                        file.unlink()
                        removed += 1
                    date_dir.rmdir()
        
        return removed
