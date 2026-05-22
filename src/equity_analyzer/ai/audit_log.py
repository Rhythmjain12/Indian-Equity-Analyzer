"""
LLM audit logging for compliance and debugging.
"""

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from equity_analyzer.storage.models import LLMAuditLog, get_session


logger = logging.getLogger(__name__)


class LLMAuditLogger:
    """
    Audit logger for all LLM API calls.
    
    Logs:
    - Prompt (truncated)
    - Sanitized input
    - Raw response
    - Parsed response
    - Timing and success status
    """
    
    def log_call(
        self,
        stock_id: int | None,
        prompt: str,
        sanitized_input: str,
        model: str,
        raw_response: str | None,
        parsed_response: dict[str, Any] | None,
        response_time_ms: int,
        success: bool,
        error_message: str | None = None,
        tokens_used: int | None = None,
    ) -> int | None:
        """
        Log an LLM API call.
        
        Returns:
            Log entry ID if successful, None otherwise
        """
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            log_entry = LLMAuditLog(
                stock_id=stock_id,
                prompt=prompt[:5000],  # Truncate long prompts
                sanitized_input=sanitized_input[:5000] if sanitized_input else None,
                model=model,
                raw_response=raw_response[:10000] if raw_response else None,
                parsed_response=json.dumps(parsed_response) if parsed_response else None,
                called_at=datetime.utcnow(),
                response_time_ms=response_time_ms,
                tokens_used=tokens_used,
                success=success,
                error_message=error_message,
            )
            
            session.add(log_entry)
            session.commit()
            
            return log_entry.id
            
        except Exception as e:
            session.rollback()
            logger.exception(f"Failed to log LLM call: {e}")
            return None
        
        finally:
            session.close()
    
    def get_recent_calls(
        self,
        limit: int = 100,
        stock_id: int | None = None,
        success_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Get recent LLM calls for review."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            query = session.query(LLMAuditLog)
            
            if stock_id:
                query = query.filter(LLMAuditLog.stock_id == stock_id)
            
            if success_only:
                query = query.filter(LLMAuditLog.success == True)
            
            query = query.order_by(LLMAuditLog.called_at.desc())
            query = query.limit(limit)
            
            results = []
            for log in query.all():
                results.append({
                    "id": log.id,
                    "stock_id": log.stock_id,
                    "model": log.model,
                    "called_at": log.called_at.isoformat() if log.called_at else None,
                    "response_time_ms": log.response_time_ms,
                    "success": log.success,
                    "error_message": log.error_message,
                    "tokens_used": log.tokens_used,
                    "prompt_preview": log.prompt[:200] if log.prompt else None,
                })
            
            return results
            
        finally:
            session.close()
    
    def get_call_details(self, log_id: int) -> dict[str, Any] | None:
        """Get full details of a specific LLM call."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            log = session.query(LLMAuditLog).filter_by(id=log_id).first()
            
            if not log:
                return None
            
            return {
                "id": log.id,
                "stock_id": log.stock_id,
                "prompt": log.prompt,
                "sanitized_input": log.sanitized_input,
                "model": log.model,
                "raw_response": log.raw_response,
                "parsed_response": json.loads(log.parsed_response) if log.parsed_response else None,
                "called_at": log.called_at.isoformat() if log.called_at else None,
                "response_time_ms": log.response_time_ms,
                "tokens_used": log.tokens_used,
                "success": log.success,
                "error_message": log.error_message,
            }
            
        finally:
            session.close()
    
    def get_stats(
        self,
        days: int = 7,
    ) -> dict[str, Any]:
        """Get LLM usage statistics."""
        from datetime import timedelta
        
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            cutoff = datetime.utcnow() - timedelta(days=days)
            
            query = session.query(LLMAuditLog).filter(
                LLMAuditLog.called_at >= cutoff
            )
            
            all_logs = query.all()
            
            total_calls = len(all_logs)
            successful_calls = sum(1 for l in all_logs if l.success)
            failed_calls = total_calls - successful_calls
            
            response_times = [l.response_time_ms for l in all_logs if l.response_time_ms]
            avg_response_time = sum(response_times) / len(response_times) if response_times else 0
            
            tokens = [l.tokens_used for l in all_logs if l.tokens_used]
            total_tokens = sum(tokens)
            
            return {
                "period_days": days,
                "total_calls": total_calls,
                "successful_calls": successful_calls,
                "failed_calls": failed_calls,
                "success_rate": successful_calls / total_calls if total_calls else 0,
                "avg_response_time_ms": avg_response_time,
                "total_tokens_used": total_tokens,
            }
            
        finally:
            session.close()
