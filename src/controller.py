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
        described_date: str = None
    ) -> tuple[str, bool]:
        """
        Saves a new or existing entry to disk atomically.
        - Frontmatter metadata (`created`, `edits`) strictly uses the real system clock (`datetime.now()`).
        - `described_date` ('YYYY-MM-DD') is used ONLY when naming a brand new entry.
        - Editing an existing entry locks its original filename date.
        Returns (filename, is_update).
        """
        # True wall-clock timestamp for internal markdown metadata
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        title = raw_title.strip()
        final_tags = tags.strip() if tags.strip() else "#journal"

        # Wipe cached insights since the vault content has changed
        self.invalidate_insights()

        # UPDATING AN EXISTING ENTRY (Date is locked to current_filename)
        if current_filename and db.get_entry_by_filename(current_filename):
            meta, _ = storage.read_markdown_with_metadata(current_filename)

            # Ensure 'created' exists using real clock fallback if editing an older file without frontmatter
            if not meta.get("created"):
                meta["created"] = now_str

            # Append true wall-clock edit timestamp
            edits = meta.get("edits", [])
            if not isinstance(edits, list):
                edits = [edits]
            edits.append(now_str)
            meta["title"] = title
            meta["edits"] = edits
            meta["tags"] = final_tags

            # Extract the locked date from the existing filename
            locked_date, parsed_old_title, _, legacy_time = storage.parse_filename(current_filename)
            same_sanitized_title = (
                storage.sanitize_title(title) == storage.sanitize_title(parsed_old_title)
            )

            if not locked_date or (same_sanitized_title and not legacy_time):
                # Keep the exact same filename if the sanitized title didn't change
                new_filename = current_filename
            else:
                # Resolve a clean unique filename for the locked date and updated title
                new_filename = storage.get_unique_filename(
                    date_str=locked_date,
                    title=title,
                    current_filename=current_filename
                )

            full_content = storage.inject_frontmatter(content, meta)
            storage.write_markdown_atomic(
                target_filename=new_filename,
                content=full_content,
                old_filename=current_filename
            )

            db.update_metadata(current_filename, new_filename, title, final_tags)

            entry = db.get_entry_by_filename(new_filename)
            if entry:
                # Embed clean body content; only queue single-entry divination if enabled
                if config.is_insight_enabled("entry"):
                    self.ai_engine.queue_embedding_and_insight(entry["id"], content)
                else:
                    self.ai_engine.queue_embedding(entry["id"], content)

            return new_filename, True

        # SAVING A BRAND NEW ENTRY
        entry_date_str = described_date if described_date else datetime.now().strftime("%Y-%m-%d")

        meta = {
            "title": title,
            "created": now_str,  # True wall-clock creation timestamp
            "edits": [],
            "tags": final_tags
        }

        new_filename = storage.get_unique_filename(date_str=entry_date_str, title=title)
        full_content = storage.inject_frontmatter(content, meta)

        storage.write_markdown_atomic(target_filename=new_filename, content=full_content)
        new_entry_id = db.save_metadata(title, entry_date_str, new_filename, final_tags)

        # Embed clean body content; only queue single-entry divination if enabled
        if config.is_insight_enabled("entry"):
            self.ai_engine.queue_embedding_and_insight(new_entry_id, content)
        else:
            self.ai_engine.queue_embedding(new_entry_id, content)

        return new_filename, False

    def delete_entry(self, filename: str):
        """Deletes an entry from disk and the database, and invalidates cached insights."""
        storage.delete_markdown(filename)
        db.delete_entry(filename)
        self.invalidate_insights()

    def rebuild_vault(self) -> int:
        """Wipes the database, re-scans disk, and queues files for AI embedding."""
        db.init_db()
        db.clear_all_entries()

        md_files = storage.list_markdown_files()
        for filename in md_files:
            meta, content = storage.read_markdown_with_metadata(filename)
            content = content or ""
            date_str, parsed_title, _, _ = storage.parse_filename(filename)

            if not date_str:
                date_str = "Unknown Date"

            title = meta.get("title") if "title" in meta else parsed_title
            tags = meta.get("tags") or "#journal"

            entry_id = db.save_metadata(title, date_str, filename, tags)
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
                f"\n--- Date: {entry['date_created']} | Title: {title_display} ---\n{content}\n"
            )
        return "".join(compiled)

    def clean_ai_text(self, raw_text: str) -> str:
        """Delegates AI output sanitization to the prompts module."""
        return clean_ai_text(raw_text)