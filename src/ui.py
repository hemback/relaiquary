# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
import db
import icons
import theme
from controller import AppController
from engine import AIEngine, MapEngine
from settings import SettingsPage
from views import ArchivePage, InsightsPage, WritePage


class RelaiquaryApp(QMainWindow):
    """
    Main application window that coordinates navigation, background threads,
    and communication between decoupled UI views and the AppController.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Relaiquary — Memory Sanctum")
        self.resize(1220, 840)

        # 1. Verify Vault is unlocked/mounted and load <VAULT_DIR>/config.json
        self._ensure_vault_ready_or_prompt()
        config.reload_from_vault()
        db.init_db()

        # Application State
        self.current_file_path = None
        self.chat_history_md = ""
        self.current_insights = {
            "entry": "",
            "weekly": "",
            "monthly": "",
        }
        self.map_needs_update = True

        # --- Initialize Map Engine ---
        self.map_thread = MapEngine()
        self.map_thread.umap_ready.connect(self.handle_umap_ready)
        self.map_thread.error_signal.connect(self.handle_ai_error)

        # --- Build Main Layout first so live startup status signals update the sidebar ---
        self.ai_thread = None
        self.controller = AppController(None)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Ornate Reliquary Sidebar Navigation
        self.sidebar = self._build_sidebar()

        # 2. Stacked Views
        self.stack = QStackedWidget()
        self.page_write = WritePage()
        self.page_insights = InsightsPage()
        self.page_archive = ArchivePage()
        self.page_settings = SettingsPage()

        self.stack.addWidget(self.page_write)
        self.stack.addWidget(self.page_insights)
        self.stack.addWidget(self.page_archive)
        self.stack.addWidget(self.page_settings)

        # 3. Wire View Signals
        self.page_write.save_requested.connect(self.save_entry)
        self.page_write.cancel_edit_requested.connect(self.cancel_edit)
        self.page_insights.chat_submitted.connect(self.send_chat_message)
        self.page_insights.regenerate_requested.connect(self.regenerate_insight)
        self.page_archive.sync_requested.connect(self.rebuild_database)
        self.page_archive.entry_selected.connect(self.preview_entry)
        self.page_archive.edit_requested.connect(self.edit_entry)
        self.page_archive.delete_requested.connect(self.delete_entry)
        self.page_settings.settings_saved.connect(self.apply_saved_settings)

        # 4. Wire Sidebar Navigation
        self.nav_write.clicked.connect(lambda: self.switch_page(0))
        self.nav_insights.clicked.connect(lambda: self.switch_page(1))
        self.nav_archive.clicked.connect(lambda: self.switch_page(2))
        self.nav_settings.clicked.connect(lambda: self.switch_page(3))

        main_layout.addWidget(self.sidebar)
        main_layout.addWidget(self.stack, stretch=1)

        # Start AI Engine after UI widgets exist so startup status renders live
        self._start_new_ai_engine()

        # Initial Boot Sequence: Load cached insights or generate missing ones
        self.refresh_archive()
        self.switch_page(0)
        self.load_or_generate_insights()

    def _build_sidebar(self) -> QFrame:
        """Constructs the left Reliquary navigation pillar with branding and status."""
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(235)

        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(14, 18, 14, 18)
        sidebar_layout.setSpacing(10)

        # --- Brand Emblem Card ---
        header_card = QFrame()
        header_card.setObjectName("SidebarHeader")
        header_layout = QHBoxLayout(header_card)
        header_layout.setContentsMargins(12, 12, 12, 12)
        header_layout.setSpacing(10)

        logo_label = QLabel()
        if os.path.exists(config.LOGO_PATH):
            logo_label.setPixmap(icons.render_svg_file_pixmap(config.LOGO_PATH, 38))

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        app_title = QLabel("RELAIQUARY")
        app_title.setObjectName("AppTitle")
        app_sub = QLabel("MEMORY SANCTUM")
        app_sub.setObjectName("AppSubtitle")
        title_col.addWidget(app_title)
        title_col.addWidget(app_sub)

        header_layout.addWidget(logo_label)
        header_layout.addLayout(title_col, stretch=1)
        sidebar_layout.addWidget(header_card)

        sidebar_layout.addSpacing(8)

        nav_section_lbl = QLabel("CHAMBERS")
        nav_section_lbl.setObjectName("FieldLabel")
        nav_section_lbl.setContentsMargins(6, 0, 0, 2)
        sidebar_layout.addWidget(nav_section_lbl)

        # --- Navigation Buttons ---
        self.nav_write = QPushButton("  Inscribe")
        self.nav_insights = QPushButton("  Divinations")
        self.nav_archive = QPushButton("  The Vault")
        self.nav_settings = QPushButton("  Sanctum Forge")

        self.nav_specs = [
            (self.nav_write, "quill"),
            (self.nav_insights, "sparkles"),
            (self.nav_archive, "vault"),
            (self.nav_settings, "settings"),
        ]

        for btn, icon_name in self.nav_specs:
            btn.setObjectName("NavButton")
            btn.setIcon(icons.get_icon(icon_name, theme.SILVER_MUTED, 16))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sidebar_layout.addWidget(btn)

        sidebar_layout.addStretch()

        # --- Bottom Sanctum Status Box ---
        status_box = QFrame()
        status_box.setObjectName("StatusBox")
        status_layout = QVBoxLayout(status_box)
        status_layout.setContentsMargins(12, 10, 12, 10)
        status_layout.setSpacing(5)

        status_header = QLabel("ACTIVE RELIQUARY")
        status_header.setObjectName("StatusTitle")

        vault_row = QHBoxLayout()
        vault_row.setContentsMargins(0, 0, 0, 0)
        vault_row.setSpacing(6)
        vault_icon = QLabel()
        vault_icon.setPixmap(icons.get_pixmap("folder", theme.SILVER_PEWTER, 13))
        vault_icon.setFixedSize(13, 13)
        self.vault_status_label = QLabel()
        self.vault_status_label.setObjectName("StatusValue")
        self.vault_status_label.setWordWrap(True)
        vault_row.addWidget(vault_icon, alignment=Qt.AlignmentFlag.AlignTop)
        vault_row.addWidget(self.vault_status_label, stretch=1)

        engine_row = QHBoxLayout()
        engine_row.setContentsMargins(0, 0, 0, 0)
        engine_row.setSpacing(6)
        self.engine_status_icon = QLabel()
        self.engine_status_icon.setPixmap(icons.get_pixmap("spark", theme.GOLD_PRIMARY, 12))
        self.engine_status_icon.setFixedSize(12, 12)
        self.engine_status_label = QLabel("Awakening Sanctum...")
        self.engine_status_label.setObjectName("PageSubtitle")
        self.engine_status_label.setWordWrap(True)
        engine_row.addWidget(self.engine_status_icon, alignment=Qt.AlignmentFlag.AlignTop)
        engine_row.addWidget(self.engine_status_label, stretch=1)

        status_layout.addWidget(status_header)
        status_layout.addLayout(vault_row)
        status_layout.addLayout(engine_row)

        sidebar_layout.addWidget(status_box)
        self._update_sidebar_vault_status()

        return sidebar

    def _update_sidebar_vault_status(self):
        """Updates the sidebar footer with the current Vault directory name and entry count."""
        vault_path = config.get_vault_dir()
        vault_name = os.path.basename(vault_path.rstrip("/\\")) or vault_path
        try:
            count = len(self.controller.get_all_entries())
            self.vault_status_label.setText(f"{vault_name} ({count} relics)")
        except Exception:
            self.vault_status_label.setText(vault_name)
        self.vault_status_label.setToolTip(vault_path)

    def _set_engine_status(self, text: str, is_alert: bool = False):
        if hasattr(self, "engine_status_label"):
            self.engine_status_label.setText(text)
            color = theme.CRIMSON_TEXT if is_alert else theme.GOLD_PRIMARY
            self.engine_status_icon.setPixmap(icons.get_pixmap("spark", color, 12))

    def _ensure_vault_ready_or_prompt(self):
        """
        Ensures the configured Vault is unlocked/mounted before touching disk.
        Protects users with encrypted vaults from accidental unencrypted writes
        if they launch the app before unlocking their vault, and lets first-time users
        choose a custom folder before anything is created in ~/Documents/relaiquary.
        """
        while not config.is_vault_ready():
            msg = QMessageBox(self)
            msg.setWindowTitle("Reliquary Vault Not Found or Sealed")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setText(
                f"<b>No active Relaiquary Vault was found at:</b><br>"
                f"<code>{config.get_vault_dir()}</code><br><br>"
                "• If your Vault is inside a <b>locked encrypted container</b>, unlock/mount it first and click <b>Retry</b>.<br>"
                "• To point Relaiquary to an existing or custom Vault folder, click <b>Choose Vault Folder...</b><br>"
                "• If this is a brand new setup, click <b>Initialize New Vault Here</b>."
            )

            retry_btn = msg.addButton("Retry", QMessageBox.ButtonRole.AcceptRole)
            retry_btn.setIcon(icons.get_icon("refresh", theme.BRONZE_BRIGHT, 14))
            choose_btn = msg.addButton("Choose Vault Folder...", QMessageBox.ButtonRole.ActionRole)
            choose_btn.setIcon(icons.get_icon("folder", theme.BRONZE_BRIGHT, 14))
            init_btn = msg.addButton("Initialize New Vault Here", QMessageBox.ButtonRole.YesRole)
            init_btn.setIcon(icons.get_icon("seal", theme.GOLD_PRIMARY, 14))
            quit_btn = msg.addButton("Quit", QMessageBox.ButtonRole.RejectRole)
            quit_btn.setIcon(icons.get_icon("close", theme.CRIMSON_TEXT, 14))

            msg.exec()
            clicked = msg.clickedButton()

            if clicked == retry_btn:
                continue
            elif clicked == choose_btn:
                chosen = QFileDialog.getExistingDirectory(
                    self, "Select Vault Location", config.get_vault_dir()
                )
                if chosen:
                    config.set_vault_dir(chosen)
                    if config.is_vault_ready():
                        break
            elif clicked == init_btn:
                config.initialize_vault_directories()
                config.save_config(config.settings)
                break
            elif clicked == quit_btn:
                sys.exit(0)

    # ==========================================
    # NAVIGATION & VIEW COORDINATION
    # ==========================================
    def switch_page(self, index: int):
        self.stack.setCurrentIndex(index)

        # Highlight active navigation button and tint its vector icon
        for idx, (btn, icon_name) in enumerate(self.nav_specs):
            is_active = (idx == index)
            btn.setProperty("active", "true" if is_active else "false")
            icon_color = theme.GOLD_BRIGHT if is_active else theme.SILVER_MUTED
            btn.setIcon(icons.get_icon(icon_name, icon_color, 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if index == 0 and not self.current_file_path:
            self.page_write.prep_new_entry()
        elif index == 2:
            # Only recalculate the 2D UMAP projection if the vault has changed
            if self.map_needs_update:
                self.page_archive.start_map_loading()
                if not self.map_thread.isRunning():
                    self.map_thread.start()
            else:
                self.page_archive.show_cached_map()
        elif index == 3:
            self.page_settings.sync_ui_from_config()

    def refresh_archive(self):
        entries = self.controller.get_all_entries()
        self.page_archive.populate_entries(entries)
        self._update_sidebar_vault_status()

    def preview_entry(self, entry_data: dict):
        content = self.controller.read_entry(entry_data["filename"])
        self.page_archive.set_preview_content(content)

    def edit_entry(self, entry_data: dict):
        filename = entry_data["filename"]
        content = self.controller.read_entry(filename)

        if content is None:
            QMessageBox.warning(self, "Missing File", "Could not find the markdown file.")
            return

        self.current_file_path = filename
        self.page_write.load_entry_for_edit(
            filename=filename,
            title=entry_data["title"],
            tags=entry_data["tags"],
            content=content,
        )
        self.switch_page(0)

    def cancel_edit(self):
        """Exits edit mode and resets the Write page for a brand new entry."""
        self.current_file_path = None
        self.page_write.prep_new_entry()

    def delete_entry(self, filename: str):
        reply = QMessageBox.question(
            self,
            "Delete Relic",
            "Are you sure you want to permanently delete this relic from the Vault?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.ai_thread.interrupt(wipe=True)
                self.controller.delete_entry(filename)

                if self.current_file_path == filename:
                    self.current_file_path = None
                    self.page_write.prep_new_entry()

                self.map_needs_update = True
                self.refresh_archive()

                # Clear UI insight displays and regenerate all insights for the remaining vault
                for scope in ["entry", "weekly", "monthly"]:
                    self.current_insights[scope] = ""
                    self.page_insights.set_insight_plain_text(scope, "")
                self._queue_latest_entry_analysis()
                self.trigger_periodic_analyses()
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to delete: {e}")

    def save_entry(self, raw_title: str, tags: str, content: str, described_date: str):
        # 1. Kill current background generations and wipe pending queue
        self.ai_thread.interrupt(wipe=True)

        # 2. Clear insight boxes for fresh generation
        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            if scope == "entry":
                self.page_insights.set_insight_plain_text(
                    scope,
                    "Forging vector embeddings and distilling entry divination...",
                )
            else:
                self.page_insights.set_insight_plain_text(scope, "")

        # 3. Persist to disk, invalidate DB insight cache, and queue entry insight
        filename, is_update = self.controller.save_entry(
            current_filename=self.current_file_path,
            raw_title=raw_title,
            tags=tags,
            content=content,
            described_date=described_date,
        )

        self.current_file_path = None
        self.map_needs_update = True
        self.refresh_archive()
        self.page_write.prep_new_entry()

        if is_update:
            self.switch_page(2)
            self.page_archive.select_entry_by_filename(filename)
        else:
            self.switch_page(1)

        # 4. Re-queue weekly and monthly syntheses with the updated vault
        self.trigger_periodic_analyses()

    def rebuild_database(self):
        print("Initiating full vault rebuild...")
        self._set_engine_status("Rebuilding Vault Index...")
        self.ai_thread.interrupt(wipe=True)

        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            self.page_insights.set_insight_plain_text(scope, "")

        queued_count = self.controller.rebuild_vault()
        print(f"Rebuild complete. Queued {queued_count} files for AI processing.")
        self.refresh_archive()

        self.map_needs_update = True
        self.page_archive.start_map_loading()
        if not self.map_thread.isRunning():
            self.map_thread.start()

        self._queue_latest_entry_analysis()
        self.trigger_periodic_analyses()

    # ==========================================
    # INSIGHT CACHING & GENERATION
    # ==========================================
    def load_or_generate_insights(self):
        """
        Loads persisted insights from SQLite on startup or vault switch.
        Only queues background AI generation for scopes not found in the cache.
        """
        cached = self.controller.get_cached_insights()

        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            self.page_insights.set_insight_plain_text(scope, "")

        # 1. Latest Entry Insight
        if cached.get("entry"):
            self.current_insights["entry"] = cached["entry"]
            self.page_insights.update_insight_markdown(
                "entry", cached["entry"], preserve_scroll=False
            )
        else:
            self._queue_latest_entry_analysis()

        # 2. Weekly Insight
        if cached.get("weekly"):
            self.current_insights["weekly"] = cached["weekly"]
            self.page_insights.update_insight_markdown(
                "weekly", cached["weekly"], preserve_scroll=False
            )
        else:
            self._queue_window_analysis("weekly", 7)

        # 3. Monthly Insight
        if cached.get("monthly"):
            self.current_insights["monthly"] = cached["monthly"]
            self.page_insights.update_insight_markdown(
                "monthly", cached["monthly"], preserve_scroll=False
            )
        else:
            self._queue_window_analysis("monthly", 30)

    def regenerate_insight(self, scope: str):
        """
        Manually invalidates and regenerates a single insight scope ('entry', 'weekly', or 'monthly')
        without interrupting the other scopes.
        """
        # 1. Cancel this specific scope if it is currently streaming or queued
        self.ai_thread.interrupt_scope(scope)

        # 2. Remove the cached insight for this scope from SQLite and clear the UI box
        self.controller.invalidate_insights([scope])
        self.current_insights[scope] = ""
        self.page_insights.set_insight_plain_text(
            scope, f"Distilling {scope} divination..."
        )
        self._set_engine_status(f"Distilling {scope.capitalize()}...")

        # 3. Re-queue the requested scope
        if scope == "entry":
            self._queue_latest_entry_analysis()
        elif scope == "weekly":
            self._queue_window_analysis("weekly", 7)
        elif scope == "monthly":
            self._queue_window_analysis("monthly", 30)

    def trigger_periodic_analyses(self):
        """Forces fresh generation of both weekly (7-day) and monthly (30-day) syntheses."""
        self._queue_window_analysis("weekly", 7)
        self._queue_window_analysis("monthly", 30)

    def _queue_latest_entry_analysis(self):
        """Fetches the newest entry's text from disk and queues an 'entry' insight."""
        latest_text = self.controller.get_latest_entry_text()
        if latest_text:
            self.current_insights["entry"] = ""
            self.ai_thread.queue_periodic_insight("entry", latest_text)
        else:
            self.page_insights.update_insight_markdown(
                "entry",
                "*No entries recorded in the vault yet to analyze.*",
                preserve_scroll=False,
            )

    def _queue_window_analysis(self, scope: str, days: int):
        """Helper to compile entries for a given day window and queue the AI task."""
        compiled_text = self.controller.compile_periodic_context(days)
        if compiled_text:
            self.current_insights[scope] = ""
            self.ai_thread.queue_periodic_insight(scope, compiled_text)
        else:
            self.page_insights.update_insight_markdown(
                scope,
                f"*No entries recorded in the last {days} days to analyze.*",
                preserve_scroll=False,
            )

    # ==========================================
    # CHAT & AI SIGNAL HANDLERS
    # ==========================================
    def send_chat_message(self, user_text: str):
        if not self.ai_thread or not self.ai_thread.isRunning():
            QMessageBox.warning(
                self,
                "AI Engine Offline",
                "The AI Engine is not running. Please verify your models or server in Settings.",
            )
            self.page_insights.set_chat_input_enabled(True)
            return

        # 1. Pause any running background insights without wiping them
        self.ai_thread.interrupt(wipe=False)
        self._set_engine_status("Consulting the Relics...")

        # 2. Append user query to markdown history and scroll to bottom
        self.chat_history_md += f"**You:** {user_text}\n\n**Map:** "
        self.page_insights.update_chat_markdown(
            self.chat_history_md, force_scroll_bottom=True
        )

        # 3. Queue high-priority chat task
        self.ai_thread.queue_chat(user_text)

    def handle_engine_status(self, status_text: str):
        is_alert = status_text.lower() in {"engine offline", "engine alert"}
        self._set_engine_status(status_text, is_alert=is_alert)

    def handle_vector_ready(self, _msg: str):
        # Mark map as needing an update whenever new vectors finish saving
        self.map_needs_update = True
        self._set_engine_status("Relic Indexed")

    def handle_insight_chunk(self, scope: str, chunk: str, gen_id: int):
        if not self.ai_thread or gen_id != self.ai_thread.get_scope_generation(scope):
            return
        if scope in self.current_insights:
            self.current_insights[scope] += chunk
            clean = self.controller.clean_ai_text(self.current_insights[scope])
            self.page_insights.schedule_insight_markdown(scope, clean)

    def handle_ai_insight(self, scope: str, gen_id: int):
        """Fires when an insight finishes streaming; sanitizes and persists it to SQLite."""
        if not self.ai_thread or gen_id != self.ai_thread.get_scope_generation(scope):
            return
        if scope in self.current_insights:
            clean = self.controller.save_insight(scope, self.current_insights[scope])
            self.current_insights[scope] = clean
            self.page_insights.finish_insight_markdown(scope, clean)

    def handle_chat_chunk(self, chunk: str):
        self.chat_history_md += chunk
        clean = self.controller.clean_ai_text(self.chat_history_md)
        self.page_insights.schedule_chat_markdown(clean)

    def handle_chat_response(self, _):
        self.chat_history_md = (
            self.controller.clean_ai_text(self.chat_history_md) + "\n\n---\n\n"
        )
        self.page_insights.finish_chat_markdown(self.chat_history_md)
        self.page_insights.set_chat_input_enabled(True)

    def handle_umap_ready(self, map_data: list[dict]):
        self.page_archive.render_map(map_data)
        self.map_needs_update = False

    def handle_ai_error(self, error_msg: str):
        self._set_engine_status("Engine Alert", is_alert=True)
        QMessageBox.warning(self, "AI Engine Error", error_msg)
        self.page_insights.set_chat_input_enabled(True)

    # ==========================================
    # THREAD LIFECYCLE MANAGEMENT
    # ==========================================
    def _start_new_ai_engine(self):
        """Creates, wires, and starts a fresh AIEngine worker thread."""
        self.ai_thread = AIEngine()
        self.ai_thread.status_changed.connect(self.handle_engine_status)
        self.ai_thread.vector_ready.connect(self.handle_vector_ready)
        self.ai_thread.insight_chunk_ready.connect(self.handle_insight_chunk)
        self.ai_thread.insight_ready.connect(self.handle_ai_insight)
        self.ai_thread.chat_chunk_ready.connect(self.handle_chat_chunk)
        self.ai_thread.chat_response.connect(self.handle_chat_response)
        self.ai_thread.error_signal.connect(self.handle_ai_error)
        self.ai_thread.start()
        self.controller.ai_engine = self.ai_thread

    def apply_saved_settings(self, chosen_vault: str, new_config: dict):
        """
        Safely stops the running AI Engine BEFORE switching the active Vault or saving config,
        preventing background tasks from writing to the wrong database.
        """
        self._set_engine_status("Applying configuration...")
        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.stop()
        if self.map_thread and self.map_thread.isRunning():
            self.map_thread.wait()

        print("UI: Applying settings, reloading Vault, and spinning up a new AI Engine...")
        config.set_vault_dir(chosen_vault)
        config.save_config(new_config)
        config.initialize_vault_directories()

        self.current_file_path = None
        self.page_write.prep_new_entry()
        self.page_insights.set_chat_input_enabled(True)

        db.init_db()
        self.map_needs_update = True
        self.refresh_archive()
        self._start_new_ai_engine()
        self.load_or_generate_insights()

    def closeEvent(self, event):
        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.stop()
        if self.map_thread and self.map_thread.isRunning():
            self.map_thread.wait()
        super().closeEvent(event)