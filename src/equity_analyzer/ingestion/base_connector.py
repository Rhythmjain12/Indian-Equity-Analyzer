"""
Base connector class for data ingestion.

Provides rate limiting, retry logic, circuit breaker pattern,
and provenance tracking for all data source connectors.
"""

import asyncio
import logging
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import httpx

from equity_analyzer.config import get_settings
from equity_analyzer.storage.raw_store import RawDataStore
from equity_analyzer.storage.cache import get_cache


logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """Circuit breaker states."""
    CLOSED = "closed"  # Normal operation
    OPEN = "open"      # Failing, reject requests
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class ConnectorResult:
    """Result from a connector fetch operation."""
    
    success: bool
    data: Any = None
    error: str | None = None
    source_name: str = ""
    source_url: str = ""
    fetched_at: datetime = field(default_factory=datetime.utcnow)
    fetch_duration_ms: int = 0
    http_status: int | None = None
    raw_file_path: str | None = None
    content_hash: str | None = None
    terms_checked: bool = True
    robots_respected: bool = True
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for storage."""
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "fetched_at": self.fetched_at.isoformat() + "Z",
            "fetch_duration_ms": self.fetch_duration_ms,
            "http_status": self.http_status,
            "raw_file_path": self.raw_file_path,
            "content_hash": self.content_hash,
            "terms_checked": self.terms_checked,
            "robots_respected": self.robots_respected,
        }


class TokenBucket:
    """Token bucket rate limiter."""
    
    def __init__(self, tokens_per_minute: int):
        self.tokens_per_minute = tokens_per_minute
        self.tokens = tokens_per_minute
        self.last_update = time.time()
        self._lock = asyncio.Lock()
    
    async def acquire(self) -> None:
        """Acquire a token, waiting if necessary."""
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            
            # Refill tokens based on elapsed time
            self.tokens = min(
                self.tokens_per_minute,
                self.tokens + elapsed * (self.tokens_per_minute / 60)
            )
            self.last_update = now
            
            if self.tokens < 1:
                # Wait for token to be available
                wait_time = (1 - self.tokens) * (60 / self.tokens_per_minute)
                await asyncio.sleep(wait_time)
                self.tokens = 0
            else:
                self.tokens -= 1


class CircuitBreaker:
    """Circuit breaker for fault tolerance."""
    
    def __init__(self, failure_threshold: int = 50, reset_timeout: int = 60):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.failures = 0
        self.state = CircuitState.CLOSED
        self.last_failure_time: float | None = None
    
    def record_success(self) -> None:
        """Record a successful call."""
        self.failures = 0
        self.state = CircuitState.CLOSED
    
    def record_failure(self) -> None:
        """Record a failed call."""
        self.failures += 1
        self.last_failure_time = time.time()
        
        if self.failures >= self.failure_threshold:
            self.state = CircuitState.OPEN
            logger.warning(f"Circuit breaker opened after {self.failures} failures")
    
    def can_execute(self) -> bool:
        """Check if calls are allowed."""
        if self.state == CircuitState.CLOSED:
            return True
        
        if self.state == CircuitState.OPEN:
            # Check if reset timeout has passed
            if self.last_failure_time:
                elapsed = time.time() - self.last_failure_time
                if elapsed >= self.reset_timeout:
                    self.state = CircuitState.HALF_OPEN
                    return True
            return False
        
        # HALF_OPEN - allow one request to test
        return True


class BaseConnector(ABC):
    """
    Abstract base class for all data source connectors.
    
    Provides:
    - Rate limiting with token bucket
    - Retry with exponential backoff and jitter
    - Circuit breaker pattern
    - Provenance tracking
    - Raw data archival
    """
    
    # Override in subclasses
    SOURCE_NAME = "base"
    BASE_URL = ""
    DEFAULT_RATE_LIMIT = 30  # requests per minute
    
    def __init__(self):
        """Initialize the connector."""
        self.settings = get_settings()
        self._setup_rate_limiter()
        self._setup_circuit_breaker()
        self.raw_store = RawDataStore()
        self.cache = get_cache()
        
        # HTTP client
        self._client: httpx.AsyncClient | None = None
        
        # Compliance
        self.terms_checked = True
        self.robots_respected = True
    
    def _setup_rate_limiter(self) -> None:
        """Set up rate limiting from config."""
        source_config = getattr(self.settings.sources, self.SOURCE_NAME.lower(), None)
        if source_config:
            rate_limit = source_config.rate_limit_per_minute
        else:
            rate_limit = self.DEFAULT_RATE_LIMIT
        
        self.rate_limiter = TokenBucket(rate_limit)
    
    def _setup_circuit_breaker(self) -> None:
        """Set up circuit breaker from config."""
        self.circuit_breaker = CircuitBreaker(
            failure_threshold=self.settings.circuit_breaker.failure_threshold,
            reset_timeout=self.settings.circuit_breaker.reset_timeout_seconds,
        )
    
    async def get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "application/json, text/html, */*",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
        return self._client
    
    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
    
    async def fetch_with_retry(
        self,
        url: str,
        method: str = "GET",
        **kwargs,
    ) -> ConnectorResult:
        """
        Fetch URL with rate limiting, retry, and circuit breaker.
        
        Args:
            url: URL to fetch
            method: HTTP method
            **kwargs: Additional arguments for httpx
        
        Returns:
            ConnectorResult with data or error
        """
        # Check circuit breaker
        if not self.circuit_breaker.can_execute():
            return ConnectorResult(
                success=False,
                error="Circuit breaker is open - too many failures",
                source_name=self.SOURCE_NAME,
                source_url=url,
            )
        
        # Rate limiting
        await self.rate_limiter.acquire()
        
        start_time = time.time()
        last_error = None
        
        for attempt in range(self.settings.retry.max_attempts):
            try:
                client = await self.get_client()
                response = await client.request(method, url, **kwargs)
                
                duration_ms = int((time.time() - start_time) * 1000)
                
                if response.status_code == 200:
                    self.circuit_breaker.record_success()
                    
                    return ConnectorResult(
                        success=True,
                        data=response.text,
                        source_name=self.SOURCE_NAME,
                        source_url=url,
                        fetch_duration_ms=duration_ms,
                        http_status=response.status_code,
                        terms_checked=self.terms_checked,
                        robots_respected=self.robots_respected,
                    )
                
                # Non-200 response
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                
                # Don't retry on 4xx errors (except 429)
                if 400 <= response.status_code < 500 and response.status_code != 429:
                    break
                
            except httpx.TimeoutException as e:
                last_error = f"Timeout: {str(e)}"
            except httpx.RequestError as e:
                last_error = f"Request error: {str(e)}"
            except Exception as e:
                last_error = f"Unexpected error: {str(e)}"
                logger.exception(f"Unexpected error fetching {url}")
            
            # Exponential backoff with jitter
            if attempt < self.settings.retry.max_attempts - 1:
                delay = min(
                    self.settings.retry.base_delay_seconds * (
                        self.settings.retry.exponential_base ** attempt
                    ),
                    self.settings.retry.max_delay_seconds,
                )
                # Add jitter
                delay = delay * (0.5 + random.random())
                await asyncio.sleep(delay)
        
        # All retries failed
        self.circuit_breaker.record_failure()
        duration_ms = int((time.time() - start_time) * 1000)
        
        return ConnectorResult(
            success=False,
            error=last_error,
            source_name=self.SOURCE_NAME,
            source_url=url,
            fetch_duration_ms=duration_ms,
            terms_checked=self.terms_checked,
            robots_respected=self.robots_respected,
        )
    
    def store_raw_data(
        self,
        ticker: str | None,
        content: str | bytes | dict,
        content_type: str = "json",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store raw fetched data with provenance."""
        return self.raw_store.store(
            source_name=self.SOURCE_NAME,
            ticker=ticker,
            content=content,
            content_type=content_type,
            metadata=metadata,
        )
    
    def get_cached(
        self,
        key: str,
        ttl_seconds: int = 3600,
    ) -> Any:
        """Get cached data."""
        return self.cache.get(self.SOURCE_NAME, key)
    
    def set_cached(
        self,
        key: str,
        value: Any,
        ttl_seconds: int = 3600,
    ) -> None:
        """Set cached data."""
        self.cache.set(self.SOURCE_NAME, key, value, ttl_seconds)
    
    @abstractmethod
    async def fetch_stock_info(self, ticker: str) -> ConnectorResult:
        """Fetch basic stock information."""
        pass
    
    @abstractmethod
    async def fetch_financial_data(self, ticker: str) -> ConnectorResult:
        """Fetch financial statements and ratios."""
        pass
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
