# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import sys

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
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
import notices
import prompts
import theme
from console import ConsolePage
from controller import AppController
from engine import AIEngine, MapEngine
from settings import SettingsPage
from views import ArchivePage, InsightsPage, WritePage


class RelaiquaryApp(QMainWindow):
    """
    Main application window that coordinates navigation, background threads,
    layout persistence, draft preservation, and communication between decoupled
    UI views and the AppController.
    """

    PAGE_WRITE = 0
    PAGE_INSIGHTS = 1
    PAGE_ARCHIVE = 2
    PAGE_CONSOLE = 3
    PAGE_SETTINGS = 4

    def __init__(self, console_manager=None):
        self._layout_loaded = False
        super().__init__()
        self.setWindowTitle("Relaiquary")
        self.console_manager = console_manager

        # Layout persistence state
        self._saved_window_size = list(config.DEFAULT_UI_LAYOUT["window_size"])
        self._saved_window_maximized = bool(config.DEFAULT_UI_LAYOUT["window_maximized"])
        self._layout_save_timer = QTimer(self)
        self._layout_save_timer.setSingleShot(True)
        self._layout_save_timer.setInterval(500)
        self._layout_save_timer.timeout.connect(self._persist_ui_layout)

        # 1. Verify Vault is unlocked/mounted, load <VAULT_DIR>/config.json, and seed presets
        self._ensure_vault_ready_or_prompt()
        config.reload_from_vault()
        db.init_db()
        prompts.ensure_default_presets(only_if_empty=True)

        # Application State
        self.current_file_path = None
        self._stashed_new_draft = None
        self.chat_history_md = ""
        self.current_insights = {
            "entry": "",
            "weekly": "",
            "monthly": "",
        }
        self.map_needs_update = True
        self._map_rerun_requested = False
        self._startup_notices_pending = True
        self._deferred_ai_errors: list[str] = []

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
        self.page_console = ConsolePage(console_manager=self.console_manager)
        self.page_settings = SettingsPage()

        self.stack.addWidget(self.page_write)
        self.stack.addWidget(self.page_insights)
        self.stack.addWidget(self.page_archive)
        self.stack.addWidget(self.page_console)
        self.stack.addWidget(self.page_settings)

        # 3. Wire View Signals
        self.page_write.save_requested.connect(self.save_entry)
        self.page_write.cancel_edit_requested.connect(self.cancel_edit)
        self.page_insights.chat_submitted.connect(self.send_chat_message)
        self.page_insights.regenerate_requested.connect(self.regenerate_insight)
        self.page_insights.layout_changed.connect(self._schedule_layout_save)
        self.page_archive.sync_requested.connect(self.rebuild_database)
        self.page_archive.entry_selected.connect(self.preview_entry)
        self.page_archive.edit_requested.connect(self.edit_entry)
        self.page_archive.delete_requested.connect(self.delete_entry)
        self.page_archive.layout_changed.connect(self._schedule_layout_save)
        self.page_settings.settings_saved.connect(self.apply_saved_settings)

        # 4. Wire Sidebar Navigation
        self.nav_write.clicked.connect(lambda: self.switch_page(self.PAGE_WRITE))
        self.nav_insights.clicked.connect(lambda: self.switch_page(self.PAGE_INSIGHTS))
        self.nav_archive.clicked.connect(lambda: self.switch_page(self.PAGE_ARCHIVE))
        self.nav_console.clicked.connect(lambda: self.switch_page(self.PAGE_CONSOLE))
        self.nav_settings.clicked.connect(lambda: self.switch_page(self.PAGE_SETTINGS))

        main_layout.addWidget(self.sidebar)
        main_layout.addWidget(self.stack, stretch=1)

        # Restore saved window geometry, splitter proportions, and enabled horizons before showing
        self._apply_ui_layout_from_config(apply_window_geometry=True)
        self._sync_enabled_horizons_ui()
        self._layout_loaded = True

        # Start AI Engine after UI widgets exist so startup status renders live
        self._start_new_ai_engine()

        # Initial Boot Sequence: Load cached insights or generate missing ones
        self.refresh_archive()
        self.switch_page(self.PAGE_WRITE)
        self.load_or_generate_insights()

        # Check for first-run welcome or post-update notices once the window is shown
        QTimer.singleShot(0, self._run_startup_notices)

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
        app_title = QLabel("Relaiquary")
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
        self.nav_insights = QPushButton("  Divination")
        self.nav_archive = QPushButton("  Sanctum")
        self.nav_console = QPushButton("  Console")
        self.nav_settings = QPushButton("  Settings")

        self.nav_specs = [
            (self.nav_write, "quill"),
            (self.nav_insights, "sparkles"),
            (self.nav_archive, "vault"),
            (self.nav_console, "terminal"),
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

    def _sync_enabled_horizons_ui(self):
        """Updates the Divination view to display only the enabled horizons."""
        self.page_insights.set_enabled_horizons(config.get_enabled_insight_scopes())

    def _is_ai_online(self) -> bool:
        return bool(self.ai_thread and self.ai_thread.isRunning())

    def _trigger_map_refresh(self):
        """Starts the background UMAP projection, queuing a rerun if one is already active."""
        self.page_archive.start_map_loading()
        if self.map_thread.isRunning():
            self._map_rerun_requested = True
        else:
            self._map_rerun_requested = False
            self.map_thread.start()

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
            init_btn.setIcon(icons.get_icon("check", theme.GOLD_PRIMARY, 14))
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
                prompts.ensure_default_presets(only_if_empty=True)
                break
            elif clicked == quit_btn:
                sys.exit(0)

    # ==========================================
    # WINDOW & SPLITTER LAYOUT PERSISTENCE
    # ==========================================
    def _apply_ui_layout_from_config(self, apply_window_geometry: bool = True):
        """Applies saved window dimensions and splitter proportions from config.settings."""
        layout = config.settings.get("UI_LAYOUT", config.DEFAULT_UI_LAYOUT)
        if not isinstance(layout, dict):
            layout = config.DEFAULT_UI_LAYOUT

        prev_loaded = self._layout_loaded
        self._layout_loaded = False
        try:
            if apply_window_geometry:
                raw_size = layout.get("window_size", config.DEFAULT_UI_LAYOUT["window_size"])
                w, h = 1220, 840
                if isinstance(raw_size, (list, tuple)) and len(raw_size) == 2:
                    try:
                        w, h = int(raw_size[0]), int(raw_size[1])
                    except (TypeError, ValueError):
                        w, h = 1220, 840

                screen = self.screen() or QApplication.primaryScreen()
                if screen is not None:
                    avail = screen.availableGeometry()
                    w = max(860, min(w, avail.width()))
                    h = max(600, min(h, avail.height()))
                else:
                    w = max(860, w)
                    h = max(600, h)

                self._saved_window_size = [w, h]
                self._saved_window_maximized = bool(layout.get("window_maximized", False))

                self.resize(w, h)
                if self._saved_window_maximized:
                    self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
                else:
                    self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMaximized)

            self.page_insights.apply_layout_state(layout)
            self.page_archive.apply_layout_state(layout)
        finally:
            self._layout_loaded = prev_loaded

    def _collect_ui_layout(self) -> dict:
        """Gathers the latest valid window geometry and page splitter layouts."""
        layout = {
            "window_size": list(self._saved_window_size),
            "window_maximized": bool(self._saved_window_maximized),
        }
        layout.update(self.page_insights.get_layout_state())
        layout.update(self.page_archive.get_layout_state())
        return layout

    def _schedule_layout_save(self):
        if self._layout_loaded:
            self._layout_save_timer.start()

    def _persist_ui_layout(self):
        config.save_ui_layout(self._collect_ui_layout())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_layout_loaded", False) and not self.isMaximized() and not self.isMinimized():
            self._saved_window_size = [self.width(), self.height()]
            self._schedule_layout_save()

    def changeEvent(self, event):
        super().changeEvent(event)
        if getattr(self, "_layout_loaded", False) and event.type() == QEvent.Type.WindowStateChange:
            if not self.isMinimized():
                self._saved_window_maximized = self.isMaximized()
                self._schedule_layout_save()

    # ==========================================
    # DRAFT & EDIT STATE HELPERS
    # ==========================================
    def _has_any_unsaved_work(self) -> bool:
        """Returns True if there is an unsaved new draft, dirty edit, or stashed new draft."""
        return (
            self.page_write.has_unsaved_new_draft()
            or self.page_write.has_unsaved_edit_changes()
            or (self._stashed_new_draft is not None)
        )

    def _restore_draft_or_prep_new(self):
        """Restores a stashed new-entry draft if one exists; otherwise prepares a clean form."""
        if self._stashed_new_draft is not None:
            draft = self._stashed_new_draft
            self._stashed_new_draft = None
            self.page_write.restore_draft_state(draft)
        else:
            self.page_write.prep_new_entry()

    # ==========================================
    # NAVIGATION & VIEW COORDINATION
    # ==========================================
    def _confirm_leave_settings(self) -> bool:
        """
        Prompts the user if they attempt to leave Settings with unsaved changes.
        Returns True if navigation may proceed, or False to remain on Settings.
        """
        if not self.page_settings.has_unsaved_changes():
            return True

        msg = QMessageBox(self)
        msg.setWindowTitle("Unsaved Settings")
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setText(
            "<b>Settings have been changed but not saved.</b><br><br>"
            "Would you like to save and apply your changes before continuing?"
        )

        save_btn = msg.addButton("Save and Continue", QMessageBox.ButtonRole.AcceptRole)
        save_btn.setObjectName("GoldButton")
        save_btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
        discard_btn = msg.addButton(
            "Continue without Saving", QMessageBox.ButtonRole.DestructiveRole
        )
        discard_btn.setIcon(icons.get_icon("close", theme.BRONZE_BRIGHT, 14))
        cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)

        msg.setDefaultButton(save_btn)
        msg.setEscapeButton(cancel_btn)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == save_btn:
            chosen_vault, new_config = self.page_settings.collect_settings()
            return self.apply_saved_settings(
                chosen_vault, new_config, show_confirmation=False
            )
        if clicked == discard_btn:
            self.page_settings.sync_ui_from_config()
            return True
        return False

    def switch_page(self, index: int):
        if self.stack.currentIndex() == self.PAGE_SETTINGS:
            if index == self.PAGE_SETTINGS:
                return
            if not self._confirm_leave_settings():
                return

        self.stack.setCurrentIndex(index)

        # Highlight active navigation button and tint its vector icon
        for idx, (btn, icon_name) in enumerate(self.nav_specs):
            is_active = (idx == index)
            btn.setProperty("active", "true" if is_active else "false")
            icon_color = theme.GOLD_BRIGHT if is_active else theme.SILVER_MUTED
            btn.setIcon(icons.get_icon(icon_name, icon_color, 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if index == self.PAGE_WRITE:
            # Preserve any in-progress draft or relic edit; only refresh date if untouched
            self.page_write.refresh_date_if_pristine()
            self.page_write.editor.setFocus()
        elif index == self.PAGE_ARCHIVE:
            if self._is_ai_online() and self.ai_thread.has_pending_embeddings():
                # Wait for in-flight embeddings to finish so UMAP maps up-to-date vectors
                self.map_needs_update = True
                self.page_archive.start_map_loading()
            elif self.map_needs_update:
                self._trigger_map_refresh()
            else:
                self.page_archive.show_cached_map()
        elif index == self.PAGE_SETTINGS:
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

        # If this exact relic is already open for editing, return to it without wiping changes
        if self.current_file_path == filename:
            self.switch_page(self.PAGE_WRITE)
            return

        content = self.controller.read_entry(filename)
        if content is None:
            QMessageBox.warning(self, "Missing File", "Could not find the markdown file.")
            return

        if self.current_file_path is not None:
            # Switching from one edited relic to another: guard unsaved modifications
            if self.page_write.has_unsaved_edit_changes():
                reply = QMessageBox.question(
                    self,
                    "Unsaved Relic Edits",
                    f"You have unsaved changes to '{self.current_file_path}'.\n\n"
                    f"Discard those edits and open '{filename}' instead?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
        elif self.page_write.has_unsaved_new_draft():
            # Preserve the user's unsaved new-entry draft while editing an older relic
            self._stashed_new_draft = self.page_write.get_draft_state()

        self.current_file_path = filename
        self.page_write.load_entry_for_edit(
            entry_date=entry_data.get("entry_date", ""),
            title=entry_data["title"],
            tags=entry_data["tags"],
            content=content,
            has_stashed_draft=(self._stashed_new_draft is not None),
        )
        self.switch_page(self.PAGE_WRITE)

    def cancel_edit(self):
        """Exits edit mode and restores any stashed new-entry draft (or prepares a clean form)."""
        if self.page_write.has_unsaved_edit_changes():
            reply = QMessageBox.question(
                self,
                "Discard Relic Edits",
                "Discard your unsaved changes to this relic?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.current_file_path = None
        self._restore_draft_or_prep_new()

    def delete_entry(self, filename: str):
        reply = QMessageBox.question(
            self,
            "Delete Relic",
            "Are you sure you want to permanently delete this relic from the Vault?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.Yes:
            try:
                if self.ai_thread:
                    self.ai_thread.interrupt(wipe=True)
                self.controller.delete_entry(filename)

                if self.current_file_path == filename:
                    self.current_file_path = None
                    self._restore_draft_or_prep_new()

                self.map_needs_update = True
                self.refresh_archive()

                if self.stack.currentIndex() == self.PAGE_ARCHIVE:
                    self._trigger_map_refresh()

                # Clear UI insight displays and regenerate enabled horizons for the remaining vault
                for scope in ["entry", "weekly", "monthly"]:
                    self.current_insights[scope] = ""
                    self.page_insights.set_insight_plain_text(scope, "")
                if self._is_ai_online():
                    self._queue_latest_entry_analysis()
                    self.trigger_periodic_analyses()
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to delete: {e}")

    def save_entry(self, raw_title: str, tags: str, content: str, described_date: str):
        ai_online = self._is_ai_online()

        # 1. Kill current background generations and wipe pending insight queue
        if self.ai_thread:
            self.ai_thread.interrupt(wipe=True)

        # 2. Clear insight boxes for fresh generation
        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            if scope == "entry" and config.is_insight_enabled("entry"):
                status_msg = (
                    "Forging vector embeddings and distilling entry divination..."
                    if ai_online
                    else "Entry saved to Vault. Configure models in Settings to generate insights."
                )
                self.page_insights.set_insight_plain_text(scope, status_msg)
            else:
                self.page_insights.set_insight_plain_text(scope, "")

        # 3. Persist to disk, invalidate DB insight cache, and queue embedding (+ entry insight if enabled)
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

        if is_update:
            self._restore_draft_or_prep_new()
            self.switch_page(self.PAGE_ARCHIVE)
            self.page_archive.select_entry_by_filename(filename)
        else:
            self._stashed_new_draft = None
            self.page_write.prep_new_entry()
            self.switch_page(self.PAGE_INSIGHTS)

        # 4. Re-queue enabled weekly and monthly syntheses with the updated vault
        if ai_online:
            self.trigger_periodic_analyses()

    def rebuild_database(self):
        if not self._is_ai_online():
            QMessageBox.warning(
                self,
                "AI Engine Offline",
                "The AI Engine is not running. Please verify your models or server in Settings before reindexing.",
            )
            return

        print("Initiating full vault rebuild...")
        self._set_engine_status("Rebuilding Vault Index...")
        self.ai_thread.interrupt(wipe=True, wipe_embeds=True)

        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            self.page_insights.set_insight_plain_text(scope, "")

        queued_count = self.controller.rebuild_vault()
        print(f"Rebuild complete. Queued {queued_count} files for AI processing.")
        self.refresh_archive()

        self.map_needs_update = True
        if queued_count > 0:
            # Show loading state now; handle_embeddings_drained() triggers UMAP once indexing completes
            self.page_archive.start_map_loading()
        else:
            self.page_archive.render_map([])
            self.map_needs_update = False

        self._queue_latest_entry_analysis()
        self.trigger_periodic_analyses()

    # ==========================================
    # INSIGHT CACHING & GENERATION
    # ==========================================
    def load_or_generate_insights(self):
        """
        Loads persisted insights from SQLite on startup or vault switch.
        Only loads/queues scopes that are currently enabled in Settings.
        """
        cached = self.controller.get_cached_insights()

        for scope in ["entry", "weekly", "monthly"]:
            self.current_insights[scope] = ""
            self.page_insights.set_insight_plain_text(scope, "")

        # 1. Latest Entry Insight
        if config.is_insight_enabled("entry"):
            if cached.get("entry"):
                self.current_insights["entry"] = cached["entry"]
                self.page_insights.update_insight_markdown(
                    "entry", cached["entry"], preserve_scroll=False
                )
            else:
                self._queue_latest_entry_analysis()

        # 2. Weekly Insight
        if config.is_insight_enabled("weekly"):
            if cached.get("weekly"):
                self.current_insights["weekly"] = cached["weekly"]
                self.page_insights.update_insight_markdown(
                    "weekly", cached["weekly"], preserve_scroll=False
                )
            else:
                self._queue_window_analysis("weekly", 7)

        # 3. Monthly Insight
        if config.is_insight_enabled("monthly"):
            if cached.get("monthly"):
                self.current_insights["monthly"] = cached["monthly"]
                self.page_insights.update_insight_markdown(
                    "monthly", cached["monthly"], preserve_scroll=False
                )
            else:
                self._queue_window_analysis("monthly", 30)

    def regenerate_insight(self, scope: str):
        """
        Manually invalidates and regenerates a single enabled insight scope
        ('entry', 'weekly', or 'monthly') without interrupting the other scopes.
        """
        if not config.is_insight_enabled(scope):
            return

        if not self._is_ai_online():
            QMessageBox.warning(
                self,
                "AI Engine Offline",
                "The AI Engine is not running. Please verify your models or server in Settings.",
            )
            return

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
        """Forces fresh generation of enabled weekly (7-day) and monthly (30-day) syntheses."""
        self._queue_window_analysis("weekly", 7)
        self._queue_window_analysis("monthly", 30)

    def _queue_latest_entry_analysis(self):
        """Fetches the newest entry's text from disk and queues an 'entry' insight if enabled."""
        if not config.is_insight_enabled("entry"):
            return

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
        """Helper to compile entries for a given day window and queue the AI task if enabled."""
        if not config.is_insight_enabled(scope):
            return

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
        if not self._is_ai_online():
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
        self.chat_history_md += f"**You:** {user_text}\n\n**Relaiquary:** "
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

    def handle_embeddings_drained(self):
        """Refreshes the Psychic Map once all queued embeddings finish if Sanctum is active."""
        self.map_needs_update = True
        if self.stack.currentIndex() == self.PAGE_ARCHIVE:
            self._trigger_map_refresh()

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
        if self._map_rerun_requested:
            self._map_rerun_requested = False
            self.map_thread.start()
            return
        self.page_archive.render_map(map_data)
        if not (self._is_ai_online() and self.ai_thread.has_pending_embeddings()):
            self.map_needs_update = False

    def _run_startup_notices(self):
        """Displays any unseen welcome/update notice after startup without stacking AI alerts."""
        try:
            shown = notices.show_startup_notices_if_needed(self)
            if shown and self.stack.currentIndex() == self.PAGE_SETTINGS:
                self.page_settings.sync_ui_from_config()
        finally:
            self._startup_notices_pending = False
            if self._deferred_ai_errors:
                pending_errors = self._deferred_ai_errors[:]
                self._deferred_ai_errors.clear()
                for err in pending_errors:
                    QMessageBox.warning(self, "AI Engine Error", err)

    def handle_ai_error(self, error_msg: str):
        self._set_engine_status("Engine Alert", is_alert=True)
        self.page_insights.set_chat_input_enabled(True)
        if self._startup_notices_pending:
            self._deferred_ai_errors.append(error_msg)
            return
        QMessageBox.warning(self, "AI Engine Error", error_msg)

    # ==========================================
    # THREAD LIFECYCLE MANAGEMENT
    # ==========================================
    def _start_new_ai_engine(self):
        """Creates, wires, and starts a fresh AIEngine worker thread."""
        self.ai_thread = AIEngine()
        self.ai_thread.status_changed.connect(self.handle_engine_status)
        self.ai_thread.vector_ready.connect(self.handle_vector_ready)
        self.ai_thread.embeddings_drained.connect(self.handle_embeddings_drained)
        self.ai_thread.insight_chunk_ready.connect(self.handle_insight_chunk)
        self.ai_thread.insight_ready.connect(self.handle_ai_insight)
        self.ai_thread.chat_chunk_ready.connect(self.handle_chat_chunk)
        self.ai_thread.chat_response.connect(self.handle_chat_response)
        self.ai_thread.error_signal.connect(self.handle_ai_error)
        self.ai_thread.start()
        self.controller.ai_engine = self.ai_thread

    def apply_saved_settings(
        self, chosen_vault: str, new_config: dict, show_confirmation: bool = True
    ) -> bool:
        """
        Safely stops the running AI Engine BEFORE switching the active Vault or saving config,
        preserving saved UI layout state, updating enabled horizons, and refreshing cached
        insights if the active prompt preset changed.
        Returns True if settings were saved and applied, or False if cancelled.
        """
        old_vault = os.path.abspath(config.get_vault_dir())
        target_vault = os.path.abspath(os.path.expanduser(chosen_vault))
        is_vault_switch = (target_vault != old_vault)

        old_preset = config.settings.get("PROMPT_PRESET", prompts.DEFAULT_PRESET_ID)
        new_preset = new_config.get("PROMPT_PRESET", prompts.DEFAULT_PRESET_ID)
        preset_changed = (new_preset != old_preset)

        if is_vault_switch and self._has_any_unsaved_work():
            reply = QMessageBox.question(
                self,
                "Unsaved Inscription",
                "Switching to a different Vault will discard your unsaved inscription.\n\n"
                "Continue switching Vaults?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False

        self._set_engine_status("Applying configuration...")
        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.stop()
        if self.map_thread and self.map_thread.isRunning():
            self._map_rerun_requested = False
            self.map_thread.wait()

        # Preserve UI layout for the active Vault, or load target Vault's saved layout if present
        if is_vault_switch and os.path.isfile(config.get_config_file(target_vault)):
            target_cfg = config.load_config(target_vault)
            merged_layout = target_cfg.get("UI_LAYOUT", self._collect_ui_layout())
        else:
            merged_layout = self._collect_ui_layout()

        final_config = {**new_config, "UI_LAYOUT": merged_layout}

        print("UI: Applying settings, reloading Vault, and spinning up a new AI Engine...")
        config.set_vault_dir(chosen_vault)
        config.save_config(final_config)
        config.initialize_vault_directories()
        prompts.ensure_default_presets(only_if_empty=True)

        if is_vault_switch:
            self.current_file_path = None
            self._stashed_new_draft = None
            self.chat_history_md = ""
            self.page_insights.chat_display.set_plain_status("")
            self.page_archive.clear_map()
            self.page_write.prep_new_entry()
            self._apply_ui_layout_from_config(apply_window_geometry=False)

        self._sync_enabled_horizons_ui()
        self.page_insights.set_chat_input_enabled(True)

        db.init_db()
        if preset_changed and not is_vault_switch:
            # Regenerate enabled horizons using the newly selected prompt preset
            self.controller.invalidate_insights()

        self.map_needs_update = True
        self.refresh_archive()
        self._start_new_ai_engine()
        self.load_or_generate_insights()
        self.page_settings.sync_ui_from_config()

        if show_confirmation:
            QMessageBox.information(
                self,
                "Settings Saved",
                f"Settings saved to:\n{config.get_config_file()}\n\nThe Vault and AI Engine have been updated.",
            )
        return True

    def closeEvent(self, event):
        if (
            self.stack.currentIndex() == self.PAGE_SETTINGS
            and self.page_settings.has_unsaved_changes()
        ):
            reply = QMessageBox.question(
                self,
                "Unsaved Settings",
                "Settings have been changed but not saved.\n\n"
                "Quit Relaiquary without saving?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        if self._has_any_unsaved_work():
            reply = QMessageBox.question(
                self,
                "Unsaved Inscription",
                "You have an unsaved inscription in progress.\n\n"
                "Quit Relaiquary without saving?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        if self._layout_save_timer.isActive():
            self._layout_save_timer.stop()
            self._persist_ui_layout()

        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.stop()
        if self.map_thread and self.map_thread.isRunning():
            self._map_rerun_requested = False
            self.map_thread.wait()

        self.page_console.detach()
        super().closeEvent(event)