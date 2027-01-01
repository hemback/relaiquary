# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

from datetime import datetime
import config
import db
import storage
from prompts import clean_ai_text


class AppController:
    """
    Mediates between the UI, the SQLite/Vector database, disk storage,
    and the background AI engine.
    """

    def __init__(self, ai_engine):
        self.ai_engine = ai_engine

    # --- ENTRY CRUD & STORAGE ---
    def get_all_entries(self) -> list[dict]:
        """Fetches all entries from the database for the Archive list."""
        return db.get_all_entries()

    def read_entry(self, filename: str) -> str:
        """Reads clean markdown body prose from disk (frontmatter stripped)."""
        return storage.read_markdown(filename)

    def read_entry_metadata(self, filename: str) -> dict:
        """Reads YAML frontmatter metadata from an entry file on disk."""
        meta, _ = storage.read_markdown_with_metadata(filename)
        return meta

    def get_latest_entry_text(self) -> str:
        """Fetches the clean markdown body of the most recent entry in the vault."""
        entries = db.get_all_entries()
        if not entries:
            return ""
        return self.read_entry(entries[0]["filename"]) or ""

    def save_entry(
        self,
        current_filename: str,
        raw_title: str,
        tags: str,
        content: str,
        described_date: str = None,
    ) -> tuple[str, bool]:
        """
        Saves a new or existing entry to disk atomically.
        - Frontmatter `date` stores the subject date ('YYYY-MM-DD') the entry relates to.
        - Frontmatter `created` and `edits` strictly use the real system clock (`datetime.now()`).
        - Editing an existing entry preserves `created`, appends to `edits`, and updates `date`
          (atomically renaming the file on disk only if the subject date or sanitized title changed).
        Returns (filename, is_update).
        """
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        title = raw_title.strip()
        final_tags = tags.strip() if tags.strip() else "#journal"

        # Wipe cached insights since the vault content has changed
        self.invalidate_insights()

        # UPDATING AN EXISTING ENTRY
        existing_entry = db.get_entry_by_filename(current_filename) if current_filename else None
        if existing_entry:
            meta, _ = storage.read_markdown_with_metadata(current_filename)

            entry_date_str = (
                storage.normalize_iso_date(described_date)
                or storage.normalize_iso_date(meta.get("date"))
                or storage.normalize_iso_date(existing_entry.get("entry_date"))
                or datetime.now().strftime("%Y-%m-%d")
            )
            created_str = (
                (meta.get("created") or "").strip()
                or (existing_entry.get("created_at") or "").strip()
                or now_str
            )

            edits = meta.get("edits", [])
            if isinstance(edits, str):
                edits = [edits] if edits.strip() else []
            elif not isinstance(edits, list):
                edits = []
            edits.append(now_str)

            updated_meta = {
                "date": entry_date_str,
                "title": title,
                "created": created_str,
                "edits": edits,
                "tags": final_tags,
            }
            # Preserve any extra custom frontmatter fields if present
            for key, value in meta.items():
                if key not in updated_meta:
                    updated_meta[key] = value

            # Rename the file on disk only when the entry's subject date or sanitized title changed
            date_changed = (entry_date_str != existing_entry.get("entry_date"))
            title_changed = (
                storage.sanitize_title(title)
                != storage.sanitize_title(existing_entry.get("title", ""))
            )

            if date_changed or title_changed:
                new_filename = storage.get_unique_filename(
                    date_str=entry_date_str,
                    title=title,
                    current_filename=current_filename,
                )
            else:
                new_filename = current_filename

            full_content = storage.inject_frontmatter(content, updated_meta)
            storage.write_markdown_atomic(
                target_filename=new_filename,
                content=full_content,
                old_filename=current_filename,
            )

            db.update_metadata(
                old_filename=current_filename,
                new_filename=new_filename,
                new_title=title,
                new_entry_date=entry_date_str,
                new_tags=final_tags,
            )

            entry = db.get_entry_by_filename(new_filename)
            if entry:
                self.ai_engine.queue_embedding(entry["id"], content)
                if config.is_insight_enabled("entry"):
                    latest_text = self.get_latest_entry_text()
                    if latest_text:
                        self.ai_engine.queue_periodic_insight("entry", latest_text)

            return new_filename, True

        # SAVING A BRAND NEW ENTRY
        entry_date_str = (
            storage.normalize_iso_date(described_date)
            or datetime.now().strftime("%Y-%m-%d")
        )

        meta = {
            "date": entry_date_str,
            "title": title,
            "created": now_str,  # True wall-clock creation timestamp
            "edits": [],
            "tags": final_tags,
        }

        new_filename = storage.get_unique_filename(date_str=entry_date_str, title=title)
        full_content = storage.inject_frontmatter(content, meta)

        storage.write_markdown_atomic(target_filename=new_filename, content=full_content)
        new_entry_id = db.save_metadata(title, entry_date_str, now_str, new_filename, final_tags)

        if config.is_insight_enabled("entry"):
            self.ai_engine.queue_embedding_and_insight(new_entry_id, content)
        else:
            self.ai_engine.queue_embedding(new_entry_id, content)

        return new_filename, False

    def delete_entry(self, filename: str):
        """Deletes an entry from disk and the database, and invalidates cached insights."""
        entry = db.get_entry_by_filename(filename)
        if entry and self.ai_engine:
            self.ai_engine.remove_pending_embedding(entry["id"])
        storage.delete_markdown(filename)
        db.delete_entry(filename)
        self.invalidate_insights()

    def rebuild_vault(self) -> int:
        """Wipes the database, re-scans disk metadata, and queues files for AI embedding."""
        db.init_db()
        db.clear_all_entries()

        md_files = storage.list_markdown_files()
        for filename in md_files:
            meta, content = storage.read_markdown_with_metadata(filename)
            content = content or ""

            mtime_date, mtime_ts = storage.get_file_mtime_iso(filename)
            entry_date = (
                storage.normalize_iso_date(meta.get("date"))
                or storage.normalize_iso_date((meta.get("created") or "")[:10])
                or mtime_date
            )
            created_at = (meta.get("created") or "").strip() or mtime_ts
            title = (meta.get("title") or "").strip()
            tags = (meta.get("tags") or "").strip() or "#journal"

            entry_id = db.save_metadata(title, entry_date, created_at, filename, tags)
            self.ai_engine.queue_embedding(entry_id, content)

        return len(md_files)

    # --- AI & INSIGHT ORCHESTRATION ---
    def get_cached_insights(self) -> dict[str, str]:
        """Returns all persisted insights from SQLite."""
        return db.get_all_insights()

    def save_insight(self, scope: str, raw_text: str) -> str:
        """Sanitizes a completed AI insight, saves it to SQLite, and returns the clean text."""
        clean = self.clean_ai_text(raw_text)
        if clean:
            db.save_insight(scope, clean)
        return clean

    def invalidate_insights(self, scopes: list[str] = None):
        """Clears cached insights from SQLite for the specified scopes (or all if None)."""
        db.clear_insights(scopes)

    def compile_periodic_context(self, days: int) -> str:
        """Compiles clean body prose from entries in the last N days for AI synthesis."""
        entries = db.get_entries_in_window(days)
        if not entries:
            return ""

        compiled = []
        for entry in entries:
            content = self.read_entry(entry["filename"]) or ""
            title_display = entry["title"] or "Untitled"
            compiled.append(
                f"\n--- Date: {entry['entry_date']} | Title: {title_display} ---\n{content}\n"
            )
        return "".join(compiled)

    def clean_ai_text(self, raw_text: str) -> str:
        """Delegates AI output sanitization to the prompts module."""
        return clean_ai_text(raw_text)