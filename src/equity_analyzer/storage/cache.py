"""
Cache manager for the Indian Equity Analyzer.

Provides disk-based caching with TTL support.
"""

import json
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from diskcache import Cache

from equity_analyzer.config import get_settings


class CacheManager:
    """
    Cache manager with disk-based storage.
    
    Supports TTL-based expiration and key namespacing.
    """
    
    def __init__(self, cache_dir: str | Path | None = None):
        """Initialize the cache manager."""
        if cache_dir is None:
            settings = get_settings()
            cache_dir = settings.storage.cache_dir
        
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        
        self._cache = Cache(str(cache_dir))
    
    def _make_key(self, namespace: str, key: str) -> str:
        """Create a namespaced cache key."""
        return f"{namespace}:{key}"
    
    def get(
        self,
        namespace: str,
        key: str,
        default: Any = None,
    ) -> Any:
        """
        Get a value from cache.
        
        Args:
            namespace: Cache namespace (e.g., 'nse', 'screener')
            key: Cache key
            default: Default value if not found
        
        Returns:
            Cached value or default
        """
        full_key = self._make_key(namespace, key)
        return self._cache.get(full_key, default)
    
    def set(
        self,
        namespace: str,
        key: str,
        value: Any,
        ttl_seconds: int | None = 3600,
    ) -> None:
        """
        Set a value in cache.
        
        Args:
            namespace: Cache namespace
            key: Cache key
            value: Value to cache
            ttl_seconds: Time-to-live in seconds (None for no expiration)
        """
        full_key = self._make_key(namespace, key)
        self._cache.set(full_key, value, expire=ttl_seconds)
    
    def delete(self, namespace: str, key: str) -> bool:
        """Delete a value from cache."""
        full_key = self._make_key(namespace, key)
        return self._cache.delete(full_key)
    
    def clear_namespace(self, namespace: str) -> int:
        """Clear all keys in a namespace."""
        count = 0
        prefix = f"{namespace}:"
        for key in list(self._cache):
            if key.startswith(prefix):
                del self._cache[key]
                count += 1
        return count
    
    def clear_all(self) -> None:
        """Clear the entire cache."""
        self._cache.clear()
    
    def get_or_set(
        self,
        namespace: str,
        key: str,
        factory: callable,
        ttl_seconds: int | None = 3600,
    ) -> Any:
        """
        Get from cache or compute and cache the result.
        
        Args:
            namespace: Cache namespace
            key: Cache key
            factory: Callable that returns the value if not cached
            ttl_seconds: TTL for newly cached values
        
        Returns:
            Cached or computed value
        """
        value = self.get(namespace, key)
        if value is None:
            value = factory()
            if value is not None:
                self.set(namespace, key, value, ttl_seconds)
        return value
    
    async def get_or_set_async(
        self,
        namespace: str,
        key: str,
        factory: callable,
        ttl_seconds: int | None = 3600,
    ) -> Any:
        """Async version of get_or_set."""
        value = self.get(namespace, key)
        if value is None:
            value = await factory()
            if value is not None:
                self.set(namespace, key, value, ttl_seconds)
        return value
    
    def hash_key(self, *args, **kwargs) -> str:
        """
        Create a hash key from arguments.
        
        Useful for caching function results based on inputs.
        """
        key_data = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True)
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        return {
            "size": len(self._cache),
            "volume": self._cache.volume(),
            "directory": str(self._cache.directory),
        }
    
    def close(self) -> None:
        """Close the cache."""
        self._cache.close()
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# Global cache instance
_cache_manager = None


def get_cache() -> CacheManager:
    """Get the global cache manager instance."""
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager()
    return _cache_manager
