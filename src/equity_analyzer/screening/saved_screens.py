"""
Saved screens management for user-defined filters.
"""

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from equity_analyzer.storage.models import SavedScreen, get_session


logger = logging.getLogger(__name__)


class SavedScreenManager:
    """
    Manage user-saved screening filters.
    
    Provides:
    - Create/update/delete saved screens
    - List saved screens
    - Load screen for execution
    """
    
    def save_screen(
        self,
        name: str,
        filters: list[dict[str, Any]],
        description: str | None = None,
        logic: str = "AND",
        sort_by: str = "combined_score",
        sort_order: str = "desc",
    ) -> dict[str, Any]:
        """
        Save a screen definition.
        
        Args:
            name: Unique name for the screen
            filters: List of filter definitions
            description: Optional description
            logic: Filter logic (AND/OR)
            sort_by: Default sort field
            sort_order: Default sort order
        
        Returns:
            Saved screen details
        """
        screen_data = {
            "filters": filters,
            "logic": logic,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            # Check if exists
            existing = session.query(SavedScreen).filter_by(name=name).first()
            
            if existing:
                existing.filters = json.dumps(screen_data)
                existing.description = description
            else:
                new_screen = SavedScreen(
                    name=name,
                    description=description,
                    filters=json.dumps(screen_data),
                )
                session.add(new_screen)
            
            session.commit()
            
            return {
                "success": True,
                "name": name,
                "description": description,
                "created": not bool(existing),
            }
            
        except Exception as e:
            session.rollback()
            logger.exception(f"Error saving screen: {e}")
            return {"success": False, "error": str(e)}
        
        finally:
            session.close()
    
    def get_screen(self, name: str) -> dict[str, Any] | None:
        """Get a saved screen by name."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            screen = session.query(SavedScreen).filter_by(name=name).first()
            
            if not screen:
                return None
            
            screen_data = json.loads(screen.filters)
            
            return {
                "id": screen.id,
                "name": screen.name,
                "description": screen.description,
                "filters": screen_data.get("filters", []),
                "logic": screen_data.get("logic", "AND"),
                "sort_by": screen_data.get("sort_by", "combined_score"),
                "sort_order": screen_data.get("sort_order", "desc"),
                "created_at": screen.created_at.isoformat() if screen.created_at else None,
                "last_run_at": screen.last_run_at.isoformat() if screen.last_run_at else None,
            }
            
        finally:
            session.close()
    
    def list_screens(self) -> list[dict[str, Any]]:
        """List all saved screens."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            screens = session.query(SavedScreen).order_by(SavedScreen.name).all()
            
            result = []
            for screen in screens:
                screen_data = json.loads(screen.filters)
                result.append({
                    "id": screen.id,
                    "name": screen.name,
                    "description": screen.description,
                    "filter_count": len(screen_data.get("filters", [])),
                    "created_at": screen.created_at.isoformat() if screen.created_at else None,
                    "last_run_at": screen.last_run_at.isoformat() if screen.last_run_at else None,
                })
            
            return result
            
        finally:
            session.close()
    
    def delete_screen(self, name: str) -> bool:
        """Delete a saved screen."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            screen = session.query(SavedScreen).filter_by(name=name).first()
            
            if not screen:
                return False
            
            session.delete(screen)
            session.commit()
            
            return True
            
        except Exception as e:
            session.rollback()
            logger.exception(f"Error deleting screen: {e}")
            return False
        
        finally:
            session.close()
    
    def update_last_run(self, name: str) -> None:
        """Update the last_run_at timestamp for a screen."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            screen = session.query(SavedScreen).filter_by(name=name).first()
            
            if screen:
                screen.last_run_at = datetime.utcnow()
                session.commit()
            
        except Exception as e:
            session.rollback()
            logger.warning(f"Error updating last_run: {e}")
        
        finally:
            session.close()
    
    def duplicate_screen(
        self,
        source_name: str,
        new_name: str,
    ) -> dict[str, Any] | None:
        """Duplicate an existing screen with a new name."""
        source = self.get_screen(source_name)
        
        if not source:
            return None
        
        return self.save_screen(
            name=new_name,
            filters=source["filters"],
            description=f"Copy of {source_name}",
            logic=source["logic"],
            sort_by=source["sort_by"],
            sort_order=source["sort_order"],
        )
