# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import sqlite3
import sqlite_vec
import struct
from contextlib import contextmanager
from datetime import datetime, timedelta
import config

EMBEDDING_DIMENSIONS = 768


@contextmanager
def get_db_connection():
    """
    Context manager that opens a SQLite connection with sqlite-vec loaded,
    commits on success, rolls back on exception, and always closes the connection.
    """
    conn = sqlite3.connect(config.get_db_path())
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"❌ Database Error: {e}")
        raise
    finally:
        conn.close()


def init_db():
    """Initializes the metadata, chunk text, vector, and cached insights tables."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")

        # 1. Main Metadata Table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                entry_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT '',
                filename TEXT UNIQUE NOT NULL,
                tags TEXT NOT NULL DEFAULT '#journal'
            )
        ''')

        # 2. Chunks Table (Holds the actual split paragraphs)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER,
                text TEXT
            )
        ''')

        # 3. Vector Table linking directly to chunk_id
        cursor.execute(f'''
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_entries USING vec0(
                chunk_id INTEGER PRIMARY KEY,
                embedding float[{EMBEDDING_DIMENSIONS}]
            )
        ''')

        # 4. Cached Insights Table (Persists entry, weekly, and monthly analyses)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS insights (
                scope TEXT PRIMARY KEY,
                content TEXT,
                updated_at TEXT
            )
        ''')


def save_metadata(
    title: str,
    entry_date: str,
    created_at: str,
    filename: str,
    tags: str,
) -> int:
    """Inserts a new entry's metadata and returns its database ID."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO entries (title, entry_date, created_at, filename, tags)
            VALUES (?, ?, ?, ?, ?)
        ''', (title, entry_date, created_at, filename, tags))
        return cursor.lastrowid


def save_chunks(entry_id: int, chunks_list: list[tuple[str, list[float]]]):
    """Saves multiple text chunks and their vectors for a single entry."""
    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Wipe old vectors and chunks for this entry in one sweep
        cursor.execute('''
            DELETE FROM vec_entries
            WHERE chunk_id IN (SELECT id FROM chunks WHERE entry_id = ?)
        ''', (entry_id,))
        cursor.execute('DELETE FROM chunks WHERE entry_id = ?', (entry_id,))

        # 2. Insert new chunks and their serialized float32 vectors
        for chunk_text, vector in chunks_list:
            cursor.execute(
                'INSERT INTO chunks (entry_id, text) VALUES (?, ?)',
                (entry_id, chunk_text)
            )
            new_chunk_id = cursor.lastrowid
            vector_bytes = sqlite_vec.serialize_float32(vector)
            cursor.execute(
                'INSERT INTO vec_entries (chunk_id, embedding) VALUES (?, ?)',
                (new_chunk_id, vector_bytes)
            )


def search_similar_chunks(query_vector: list[float], limit: int = 3) -> list[dict]:
    """Searches for specific paragraphs semantically closest to the query vector."""
    query_bytes = sqlite_vec.serialize_float32(query_vector)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT
                entries.title,
                entries.entry_date,
                entries.filename,
                chunks.text as chunk_text,
                vec_entries.distance
            FROM vec_entries
            JOIN chunks ON chunks.id = vec_entries.chunk_id
            JOIN entries ON entries.id = chunks.entry_id
            WHERE vec_entries.embedding MATCH ? AND k = ?
            ORDER BY distance
        ''', (query_bytes, limit))
        return [dict(row) for row in cursor.fetchall()]


def get_all_entries() -> list[dict]:
    """Retrieves all entry metadata sorted newest-first by entry_date and created_at."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, title, entry_date, created_at, filename, tags
            FROM entries
            ORDER BY entry_date DESC, created_at DESC, id DESC
        ''')
        return [dict(row) for row in cursor.fetchall()]


def get_entries_in_window(days: int) -> list[dict]:
    """Retrieves all entries whose entry_date falls within the past N days, sorted chronologically."""
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, title, entry_date, created_at, filename, tags
            FROM entries
            WHERE entry_date >= ?
              AND entry_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
            ORDER BY entry_date ASC, created_at ASC, id ASC
        ''', (cutoff,))
        return [dict(row) for row in cursor.fetchall()]


def get_entry_by_filename(filename: str):
    """Fetches a single entry's metadata by its unique filename."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM entries WHERE filename = ?', (filename,))
        row = cursor.fetchone()
        return dict(row) if row else None


def get_all_vectors_and_metadata() -> list[dict]:
    """Fetches all chunks, their metadata, and deserializes their float32 vectors."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT
                entries.title,
                entries.entry_date,
                entries.filename,
                chunks.text as chunk_text,
                vec_entries.embedding
            FROM vec_entries
            JOIN chunks ON chunks.id = vec_entries.chunk_id
            JOIN entries ON entries.id = chunks.entry_id
            ORDER BY chunks.id ASC
        ''')

        results = []
        for row in cursor.fetchall():
            vector = struct.unpack(f"{EMBEDDING_DIMENSIONS}f", row["embedding"])
            results.append({
                "title": row["title"],
                "entry_date": row["entry_date"],
                "filename": row["filename"],
                "chunk_text": row["chunk_text"],
                "vector": vector
            })
        return results


def update_metadata(
    old_filename: str,
    new_filename: str,
    new_title: str,
    new_entry_date: str,
    new_tags: str,
):
    """Updates an existing entry's title, subject date, tags, and filename without altering created_at."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE entries
            SET title = ?, entry_date = ?, tags = ?, filename = ?
            WHERE filename = ?
        ''', (new_title, new_entry_date, new_tags, new_filename, old_filename))


def delete_entry(filename: str):
    """Cascading delete to wipe an entry, its text chunks, and its vectors."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM entries WHERE filename = ?', (filename,))
        row = cursor.fetchone()

        if row:
            entry_id = row["id"]
            cursor.execute('''
                DELETE FROM vec_entries
                WHERE chunk_id IN (SELECT id FROM chunks WHERE entry_id = ?)
            ''', (entry_id,))
            cursor.execute('DELETE FROM chunks WHERE entry_id = ?', (entry_id,))
            cursor.execute('DELETE FROM entries WHERE id = ?', (entry_id,))


def clear_all_entries():
    """Wipes all data from the database while keeping the table structures intact."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM vec_entries')
        cursor.execute('DELETE FROM chunks')
        cursor.execute('DELETE FROM entries')
        cursor.execute('DELETE FROM insights')


# --- INSIGHT CACHE OPERATIONS ---
def save_insight(scope: str, content: str):
    """Saves or updates a generated insight for a given scope ('entry', 'weekly', 'monthly')."""
    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR REPLACE INTO insights (scope, content, updated_at)
            VALUES (?, ?, ?)
        ''', (scope, content, updated_at))


def get_all_insights() -> dict[str, str]:
    """Retrieves all cached insights as a dictionary mapping {scope: content}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT scope, content FROM insights')
        return {row["scope"]: row["content"] for row in cursor.fetchall()}


def clear_insights(scopes: list[str] = None):
    """Deletes cached insights for specific scopes, or wipes all insights if scopes is None."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if scopes:
            placeholders = ",".join("?" for _ in scopes)
            cursor.execute(f'DELETE FROM insights WHERE scope IN ({placeholders})', scopes)
        else:
            cursor.execute('DELETE FROM insights')