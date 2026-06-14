# app/db.py
import os
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

# Determine appropriate DB location (writable /tmp on Vercel)
if os.getenv("VERCEL"):
    DB_DIR = Path("/tmp")
else:
    DB_DIR = Path(__file__).resolve().parent.parent

DB_PATH = DB_DIR / "generations.db"

def get_connection():
    """Get sqlite connection with dict factory for easy usage."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize SQLite database and create tables if they do not exist."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS generations (
                generation_id TEXT PRIMARY KEY,
                prompt TEXT NOT NULL,
                template_type TEXT NOT NULL,
                status TEXT NOT NULL,
                repository_url TEXT,
                github_pages_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                error_message TEXT
            )
        """)
        conn.commit()
    print(f"Database initialized at {DB_PATH}")

def create_generation(generation_id: str, prompt: str, template_type: str) -> Dict[str, Any]:
    """Create a new generation record in the database."""
    now = datetime.utcnow().isoformat()
    status = "generating"
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO generations (
                generation_id, prompt, template_type, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (generation_id, prompt, template_type, status, now, now))
        conn.commit()
    
    return {
        "generation_id": generation_id,
        "prompt": prompt,
        "template_type": template_type,
        "status": status,
        "repository_url": None,
        "github_pages_url": None,
        "created_at": now,
        "updated_at": now,
        "error_message": None
    }

def update_generation(generation_id: str, **kwargs) -> bool:
    """
    Update field values for a specific generation.
    Accepts: status, repository_url, github_pages_url, error_message, template_type
    """
    allowed_fields = {"status", "repository_url", "github_pages_url", "error_message", "template_type"}
    update_data = {k: v for k, v in kwargs.items() if k in allowed_fields}
    if not update_data:
        return False

    update_data["updated_at"] = datetime.utcnow().isoformat()
    
    set_clause = ", ".join(f"{field} = ?" for field in update_data.keys())
    values = list(update_data.values())
    values.append(generation_id)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            UPDATE generations 
            SET {set_clause} 
            WHERE generation_id = ?
        """, values)
        conn.commit()
        updated = cursor.rowcount > 0
    return updated

def get_generation(generation_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve a single generation record by its ID."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM generations WHERE generation_id = ?", (generation_id,))
        row = cursor.fetchone()
        if row:
            return dict(row)
    return None

def get_all_generations() -> List[Dict[str, Any]]:
    """Retrieve all generation records, ordered by created_at descending."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM generations ORDER BY created_at DESC")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
