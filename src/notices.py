# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import json
import os
import re

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

import config
import icons
import theme

# Matches a standalone notice header line:
#   <!-- notice: id=0.2.0 | title=What's New in v0.2.0 | audience=update -->
_NOTICE_MARKER_RE = re.compile(
    r"^[ \t]*<!--\s*notice\s*:\s*(.*?)\s*-->[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

_VALID_AUDIENCES = {"install", "update", "all"}

_DEFAULT_APP_STATE = {
    "notices_initialized": False,
    "mute_startup_notices": False,
    "seen_notice_ids": [],
}


# ==========================================
# OS-LEVEL APP STATE PERSISTENCE
# ==========================================
def load_app_state() -> dict:
    """Loads machine-local application state from APP_STATE_FILE."""
    state = {
        "notices_initialized": False,
        "mute_startup_notices": False,
        "seen_notice_ids": [],
    }
    if not os.path.isfile(config.APP_STATE_FILE):
        return state

    try:
        with open(config.APP_STATE_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            state["notices_initialized"] = bool(loaded.get("notices_initialized", False))
            state["mute_startup_notices"] = bool(loaded.get("mute_startup_notices", False))
            raw_seen = loaded.get("seen_notice_ids", [])
            if isinstance(raw_seen, list):
                state["seen_notice_ids"] = [str(item) for item in raw_seen if item]
    except Exception as e:
        print(f"⚠️ Warning: Could not read {config.APP_STATE_FILE}: {e}")
    return state


def save_app_state(state: dict):
    """Atomically persists machine-local application state to APP_STATE_FILE."""
    try:
        os.makedirs(os.path.dirname(config.APP_STATE_FILE), exist_ok=True)
        temp_path = config.APP_STATE_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=4)
        os.replace(temp_path, config.APP_STATE_FILE)
    except Exception as e:
        print(f"⚠️ Warning: Could not save {config.APP_STATE_FILE}: {e}")


def is_notices_muted() -> bool:
    """Returns True if startup/update notice popups are permanently muted on this machine."""
    return bool(load_app_state().get("mute_startup_notices", False))


def set_notices_muted(muted: bool):
    """Persists the permanent mute preference for startup/update notice popups."""
    state = load_app_state()
    state["mute_startup_notices"] = bool(muted)
    save_app_state(state)


def mark_notices_seen(notice_ids: list[str], mark_initialized: bool = True):
    """Records the given notice IDs as seen in OS-level app state."""
    state = load_app_state()
    existing = state["seen_notice_ids"]
    seen_set = set(existing)
    for nid in notice_ids:
        if nid and nid not in seen_set:
            existing.append(nid)
            seen_set.add(nid)
    if mark_initialized:
        state["notices_initialized"] = True
    save_app_state(state)


# ==========================================
# NOTICES FILE PARSING & FILTERING
# ==========================================
def _parse_header_fields(header_str: str) -> dict[str, str]:
    """Parses pipe-delimited key=value pairs from a notice marker comment."""
    fields: dict[str, str] = {}
    for part in header_str.split("|"):
        if "=" in part:
            key, val = part.split("=", 1)
            fields[key.strip().lower()] = val.strip()
    return fields


def load_all_notices(notices_path: str = None) -> list[dict]:
    """
    Parses assets/notices.md into an ordered list of notice dictionaries:
      {"id": str, "title": str, "audience": "install"|"update"|"all", "body": str}
    """
    target_path = notices_path or config.NOTICES_PATH
    if not os.path.isfile(target_path):
        return []

    try:
        with open(target_path, "r", encoding="utf-8-sig") as f:
            raw_text = f.read()
    except Exception as e:
        print(f"⚠️ Warning: Could not read startup notices file '{target_path}': {e}")
        return []

    matches = list(_NOTICE_MARKER_RE.finditer(raw_text))
    notices: list[dict] = []
    seen_ids: set[str] = set()

    for idx, match in enumerate(matches):
        fields = _parse_header_fields(match.group(1))
        notice_id = fields.get("id", "").strip()
        if not notice_id or notice_id in seen_ids:
            continue

        start = match.end()
        end = matches[idx + 1].start() if (idx + 1) < len(matches) else len(raw_text)
        body = raw_text[start:end].strip()
        if not body:
            continue

        title = fields.get("title", "").strip() or notice_id
        audience = fields.get("audience", "update").strip().lower()
        if audience not in _VALID_AUDIENCES:
            audience = "update"

        seen_ids.add(notice_id)
        notices.append(
            {
                "id": notice_id,
                "title": title,
                "audience": audience,
                "body": body,
            }
        )

    return notices


def get_pending_startup_notices(notices_path: str = None) -> tuple[list[dict], list[str]]:
    """
    Determines which startup notices should be displayed on this launch.
    Returns (notices_to_show, notice_ids_to_mark_seen).

    - If muted, returns ([], []).
    - On a brand-new installation (notices_initialized == False):
      shows only 'install' / 'all' notices, and marks ALL existing notice IDs as seen
      so fresh installs are never flooded with historical update changelogs.
    - On subsequent launches:
      shows unseen 'update' / 'all' notices (newest first) in a single combined popup.
    """
    state = load_app_state()
    if state["mute_startup_notices"]:
        return [], []

    all_notices = load_all_notices(notices_path=notices_path)
    if not all_notices:
        return [], []

    if not state["notices_initialized"]:
        to_show = [n for n in all_notices if n["audience"] in ("install", "all")]
        ids_to_mark = [n["id"] for n in all_notices]
        return to_show, ids_to_mark

    seen = set(state["seen_notice_ids"])
    unseen_updates = [
        n
        for n in all_notices
        if n["id"] not in seen and n["audience"] in ("update", "all")
    ]
    # Show newest update first if the user skipped multiple versions
    to_show = list(reversed(unseen_updates))
    ids_to_mark = [n["id"] for n in unseen_updates]
    return to_show, ids_to_mark


def get_all_notices_for_viewer(notices_path: str = None) -> list[dict]:
    """Returns all notices newest-first for manual inspection from Settings."""
    return list(reversed(load_all_notices(notices_path=notices_path)))


# ==========================================
# STYLED RELIQUARY NOTICE DIALOG
# ==========================================
class StartupNoticesDialog(QDialog):
    """Modal Markdown dialog displaying first-run welcome or post-update notices."""

    def __init__(
        self,
        notices: list[dict],
        initial_muted: bool = False,
        viewer_mode: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._notices = notices
        self._viewer_mode = viewer_mode

        if viewer_mode:
            banner_title = "Relaiquary Notices & Release Notes"
            banner_sub = "Welcome guide and changelog history bundled with this release."
        elif len(notices) == 1:
            banner_title = notices[0]["title"]
            banner_sub = (
                "First-time setup overview"
                if notices[0]["audience"] == "install"
                else "New update notes for Relaiquary"
            )
        else:
            banner_title = "What's New in Relaiquary"
            banner_sub = f"{len(notices)} new update notices since your last launch."

        self.setWindowTitle(banner_title)
        self.setMinimumSize(560, 400)
        self.resize(640, 470)

        self._build_ui(banner_title, banner_sub, initial_muted)

    def _compose_markdown(self) -> str:
        if not self._notices:
            return "*No startup or update notices are available in this release.*"

        if len(self._notices) == 1 and not self._viewer_mode:
            return self._notices[0]["body"]

        blocks = []
        for notice in self._notices:
            blocks.append(f"## {notice['title']}\n\n{notice['body']}")
        return "\n\n---\n\n".join(blocks)

    def _build_ui(self, banner_title: str, banner_sub: str, initial_muted: bool):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Banner ---
        banner = QFrame()
        banner.setObjectName("PageBanner")
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(20, 14, 20, 14)
        banner_layout.setSpacing(12)

        if os.path.exists(config.LOGO_PATH):
            logo_lbl = QLabel()
            logo_lbl.setPixmap(icons.render_svg_file_pixmap(config.LOGO_PATH, 34))
            logo_lbl.setFixedSize(34, 34)
            banner_layout.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel(banner_title)
        title_lbl.setObjectName("PageTitle")
        sub_lbl = QLabel(banner_sub)
        sub_lbl.setObjectName("PageSubtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)

        banner_layout.addLayout(title_col, stretch=1)
        root_layout.addWidget(banner)

        # --- Markdown Body Card ---
        body_container = QWidget()
        body_layout = QVBoxLayout(body_container)
        body_layout.setContentsMargins(18, 16, 18, 16)

        card = QFrame()
        card.setObjectName("RelicCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 10, 10, 10)

        self.browser = QTextBrowser()
        self.browser.setObjectName("RelicDisplay")
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(True)
        self.browser.setUndoRedoEnabled(False)
        theme.render_markdown(self.browser, self._compose_markdown())

        card_layout.addWidget(self.browser, stretch=1)
        body_layout.addWidget(card, stretch=1)
        root_layout.addWidget(body_container, stretch=1)

        # --- Footer Bar ---
        footer = QFrame()
        footer.setObjectName("PageBanner")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(18, 12, 18, 12)
        footer_layout.setSpacing(12)

        self.mute_btn = QPushButton()
        self.mute_btn.setObjectName("HorizonToggle")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setChecked(initial_muted)
        self.mute_btn.setIconSize(QSize(14, 14))
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute_btn.toggled.connect(self._sync_mute_button)
        self._sync_mute_button()

        self.close_btn = QPushButton("Close" if self._viewer_mode else "Continue")
        self.close_btn.setObjectName("GoldButton")
        self.close_btn.setDefault(True)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.accept)

        footer_layout.addWidget(self.mute_btn)
        footer_layout.addStretch()
        footer_layout.addWidget(self.close_btn)
        root_layout.addWidget(footer)

    def _sync_mute_button(self):
        muted = self.mute_btn.isChecked()
        self.mute_btn.setProperty("active", "true" if muted else "false")
        if muted:
            self.mute_btn.setText("  Startup messages muted")
            self.mute_btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
        else:
            self.mute_btn.setText("  Don't show startup messages again")
            self.mute_btn.setIcon(icons.get_icon("close", theme.SILVER_MUTED, 14))
        self.mute_btn.style().unpolish(self.mute_btn)
        self.mute_btn.style().polish(self.mute_btn)

    def is_muted_selected(self) -> bool:
        return self.mute_btn.isChecked()


def show_startup_notices_if_needed(parent=None) -> bool:
    """
    Checks for unseen startup/update notices and shows the popup if applicable.
    Marks notices as seen on dismissal and persists any mute toggle change.
    Returns True if a dialog was displayed, False otherwise.
    """
    to_show, ids_to_mark = get_pending_startup_notices()
    if not to_show:
        if ids_to_mark:
            mark_notices_seen(ids_to_mark, mark_initialized=True)
        return False

    dialog = StartupNoticesDialog(
        notices=to_show,
        initial_muted=False,
        viewer_mode=False,
        parent=parent,
    )
    dialog.exec()

    mark_notices_seen(ids_to_mark, mark_initialized=True)
    if dialog.is_muted_selected():
        set_notices_muted(True)
    return True


def show_all_notices_dialog(parent=None) -> bool:
    """
    Opens the notices viewer dialog on demand (e.g., from Settings).
    Returns the resulting mute preference after the dialog closes.
    """
    all_notices = get_all_notices_for_viewer()
    initial_muted = is_notices_muted()
    dialog = StartupNoticesDialog(
        notices=all_notices,
        initial_muted=initial_muted,
        viewer_mode=True,
        parent=parent,
    )
    dialog.exec()

    new_muted = dialog.is_muted_selected()
    if new_muted != initial_muted:
        set_notices_muted(new_muted)
    return new_muted