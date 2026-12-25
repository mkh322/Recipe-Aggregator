from pathlib import Path
import os
import shutil
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]

# A packaged Windows application must keep mutable data outside its install folder.
if getattr(sys, "frozen", False):
    APP_DATA_DIR = Path(os.getenv("APPDATA", Path.home())) / "RecipeAggregator"
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH = APP_DATA_DIR / "recipes.sqlite3"
    bundled_db = ROOT / "database" / "recipes.sqlite3"
    if not DB_PATH.exists() and bundled_db.exists():
        shutil.copy2(bundled_db, DB_PATH)
    UPLOADS_DIR = APP_DATA_DIR / "uploads"
    LOGS_DIR = APP_DATA_DIR / "logs"
else:
    APP_DATA_DIR = ROOT
    DB_PATH = ROOT / "database" / "recipes.sqlite3"
    UPLOADS_DIR = ROOT / "frontend" / "uploads"
    LOGS_DIR = ROOT / "logs"

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def rows_to_dicts(rows):
    return [dict(row) for row in rows]
