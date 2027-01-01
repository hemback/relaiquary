# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import math
import time
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QDate, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

import icons
import storage
import theme

_SYNTAX_SKIP_CHARS = frozenset("*_`#")
_FALLBACK_RGB = (
    QColor(theme.SILVER_PRIMARY).red(),
    QColor(theme.SILVER_PRIMARY).green(),
    QColor(theme.SILVER_PRIMARY).blue(),
)


def _sanitize_splitter_sizes(raw_sizes, expected_count: int) -> list[int] | None:
    """Validates a persisted list of splitter sizes before applying via setSizes()."""
    if not isinstance(raw_sizes, (list, tuple)) or len(raw_sizes) != expected_count:
        return None
    try:
        sizes = [int(s) for s in raw_sizes]
    except (TypeError, ValueError):
        return None
    if any(s < 0 for s in sizes) or sum(sizes) <= 0:
        return None
    return sizes


class StreamingMarkdownBrowser(QTextBrowser):
    """
    High-FPS read-only Markdown browser for live AI streaming:
    - Syncs animation cadence to the active monitor's refresh rate (60-144+ Hz)
    - Smoothly paces bursty token arrivals with adaptive catch-up
    - Fades newly revealed text in via per-character alpha interpolation (preserving
      Silver / Gold / Copper-Bronze syntax colors)
    - Smoothly glides the vertical scrollbar while respecting manual scroll-up
    """

    FADE_DURATION_SEC = 0.24

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("RelicDisplay")
        self.setReadOnly(True)
        self.setOpenExternalLinks(True)
        self.setUndoRedoEnabled(False)
        self.setPlaceholderText(placeholder)
        theme.style_markdown_editor(self)

        self._target_md: str = ""
        self._visible_len: int = 0
        self._char_budget: float = 0.0
        self._prev_doc_len: int = 0
        self._fade_spans: list[tuple[int, int, float]] = []

        self._last_tick_time: float = 0.0
        self._last_html_render_time: float = 0.0
        self._min_html_interval: float = 0.0

        self._stick_to_bottom: bool = True
        self._programmatic_scroll: bool = False

        self.verticalScrollBar().valueChanged.connect(self._on_scrollbar_value_changed)

        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim_timer.timeout.connect(self._on_anim_tick)

    def _get_frame_interval_ms(self) -> int:
        """Matches the current display's refresh rate (clamped between 60Hz and 144Hz)."""
        screen = self.screen() or QApplication.primaryScreen()
        hz = screen.refreshRate() if screen and screen.refreshRate() > 0 else 60.0
        hz = max(60.0, min(144.0, hz))
        return max(7, int(round(1000.0 / hz)))

    def _on_scrollbar_value_changed(self, value: int):
        if self._programmatic_scroll:
            return
        bar = self.verticalScrollBar()
        self._stick_to_bottom = (bar.maximum() == 0) or (value >= bar.maximum() - 16)

    def _set_scroll_value(self, value: int):
        bar = self.verticalScrollBar()
        clamped = max(bar.minimum(), min(value, bar.maximum()))
        self._programmatic_scroll = True
        try:
            bar.setValue(clamped)
        finally:
            self._programmatic_scroll = False

    def _doc_char_len(self) -> int:
        return max(0, self.document().characterCount() - 1)

    def _ensure_anim_running(self):
        if not self.isVisible():
            return
        interval_ms = self._get_frame_interval_ms()
        if self._anim_timer.interval() != interval_ms:
            self._anim_timer.setInterval(interval_ms)
        if not self._anim_timer.isActive():
            self._last_tick_time = time.perf_counter()
            self._anim_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._anim_timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if self._visible_len < len(self._target_md) or self._fade_spans:
            self.set_markdown_immediate(
                self._target_md,
                preserve_scroll=not self._stick_to_bottom,
                force_scroll_bottom=self._stick_to_bottom,
            )

    def set_plain_status(self, text: str):
        """Immediately clears streaming state and displays plain placeholder/status text."""
        self._anim_timer.stop()
        self._target_md = ""
        self._visible_len = 0
        self._char_budget = 0.0
        self._fade_spans.clear()
        self._prev_doc_len = 0
        self._stick_to_bottom = True

        self._programmatic_scroll = True
        try:
            self.setPlainText(text)
        finally:
            self._programmatic_scroll = False

    def set_markdown_immediate(
        self,
        markdown_text: str,
        preserve_scroll: bool = True,
        force_scroll_bottom: bool = False,
    ):
        """Renders full-opacity Markdown immediately (used for cached loads and user prompts)."""
        self._anim_timer.stop()
        self._fade_spans.clear()
        self._char_budget = 0.0
        self._target_md = markdown_text or ""
        self._visible_len = len(self._target_md)

        bar = self.verticalScrollBar()
        was_at_bottom = (bar.maximum() == 0) or (bar.value() >= bar.maximum() - 16)
        saved_scroll = bar.value()

        self._programmatic_scroll = True
        try:
            theme.render_markdown(self, self._target_md)
            self._prev_doc_len = self._doc_char_len()
            if force_scroll_bottom or (preserve_scroll and was_at_bottom):
                bar.setValue(bar.maximum())
                self._stick_to_bottom = True
            elif preserve_scroll:
                bar.setValue(min(saved_scroll, bar.maximum()))
                self._stick_to_bottom = False
            else:
                bar.setValue(0)
                self._stick_to_bottom = False
        finally:
            self._programmatic_scroll = False

    def stream_markdown(self, markdown_text: str):
        """Updates the target Markdown string and glides/fades newly arrived text in smoothly."""
        text = markdown_text or ""
        self._target_md = text

        # Handle sanitization regexes shrinking earlier text cleanly
        if len(text) < self._visible_len:
            self._visible_len = len(text)
            self._fade_spans.clear()
            if self.isVisible():
                self._render_html_slice(time.perf_counter(), record_fade=False)

        self._ensure_anim_running()

    def finish_streaming(self, final_markdown: str, force_scroll_bottom: bool = False):
        """
        Supplies the final sanitized text and lets any remaining buffered characters
        finish gliding and fading in smoothly instead of snapping abruptly.
        """
        if force_scroll_bottom:
            self._stick_to_bottom = True
        self.stream_markdown(final_markdown)

    def _advance_visible_len(self, dt: float) -> bool:
        backlog = len(self._target_md) - self._visible_len
        if backlog <= 0:
            self._char_budget = 0.0
            return False

        # Smooth frame-rate-independent pace + adaptive exponential catch-up on bursts
        catchup = backlog * (1.0 - math.exp(-15.0 * dt))
        base_pace = 95.0 * dt
        self._char_budget += max(base_pace, catchup)

        step = int(self._char_budget)
        if step <= 0:
            return False

        self._char_budget -= step
        new_len = min(len(self._target_md), self._visible_len + step)

        # Avoid pausing right on bare inline Markdown delimiters (e.g. half of '**')
        while (
            new_len < len(self._target_md)
            and self._target_md[new_len - 1] in _SYNTAX_SKIP_CHARS
            and (new_len - self._visible_len) < 12
        ):
            new_len += 1

        self._visible_len = new_len
        return True

    def _render_html_slice(self, now: float, record_fade: bool = True):
        bar = self.verticalScrollBar()
        saved_scroll = bar.value()
        doc_before = self._prev_doc_len
        visible_md = self._target_md[: self._visible_len]

        t0 = time.perf_counter()
        self._programmatic_scroll = True
        try:
            if not visible_md:
                self.clear()
            else:
                self.setHtml(theme.markdown_to_body_html(visible_md))

            doc_after = self._doc_char_len()

            if record_fade and doc_after > doc_before:
                self._fade_spans.append((doc_before, doc_after, now))
            elif doc_after < doc_before:
                self._fade_spans = [
                    (s, min(e, doc_after), b)
                    for s, e, b in self._fade_spans
                    if s < doc_after
                ]

            self._prev_doc_len = doc_after

            # Keep scroll steady; smooth glide toward bottom happens right after
            bar.setValue(min(saved_scroll, bar.maximum()))
        finally:
            self._programmatic_scroll = False

        render_sec = time.perf_counter() - t0
        self._last_html_render_time = now
        # Full native FPS for normal docs; auto-protects UI thread on huge transcripts
        self._min_html_interval = 0.0 if render_sec < 0.004 else min(0.032, render_sec * 2.0)

    def _apply_fade_spans(self, now: float):
        if not self._fade_spans:
            return

        doc = self.document()
        doc_len = self._doc_char_len()
        if doc_len <= 0:
            self._fade_spans.clear()
            return

        cursor = QTextCursor(doc)
        remaining: list[tuple[int, int, float]] = []

        cursor.beginEditBlock()
        try:
            for start, end, birth in self._fade_spans:
                clamped_start = max(0, min(start, doc_len))
                clamped_end = max(clamped_start, min(end, doc_len))
                if clamped_start >= clamped_end:
                    continue

                elapsed = now - birth
                t = min(1.0, max(0.0, elapsed / self.FADE_DURATION_SEC))
                if t >= 1.0:
                    alpha = 255
                else:
                    # Cubic ease-out for crisp, natural fade-in; min alpha keeps RGB intact
                    eased = 1.0 - (1.0 - t) ** 3
                    alpha = max(18, int(round(255 * eased)))
                    remaining.append((clamped_start, clamped_end, birth))

                self._set_span_alpha(cursor, clamped_start, clamped_end, alpha)
        finally:
            cursor.endEditBlock()

        self._fade_spans = remaining

    @staticmethod
    def _set_span_alpha(cursor: QTextCursor, start: int, end: int, alpha: int):
        """
        Updates only the alpha channel across [start, end), grouping consecutive
        characters with identical RGB colors so bold/heading/code colors stay intact.
        """
        pos = start
        while pos < end:
            # Position pos + 1 inspects the character format AT index `pos`
            cursor.setPosition(pos + 1)
            cur_fmt = cursor.charFormat()
            if cur_fmt.hasProperty(QTextFormat.Property.ForegroundBrush):
                col = cur_fmt.foreground().color()
                rgb = (col.red(), col.green(), col.blue()) if col.isValid() else _FALLBACK_RGB
            else:
                rgb = _FALLBACK_RGB

            run_end = pos + 1
            while run_end < end:
                cursor.setPosition(run_end + 1)
                next_fmt = cursor.charFormat()
                if next_fmt.hasProperty(QTextFormat.Property.ForegroundBrush):
                    ncol = next_fmt.foreground().color()
                    nrgb = (
                        (ncol.red(), ncol.green(), ncol.blue())
                        if ncol.isValid()
                        else _FALLBACK_RGB
                    )
                else:
                    nrgb = _FALLBACK_RGB
                if nrgb != rgb:
                    break
                run_end += 1

            cursor.setPosition(pos)
            cursor.setPosition(run_end, QTextCursor.MoveMode.KeepAnchor)
            new_fmt = QTextCharFormat()
            new_fmt.setForeground(QColor(rgb[0], rgb[1], rgb[2], alpha))
            cursor.mergeCharFormat(new_fmt)
            pos = run_end

    def _glide_scroll_bottom(self, dt: float) -> bool:
        """Smoothly eases the scrollbar to the bottom. Returns True if still moving."""
        if not self._stick_to_bottom:
            return False
        bar = self.verticalScrollBar()
        diff = bar.maximum() - bar.value()
        if diff <= 0:
            return False
        if diff <= 2:
            self._set_scroll_value(bar.maximum())
            return False

        step = max(1, int(math.ceil(diff * (1.0 - math.exp(-20.0 * dt)))))
        self._set_scroll_value(bar.value() + step)
        return bar.value() < bar.maximum()

    def _on_anim_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        # 1. Advance paced Markdown reveal & render HTML if due
        if self._visible_len < len(self._target_md):
            if (now - self._last_html_render_time) >= self._min_html_interval:
                if self._advance_visible_len(dt):
                    self._render_html_slice(now, record_fade=True)

        # 2. Animate per-character fade-in on newly revealed spans (full native FPS)
        if self._fade_spans:
            self._apply_fade_spans(now)

        # 3. Smoothly chase bottom scroll on new wrapped lines
        still_scrolling = self._glide_scroll_bottom(dt)

        # 4. Stop timer when completely caught up so idle CPU stays at 0%
        if (
            self._visible_len >= len(self._target_md)
            and not self._fade_spans
            and not still_scrolling
        ):
            self._anim_timer.stop()


def _create_icon_title(
    icon_name: str, text: str, color: str, object_name: str = "SectionTitle", size: int = 16
) -> tuple[QWidget, QLabel]:
    """Creates a tight horizontal icon + label header and returns (container, text_label)."""
    container = QWidget()
    row = QHBoxLayout(container)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(7)

    icon_lbl = QLabel()
    icon_lbl.setPixmap(icons.get_pixmap(icon_name, color, size))
    icon_lbl.setFixedSize(size, size)

    text_lbl = QLabel(text)
    text_lbl.setObjectName(object_name)

    row.addWidget(icon_lbl)
    row.addWidget(text_lbl)
    row.addStretch()
    return container, text_lbl


def _create_page_banner(title: str, subtitle: str, right_widget: QWidget = None) -> QFrame:
    """Creates a standardized metallic top banner for each chamber."""
    banner = QFrame()
    banner.setObjectName("PageBanner")
    banner_layout = QHBoxLayout(banner)
    banner_layout.setContentsMargins(24, 16, 24, 16)

    text_col = QVBoxLayout()
    text_col.setSpacing(2)
    title_lbl = QLabel(title)
    title_lbl.setObjectName("PageTitle")
    sub_lbl = QLabel(subtitle)
    sub_lbl.setObjectName("PageSubtitle")
    text_col.addWidget(title_lbl)
    text_col.addWidget(sub_lbl)

    banner_layout.addLayout(text_col)
    banner_layout.addStretch()
    if right_widget:
        banner_layout.addWidget(right_widget)

    return banner


def _create_relic_browser(placeholder: str) -> QTextBrowser:
    """Creates a styled read-only QTextBrowser configured for Markdown HTML output."""
    browser = QTextBrowser()
    browser.setObjectName("RelicDisplay")
    browser.setReadOnly(True)
    browser.setOpenExternalLinks(True)
    browser.setUndoRedoEnabled(False)
    browser.setPlaceholderText(placeholder)
    theme.style_markdown_editor(browser)
    return browser


class RelicDateButton(QPushButton):
    """Read-only Copper-Bronze date button with a custom Reliquary calendar popup."""

    date_changed = Signal(QDate)

    def __init__(self, initial_date: QDate = None, parent=None):
        super().__init__(parent)
        self._date = (
            initial_date if (initial_date and initial_date.isValid()) else QDate.currentDate()
        )
        self.setObjectName("RelicDateButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIcon(icons.get_icon("calendar", theme.BRONZE_BRIGHT, 14))
        self.setIconSize(QSize(14, 14))
        self.setFixedWidth(140)

        self._menu = QMenu(self)
        self._menu.setObjectName("CalendarPopupMenu")

        popup_container = QWidget(self._menu)
        popup_layout = QVBoxLayout(popup_container)
        popup_layout.setContentsMargins(6, 6, 6, 6)
        popup_layout.setSpacing(6)

        # --- Custom Month & Year Navigation Bar ---
        nav_row = QHBoxLayout()
        nav_row.setContentsMargins(0, 0, 0, 0)
        nav_row.setSpacing(4)

        self._prev_month_btn = self._make_nav_btn("chevron_left", lambda: self._shift_month(-1))
        self._month_label = QLabel()
        self._month_label.setObjectName("CalendarMonthLabel")
        self._month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._month_label.setFixedWidth(92)
        self._next_month_btn = self._make_nav_btn("chevron_right", lambda: self._shift_month(1))

        self._prev_year_btn = self._make_nav_btn("chevron_left", lambda: self._shift_year(-1))
        self._year_label = QLabel()
        self._year_label.setObjectName("CalendarYearLabel")
        self._year_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._year_label.setFixedWidth(48)
        self._next_year_btn = self._make_nav_btn("chevron_right", lambda: self._shift_year(1))

        nav_row.addWidget(self._prev_month_btn)
        nav_row.addWidget(self._month_label)
        nav_row.addWidget(self._next_month_btn)
        nav_row.addStretch()
        nav_row.addWidget(self._prev_year_btn)
        nav_row.addWidget(self._year_label)
        nav_row.addWidget(self._next_year_btn)

        # --- Day Grid (Built-in Navigation Bar Hidden) ---
        self._calendar = QCalendarWidget(popup_container)
        self._calendar.setNavigationBarVisible(False)
        self._calendar.setGridVisible(False)
        self._calendar.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self._calendar.clicked.connect(self._on_date_picked)
        self._style_calendar_formats()

        popup_layout.addLayout(nav_row)
        popup_layout.addWidget(self._calendar)

        action = QWidgetAction(self._menu)
        action.setDefaultWidget(popup_container)
        self._menu.addAction(action)

        self._sync_ui()
        self.clicked.connect(self._open_calendar)

    def _make_nav_btn(self, icon_name: str, callback) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("CalendarNavButton")
        btn.setIcon(icons.get_icon(icon_name, theme.BRONZE_BRIGHT, 14))
        btn.setIconSize(QSize(14, 14))
        btn.setFixedSize(26, 26)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(callback)
        return btn

    def _style_calendar_formats(self):
        """Replaces Qt's default bright-red weekends with the Reliquary palette."""
        header_fmt = QTextCharFormat()
        header_fmt.setForeground(QColor(theme.SILVER_MUTED))
        header_fmt.setBackground(QColor(theme.BG_SURFACE))
        self._calendar.setHeaderTextFormat(header_fmt)

        weekend_fmt = QTextCharFormat()
        weekend_fmt.setForeground(QColor(theme.BRONZE_BRIGHT))
        self._calendar.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, weekend_fmt)
        self._calendar.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, weekend_fmt)

    def date(self) -> QDate:
        return self._date

    def setDate(self, new_date: QDate):
        """Programmatically updates the date without emitting user date_changed."""
        if new_date and new_date.isValid():
            self._date = new_date
            self._sync_ui()

    def _set_user_date(self, new_date: QDate):
        if new_date and new_date.isValid() and new_date != self._date:
            self._date = new_date
            self._sync_ui()
            self.date_changed.emit(self._date)

    def _sync_ui(self):
        self.setText(f"  {self._date.toString('yyyy-MM-dd')}")
        self._month_label.setText(self._date.toString("MMMM"))
        self._year_label.setText(str(self._date.year()))
        self._calendar.setSelectedDate(self._date)
        self._calendar.setCurrentPage(self._date.year(), self._date.month())

    def _shift_month(self, delta: int):
        self._set_user_date(self._date.addMonths(delta))

    def _shift_year(self, delta: int):
        self._set_user_date(self._date.addYears(delta))

    def _open_calendar(self):
        self._sync_ui()
        self._menu.popup(self.mapToGlobal(QPoint(0, self.height() + 4)))

    def _on_date_picked(self, chosen_date: QDate):
        self._set_user_date(chosen_date)
        self._menu.close()


class WritePage(QWidget):
    """Page for composing new journal entries or editing existing ones."""
    # Emits (raw_title, tags, content, described_date_str)
    save_requested = Signal(str, str, str, str)
    cancel_edit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_editing: bool = False
        self._edit_baseline: dict | None = None
        self._edit_has_stashed_draft: bool = False
        self._date_user_modified: bool = False
        self._build_ui()

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Chamber Banner (Plain Engraved Status Text) ---
        self.mode_status_label = QLabel("New Inscription")
        self.mode_status_label.setObjectName("InscriptionStatus")
        banner = _create_page_banner(
            "Inscribe Relic",
            "Record thoughts, memories, and reflections into plaintext Markdown relics.",
            self.mode_status_label,
        )
        root_layout.addWidget(banner)

        # --- Main Content Area ---
        body_widget = QWidget()
        layout = QVBoxLayout(body_widget)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(14)

        # 1. Metadata Pedestal Card (Date in Copper-Bronze, Title, Tags)
        meta_card = QFrame()
        meta_card.setObjectName("RelicCard")
        meta_layout = QHBoxLayout(meta_card)
        meta_layout.setContentsMargins(16, 12, 16, 12)
        meta_layout.setSpacing(16)

        # Date column
        date_col = QVBoxLayout()
        date_col.setSpacing(4)
        date_lbl = QLabel("RELIC DATE")
        date_lbl.setObjectName("FieldLabel")
        self.date_picker = RelicDateButton(QDate.currentDate())
        self.date_picker.date_changed.connect(self._on_date_user_changed)
        date_col.addWidget(date_lbl)
        date_col.addWidget(self.date_picker)

        # Title column
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title_lbl = QLabel("INSCRIPTION TITLE")
        title_lbl.setObjectName("FieldLabel")
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Untitled Relic (Optional)")
        self.title_input.textChanged.connect(self._update_draft_controls)
        title_col.addWidget(title_lbl)
        title_col.addWidget(self.title_input)

        # Tags column
        tags_col = QVBoxLayout()
        tags_col.setSpacing(4)
        tags_lbl = QLabel("SIGILS & TAGS")
        tags_lbl.setObjectName("FieldLabel")
        self.tags_input = QLineEdit()
        self.tags_input.setPlaceholderText("#journal #reflection (defaults to #journal)")
        self.tags_input.textChanged.connect(self._update_draft_controls)
        tags_col.addWidget(tags_lbl)
        tags_col.addWidget(self.tags_input)

        meta_layout.addLayout(date_col)
        meta_layout.addLayout(title_col, stretch=3)
        meta_layout.addLayout(tags_col, stretch=2)
        layout.addWidget(meta_card)

        # 2. Manuscript Editor Card
        editor_card = QFrame()
        editor_card.setObjectName("RelicCard")
        editor_layout = QVBoxLayout(editor_card)
        editor_layout.setContentsMargins(14, 12, 14, 14)
        editor_layout.setSpacing(8)

        editor_header = QHBoxLayout()
        manuscript_lbl = QLabel("MANUSCRIPT")
        manuscript_lbl.setObjectName("FieldLabel")
        self.word_count_lbl = QLabel("0 words  •  0 characters")
        self.word_count_lbl.setObjectName("PageSubtitle")
        editor_header.addWidget(manuscript_lbl)
        editor_header.addStretch()
        editor_header.addWidget(self.word_count_lbl)

        self.editor = QTextEdit()
        self.editor.setObjectName("ManuscriptEditor")
        self.editor.setAcceptRichText(False)
        self.editor.setPlaceholderText("Clear your mind and inscribe your thoughts here...")
        self.editor.textChanged.connect(self._update_word_count)

        editor_layout.addLayout(editor_header)
        editor_layout.addWidget(self.editor, stretch=1)
        layout.addWidget(editor_card, stretch=1)

        # 3. Bottom Action Bar
        button_layout = QHBoxLayout()
        button_layout.setSpacing(12)

        self.clear_draft_btn = QPushButton("Clear Draft")
        self.clear_draft_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_draft_btn.setVisible(False)
        self.clear_draft_btn.clicked.connect(self._on_clear_draft_clicked)

        self.cancel_edit_btn = QPushButton("Cancel Edit")
        self.cancel_edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_edit_btn.setVisible(False)
        self.cancel_edit_btn.clicked.connect(self.cancel_edit_requested.emit)

        self.save_btn = QPushButton("Save Inscription")
        self.save_btn.setObjectName("GoldButton")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save_clicked)

        button_layout.addStretch()
        button_layout.addWidget(self.clear_draft_btn)
        button_layout.addWidget(self.cancel_edit_btn)
        button_layout.addWidget(self.save_btn)

        layout.addLayout(button_layout)
        root_layout.addWidget(body_widget, stretch=1)

    def _on_date_user_changed(self, _new_date: QDate):
        if self._is_editing:
            date_str = self.date_picker.date().toString("yyyy-MM-dd")
            draft_note = "  (new draft preserved)" if self._edit_has_stashed_draft else ""
            self.mode_status_label.setText(f"Editing Relic  •  {date_str}{draft_note}")
        else:
            self._date_user_modified = (self.date_picker.date() != QDate.currentDate())
            self._update_draft_controls()

    def _update_word_count(self):
        text = self.editor.toPlainText().strip()
        chars = len(text)
        words = len(text.split()) if text else 0
        self.word_count_lbl.setText(f"{words} words  •  {chars} characters")
        self._update_draft_controls()

    def _update_draft_controls(self):
        self.clear_draft_btn.setVisible(not self._is_editing and self.has_unsaved_new_draft())

    def _on_clear_draft_clicked(self):
        if self.editor.toPlainText().strip():
            reply = QMessageBox.question(
                self,
                "Clear Draft",
                "Discard your current unsaved inscription?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self.prep_new_entry()

    def _on_save_clicked(self):
        content = self.editor.toPlainText().strip()
        if not content:
            return
        raw_title = self.title_input.text().strip()
        tags = self.tags_input.text().strip()
        described_date_str = self.date_picker.date().toString("yyyy-MM-dd")
        self.save_requested.emit(raw_title, tags, content, described_date_str)

    def has_unsaved_new_draft(self) -> bool:
        """Returns True if composing a new entry with any entered text or custom date."""
        if self._is_editing:
            return False
        return bool(
            self.editor.toPlainText().strip()
            or self.title_input.text().strip()
            or self.tags_input.text().strip()
            or self._date_user_modified
        )

    def has_unsaved_edit_changes(self) -> bool:
        """Returns True if editing an existing relic and fields differ from its loaded snapshot."""
        if not self._is_editing or self._edit_baseline is None:
            return False
        return (
            self.date_picker.date().toString("yyyy-MM-dd") != self._edit_baseline["date"]
            or self.title_input.text() != self._edit_baseline["title"]
            or self.tags_input.text() != self._edit_baseline["tags"]
            or self.editor.toPlainText() != self._edit_baseline["content"]
        )

    def get_draft_state(self) -> dict:
        """Captures the current new-entry form values so they can be restored after an edit."""
        return {
            "date": QDate(self.date_picker.date()),
            "date_user_modified": self._date_user_modified,
            "title": self.title_input.text(),
            "tags": self.tags_input.text(),
            "content": self.editor.toPlainText(),
        }

    def restore_draft_state(self, state: dict):
        """Restores a previously stashed new-entry draft."""
        self._is_editing = False
        self._edit_baseline = None
        self._edit_has_stashed_draft = False

        saved_date = state.get("date")
        if isinstance(saved_date, QDate) and saved_date.isValid():
            self.date_picker.setDate(saved_date)
        else:
            self.date_picker.setDate(QDate.currentDate())

        self._date_user_modified = bool(state.get("date_user_modified", False))
        self.date_picker.setEnabled(True)
        self.title_input.setText(state.get("title", ""))
        self.tags_input.setText(state.get("tags", ""))
        self.editor.setPlainText(state.get("content", ""))

        self.mode_status_label.setText("New Inscription")
        self.save_btn.setText("Save Inscription")
        self.cancel_edit_btn.setText("Cancel Edit")
        self.cancel_edit_btn.setVisible(False)
        self._update_draft_controls()

    def refresh_date_if_pristine(self):
        """Updates the date picker to today only if the new-entry form is completely untouched."""
        if not self._is_editing and not self.has_unsaved_new_draft():
            self.date_picker.setDate(QDate.currentDate())

    def prep_new_entry(self):
        """Resets inputs for a brand new journal entry."""
        self._is_editing = False
        self._edit_baseline = None
        self._edit_has_stashed_draft = False
        self._date_user_modified = False
        self.date_picker.setDate(QDate.currentDate())
        self.date_picker.setEnabled(True)
        self.title_input.clear()
        self.tags_input.clear()
        self.editor.clear()
        self.mode_status_label.setText("New Inscription")
        self.save_btn.setText("Save Inscription")
        self.cancel_edit_btn.setText("Cancel Edit")
        self.cancel_edit_btn.setVisible(False)
        self._update_draft_controls()
        self.editor.setFocus()

    def load_entry_for_edit(
        self,
        entry_date: str,
        title: str,
        tags: str,
        content: str,
        has_stashed_draft: bool = False,
    ):
        """
        Populates the editor with an existing entry's metadata and prose,
        keeping the Relic Date unlocked so it can be corrected if needed.
        """
        self._is_editing = True
        self._edit_has_stashed_draft = has_stashed_draft
        self._date_user_modified = False
        self.editor.setPlainText(content)
        self.title_input.setText(title)
        self.tags_input.setText(tags)

        saved_date = QDate.fromString(entry_date or "", "yyyy-MM-dd")
        if saved_date.isValid():
            self.date_picker.setDate(saved_date)
        else:
            self.date_picker.setDate(QDate.currentDate())

        self.date_picker.setEnabled(True)
        active_date_str = self.date_picker.date().toString("yyyy-MM-dd")
        self._edit_baseline = {
            "date": active_date_str,
            "title": self.title_input.text(),
            "tags": self.tags_input.text(),
            "content": self.editor.toPlainText(),
        }

        draft_note = "  (new draft preserved)" if has_stashed_draft else ""
        self.mode_status_label.setText(f"Editing Relic  •  {active_date_str}{draft_note}")
        self.save_btn.setText("Update Inscription")
        self.cancel_edit_btn.setText(
            "Cancel && Return to Draft" if has_stashed_draft else "Cancel Edit"
        )
        self.cancel_edit_btn.setVisible(True)
        self._update_draft_controls()


class InsightsPage(QWidget):
    """Page displaying Entry, Weekly, and Monthly AI syntheses alongside Vault Chat."""
    chat_submitted = Signal(str)
    regenerate_requested = Signal(str)
    layout_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._enabled_scopes: list[str] = ["entry", "weekly", "monthly"]
        self._horizon_mode: str = "all"
        self._saved_main_sizes: list[int] = [380, 340]
        self._saved_horizons_sizes: list[int] = [330, 330, 330]
        self._applying_layout: bool = False
        self._initial_layout_applied: bool = False
        self._build_ui()

    def _create_horizon_card(
        self,
        icon_name: str,
        title_text: str,
        subtitle_text: str,
        scope: str,
        browser: StreamingMarkdownBrowser,
    ) -> QFrame:
        """Builds an ornate Reliquary card for a specific temporal insight horizon."""
        card = QFrame()
        card.setObjectName("RelicCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 14)
        card_layout.setSpacing(8)

        header_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)

        title_widget, _ = _create_icon_title(icon_name, title_text, theme.GOLD_PRIMARY, size=15)
        sub_lbl = QLabel(subtitle_text)
        sub_lbl.setObjectName("FieldLabel")
        title_col.addWidget(title_widget)
        title_col.addWidget(sub_lbl)

        regen_btn = QPushButton("  Distill")
        regen_btn.setObjectName("RelicToolButton")
        regen_btn.setIcon(icons.get_icon("refresh", theme.BRONZE_BRIGHT, 14))
        regen_btn.setIconSize(QSize(14, 14))
        regen_btn.setToolTip(f"Regenerate {title_text}")
        regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        regen_btn.clicked.connect(lambda _checked=False, s=scope: self.regenerate_requested.emit(s))

        header_row.addLayout(title_col)
        header_row.addStretch()
        header_row.addWidget(regen_btn)

        card_layout.addLayout(header_row)
        card_layout.addWidget(browser, stretch=1)
        return card

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Horizon Filter Pill Bar in Banner ---
        filter_bar = QWidget()
        self.horizon_filter_bar = filter_bar
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(0, 0, 0, 0)
        filter_layout.setSpacing(6)

        self.btn_view_all = QPushButton("  All Horizons")
        self.btn_view_entry = QPushButton("  Latest Relic")
        self.btn_view_weekly = QPushButton("  Weekly Arc")
        self.btn_view_monthly = QPushButton("  Monthly Synthesis")

        self.horizon_button_specs = {
            "all": (self.btn_view_all, "grid"),
            "entry": (self.btn_view_entry, "spark"),
            "weekly": (self.btn_view_weekly, "moon"),
            "monthly": (self.btn_view_monthly, "sun"),
        }

        for mode_key, (btn, _icon_name) in self.horizon_button_specs.items():
            btn.setObjectName("HorizonTab")
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=mode_key: self._set_horizon_view_mode(k))
            filter_layout.addWidget(btn)

        banner = _create_page_banner(
            "Divination & Oracle",
            "Multi-horizon psychological syntheses and semantic communion with your past.",
            filter_bar,
        )
        root_layout.addWidget(banner)

        # --- Vertical Splitter: Top (Horizons) / Bottom (Oracle Chat) ---
        self.main_splitter = QSplitter(Qt.Orientation.Vertical)
        self.main_splitter.setContentsMargins(20, 16, 20, 18)

        # 1. Top Section: Three Temporal Horizons in a Horizontal Splitter
        self.horizons_splitter = QSplitter(Qt.Orientation.Horizontal)

        self.entry_insight_display = StreamingMarkdownBrowser(
            "Analysis of your latest inscribed relic will materialize here..."
        )
        self.card_entry = self._create_horizon_card(
            "spark",
            "Latest Relic",
            "SINGLE ENTRY REFLECTION",
            "entry",
            self.entry_insight_display,
        )

        self.weekly_insight_display = StreamingMarkdownBrowser(
            "Weekly emotional arc (past 7 days) will synthesize automatically..."
        )
        self.card_weekly = self._create_horizon_card(
            "moon",
            "Weekly Arc",
            "PAST 7 DAYS SYNTHESIS",
            "weekly",
            self.weekly_insight_display,
        )

        self.monthly_insight_display = StreamingMarkdownBrowser(
            "Monthly thematic evolution (past 30 days) will synthesize automatically..."
        )
        self.card_monthly = self._create_horizon_card(
            "sun",
            "Monthly Synthesis",
            "PAST 30 DAYS EVOLUTION",
            "monthly",
            self.monthly_insight_display,
        )

        self.horizon_cards = {
            "entry": self.card_entry,
            "weekly": self.card_weekly,
            "monthly": self.card_monthly,
        }

        self.horizons_splitter.addWidget(self.card_entry)
        self.horizons_splitter.addWidget(self.card_weekly)
        self.horizons_splitter.addWidget(self.card_monthly)
        self.horizons_splitter.setSizes(self._saved_horizons_sizes)

        # 2. Bottom Section: Oracle Chamber (Vault Chat)
        oracle_card = QFrame()
        oracle_card.setObjectName("RelicCard")
        oracle_layout = QVBoxLayout(oracle_card)
        oracle_layout.setContentsMargins(16, 12, 16, 14)
        oracle_layout.setSpacing(10)

        oracle_header = QHBoxLayout()
        oracle_title_col = QVBoxLayout()
        oracle_title_col.setSpacing(2)
        oracle_title_widget, _ = _create_icon_title(
            "sparkles", "Converse with the Reliquary", theme.GOLD_PRIMARY, size=16
        )
        oracle_sub = QLabel(
            "LOCAL RAG ORACLE  •  RETRIEVES RELEVANT MEMORIES TO ANSWER YOUR QUESTIONS"
        )
        oracle_sub.setObjectName("FieldLabel")
        oracle_title_col.addWidget(oracle_title_widget)
        oracle_title_col.addWidget(oracle_sub)
        oracle_header.addLayout(oracle_title_col)
        oracle_header.addStretch()

        self.chat_display = StreamingMarkdownBrowser(
            "Inquire of your past entries... (e.g., 'What recurring anxieties or breakthroughs have I had recently?')"
        )

        chat_input_layout = QHBoxLayout()
        chat_input_layout.setSpacing(10)
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("Ask the Reliquary a question about your past...")
        self.chat_send_btn = QPushButton("Inquire")
        self.chat_send_btn.setObjectName("GoldButton")
        self.chat_send_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.chat_send_btn.clicked.connect(self._on_chat_send)
        self.chat_input.returnPressed.connect(self._on_chat_send)

        chat_input_layout.addWidget(self.chat_input, stretch=1)
        chat_input_layout.addWidget(self.chat_send_btn)

        oracle_layout.addLayout(oracle_header)
        oracle_layout.addWidget(self.chat_display, stretch=1)
        oracle_layout.addLayout(chat_input_layout)

        self.main_splitter.addWidget(self.horizons_splitter)
        self.main_splitter.addWidget(oracle_card)
        self.main_splitter.setSizes(self._saved_main_sizes)

        self.main_splitter.splitterMoved.connect(self._on_main_splitter_moved)
        self.horizons_splitter.splitterMoved.connect(self._on_horizons_splitter_moved)

        root_layout.addWidget(self.main_splitter, stretch=1)

        self.display_map: dict[str, StreamingMarkdownBrowser] = {
            "entry": self.entry_insight_display,
            "weekly": self.weekly_insight_display,
            "monthly": self.monthly_insight_display,
        }

        # Default to showing all 3 horizons side-by-side
        self._set_horizon_view_mode("all", emit_change=False)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_layout_applied:
            self._initial_layout_applied = True
            QTimer.singleShot(0, self._reapply_saved_splitters)

    def _compute_horizons_splitter_sizes(self) -> list[int]:
        """Builds splitter sizes for enabled horizons without collapsing visible cards."""
        if len(self._enabled_scopes) == 3:
            return list(self._saved_horizons_sizes)
        return [
            max(1, size) if scope in self._enabled_scopes else 0
            for scope, size in zip(("entry", "weekly", "monthly"), self._saved_horizons_sizes)
        ]

    def _reapply_saved_splitters(self):
        self._applying_layout = True
        try:
            if self._enabled_scopes:
                self.main_splitter.setSizes(self._saved_main_sizes)
                if self._horizon_mode == "all":
                    self.horizons_splitter.setSizes(self._compute_horizons_splitter_sizes())
        finally:
            self._applying_layout = False

    def _on_main_splitter_moved(self, _pos: int, _index: int):
        if self._applying_layout or not self._enabled_scopes:
            return
        sizes = self.main_splitter.sizes()
        if len(sizes) == 2 and sum(sizes) > 0:
            self._saved_main_sizes = sizes
            self.layout_changed.emit()

    def _on_horizons_splitter_moved(self, _pos: int, _index: int):
        if (
            self._applying_layout
            or self._horizon_mode != "all"
            or len(self._enabled_scopes) != 3
        ):
            return
        sizes = self.horizons_splitter.sizes()
        if len(sizes) == 3 and sum(sizes) > 0:
            self._saved_horizons_sizes = sizes
            self.layout_changed.emit()

    def get_layout_state(self) -> dict:
        """Returns the last valid splitter proportions and active horizon view mode."""
        return {
            "insights_main_splitter": list(self._saved_main_sizes),
            "insights_horizons_splitter": list(self._saved_horizons_sizes),
            "insights_horizon_mode": self._horizon_mode,
        }

    def apply_layout_state(self, layout: dict):
        """Restores saved splitter sizes and horizon view mode from configuration."""
        if not isinstance(layout, dict):
            return
        self._applying_layout = True
        try:
            main_sizes = _sanitize_splitter_sizes(layout.get("insights_main_splitter"), 2)
            if main_sizes is not None:
                self._saved_main_sizes = main_sizes
                if self._enabled_scopes:
                    self.main_splitter.setSizes(main_sizes)

            horizons_sizes = _sanitize_splitter_sizes(
                layout.get("insights_horizons_splitter"), 3
            )
            if horizons_sizes is not None:
                self._saved_horizons_sizes = horizons_sizes

            mode = layout.get("insights_horizon_mode", "all")
            if mode not in self.horizon_button_specs:
                mode = "all"
            self._set_horizon_view_mode(mode, emit_change=False)

            if mode == "all" and self._enabled_scopes:
                self.horizons_splitter.setSizes(self._compute_horizons_splitter_sizes())

            if not self.isVisible():
                self._initial_layout_applied = False
        finally:
            self._applying_layout = False

    def set_enabled_horizons(self, enabled_scopes: list[str]):
        """Shows only enabled divination horizons and collapses the top pane if all are off."""
        valid = [s for s in ("entry", "weekly", "monthly") if s in enabled_scopes]

        # Snapshot valid proportions before hiding any visible panes
        if not self._applying_layout and self.isVisible():
            if self._enabled_scopes:
                main_sizes = self.main_splitter.sizes()
                if len(main_sizes) == 2 and sum(main_sizes) > 0:
                    self._saved_main_sizes = main_sizes
            if len(self._enabled_scopes) == 3 and self._horizon_mode == "all":
                h_sizes = self.horizons_splitter.sizes()
                if len(h_sizes) == 3 and sum(h_sizes) > 0:
                    self._saved_horizons_sizes = h_sizes

        was_empty = (len(self._enabled_scopes) == 0)
        self._enabled_scopes = valid

        prev = self._applying_layout
        self._applying_layout = True
        try:
            if not valid:
                self.horizon_filter_bar.setVisible(False)
                self.horizons_splitter.setVisible(False)
                for card in self.horizon_cards.values():
                    card.setVisible(False)
                return

            self.horizons_splitter.setVisible(True)
            show_filter_bar = len(valid) >= 2
            self.horizon_filter_bar.setVisible(show_filter_bar)
            self.btn_view_all.setVisible(show_filter_bar)

            for scope in ("entry", "weekly", "monthly"):
                btn, _ = self.horizon_button_specs[scope]
                btn.setVisible(scope in valid)

            if self._horizon_mode != "all" and self._horizon_mode not in valid:
                self._horizon_mode = "all"

            self._set_horizon_view_mode(self._horizon_mode, emit_change=False)

            if was_empty or self.isVisible():
                self.main_splitter.setSizes(self._saved_main_sizes)
        finally:
            self._applying_layout = prev

    def _set_horizon_view_mode(self, mode: str, emit_change: bool = True):
        """Switches between viewing all enabled horizon cards side-by-side or focusing on one."""
        if mode not in self.horizon_button_specs:
            mode = "all"
        if mode != "all" and mode not in self._enabled_scopes:
            mode = "all"

        # Preserve current 3-column split before collapsing hidden panes
        if (
            not self._applying_layout
            and self._horizon_mode == "all"
            and mode != "all"
            and len(self._enabled_scopes) == 3
            and self.isVisible()
        ):
            cur_sizes = self.horizons_splitter.sizes()
            if len(cur_sizes) == 3 and sum(cur_sizes) > 0:
                self._saved_horizons_sizes = cur_sizes

        self._horizon_mode = mode

        for key, (btn, icon_name) in self.horizon_button_specs.items():
            is_active = (key == mode)
            btn.setProperty("active", "true" if is_active else "false")
            icon_color = theme.BRONZE_BRIGHT if is_active else theme.SILVER_MUTED
            btn.setIcon(icons.get_icon(icon_name, icon_color, 14))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        for scope, card in self.horizon_cards.items():
            is_enabled = scope in self._enabled_scopes
            card.setVisible(is_enabled and (mode == "all" or mode == scope))

        if mode == "all" and self._enabled_scopes:
            prev = self._applying_layout
            self._applying_layout = True
            try:
                self.horizons_splitter.setSizes(self._compute_horizons_splitter_sizes())
            finally:
                self._applying_layout = prev

        if emit_change and not self._applying_layout:
            self.layout_changed.emit()

    def _on_chat_send(self):
        user_text = self.chat_input.text().strip()
        if not user_text:
            return
        self.chat_input.clear()
        self.set_chat_input_enabled(False)
        self.chat_submitted.emit(user_text)

    def set_chat_input_enabled(self, enabled: bool):
        """Enables or disables the chat input bar during streaming."""
        self.chat_input.setDisabled(not enabled)
        self.chat_send_btn.setDisabled(not enabled)
        if enabled:
            self.chat_input.setFocus()

    def schedule_insight_markdown(self, scope: str, markdown_text: str):
        """Streams updated insight Markdown smoothly at native refresh rate with fade-in."""
        widget = self.display_map.get(scope)
        if widget:
            widget.stream_markdown(markdown_text)

    def finish_insight_markdown(self, scope: str, markdown_text: str):
        """Lets the final insight characters finish gliding & fading smoothly."""
        widget = self.display_map.get(scope)
        if widget:
            widget.finish_streaming(markdown_text)

    def update_insight_markdown(
        self, scope: str, markdown_text: str, preserve_scroll: bool = True
    ):
        """Immediately renders static/cached insight Markdown at full opacity."""
        widget = self.display_map.get(scope)
        if widget:
            widget.set_markdown_immediate(markdown_text, preserve_scroll=preserve_scroll)

    def set_insight_plain_text(self, scope: str, text: str):
        """Sets plain placeholder/status text and resets any active stream animation."""
        widget = self.display_map.get(scope)
        if widget:
            widget.set_plain_status(text)

    def schedule_chat_markdown(self, markdown_text: str):
        """Streams updated chat Markdown smoothly at native refresh rate with fade-in."""
        self.chat_display.stream_markdown(markdown_text)

    def finish_chat_markdown(self, markdown_text: str):
        """Lets the final chat reply + divider glide & fade smoothly to completion."""
        self.chat_display.finish_streaming(markdown_text, force_scroll_bottom=False)

    def update_chat_markdown(self, markdown_text: str, force_scroll_bottom: bool = False):
        """Immediately updates the chat display (e.g., when appending a new user turn)."""
        self.chat_display.set_markdown_immediate(
            markdown_text,
            preserve_scroll=not force_scroll_bottom,
            force_scroll_bottom=force_scroll_bottom,
        )


class ArchivePage(QWidget):
    """Page containing the 2D UMAP Psychic Map and The Vault entry browser."""
    sync_requested = Signal()
    entry_selected = Signal(dict)
    edit_requested = Signal(dict)
    delete_requested = Signal(str)
    layout_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.preview_data = None
        self._preview_mode: str = "none"  # "none", "fragment", or "full"
        self.current_map_data = []
        self.last_selected_node_id = None
        self.loading_step = 0

        self._saved_main_sizes: list[int] = [270, 450]
        self._saved_vault_sizes: list[int] = [340, 620]
        self._applying_layout: bool = False
        self._initial_layout_applied: bool = False

        self.loading_timer = QTimer(self)
        self.loading_timer.timeout.connect(self._update_loading_animation)

        self._build_ui()

    @staticmethod
    def _format_node_label(data: dict) -> str:
        """Formats a readable date + title label for map tooltips and segment headers."""
        if not data:
            return ""
        date_str = data.get("entry_date", "")
        title = (data.get("title") or "").strip()
        if date_str and title:
            return f"{date_str} | {title}"
        return title or date_str or "Untitled"

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Banner with Copper-Bronze Sync Button ---
        self.sync_btn = QPushButton("  Reindex")
        self.sync_btn.setObjectName("RelicToolButton")
        self.sync_btn.setIcon(icons.get_icon("refresh", theme.BRONZE_BRIGHT, 14))
        self.sync_btn.setIconSize(QSize(14, 14))
        self.sync_btn.setToolTip("Rebuild SQLite & vector index from Markdown files on disk")
        self.sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_btn.clicked.connect(self.sync_requested.emit)

        banner = _create_page_banner(
            "Sanctum & Psychic Map",
            "Explore the 2D constellation of your thoughts and browse inscribed relics.",
            self.sync_btn,
        )
        root_layout.addWidget(banner)

        self.main_splitter = QSplitter(Qt.Orientation.Vertical)
        self.main_splitter.setContentsMargins(20, 16, 20, 18)

        # --- TOP HALF: PSYCHIC MAP CARD ---
        map_card = QFrame()
        map_card.setObjectName("RelicCard")
        map_layout = QVBoxLayout(map_card)
        map_layout.setContentsMargins(14, 10, 14, 12)
        map_layout.setSpacing(8)

        map_header = QHBoxLayout()
        map_title_widget, _ = _create_icon_title(
            "compass", "Psychic Constellation (UMAP Projection)", theme.GOLD_PRIMARY, size=16
        )

        legend_lbl = QLabel(
            f"<span style='color:{theme.SILVER_PEWTER};'>●</span> All Relics &nbsp;&nbsp;"
            f"<span style='color:{theme.BRONZE_BRIGHT};'>●</span> Adjacent Fragment &nbsp;&nbsp;"
            f"<span style='color:{theme.GOLD_PRIMARY};'>●</span> Focused Fragment"
        )
        legend_lbl.setStyleSheet("font-size: 12px;")

        map_header.addWidget(map_title_widget)
        map_header.addStretch()
        map_header.addWidget(legend_lbl)
        map_layout.addLayout(map_header)

        self.map_stack = QStackedWidget()

        self.loading_label = QLabel(
            f"<span style='color:{theme.GOLD_PRIMARY}; font-size:15px;'>"
            "Charting Psychic Constellation</span><br><br>"
            f"<span style='color:{theme.SILVER_MUTED};'>( ✧ ✧ ✧ )</span>"
        )
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_label.setStyleSheet(
            f"background-color: {theme.BG_ABYSS}; border: 1px solid {theme.SILVER_SUBTLE}; "
            "border-radius: 6px; font-size: 15px;"
        )

        self.vector_map = pg.PlotWidget()
        self.vector_map.setBackground(theme.BG_ABYSS)
        self.vector_map.hideAxis("left")
        self.vector_map.hideAxis("bottom")
        self.vector_map.setAspectLocked(True)

        
        # Disable pyqtgraph's built-in scientific plot/export right-click menus
        self.vector_map.setMenuEnabled(False)
        self.vector_map.getViewBox().setMenuEnabled(False)
        self.vector_map.scene().contextMenu = []

        self.vector_map.setStyleSheet(
            f"border: 1px solid {theme.SILVER_SUBTLE}; border-radius: 6px;"
        )

        # Layer 0: Subtle celestial astrolabe rings & crosshairs (non-interactive)
        self._astrolabe_items: list[pg.PlotDataItem] = []

        # Layer 1: Soft translucent nebula haze showing cluster density (non-interactive)
        self.map_nebula = pg.ScatterPlotItem(
            pen=pg.mkPen(None),
            hoverable=False,
            pxMode=True,
        )
        self.map_nebula.setZValue(1)
        self.vector_map.addItem(self.map_nebula)

        # Layer 2: Copper-Bronze constellation line linking paragraphs of the selected relic
        self.constellation_lines = pg.PlotDataItem(
            pen=pg.mkPen(224, 102, 62, 125, width=1.3, cosmetic=True),
            antialias=True,
        )
        self.constellation_lines.setZValue(2)
        self.vector_map.addItem(self.constellation_lines)

        # Layer 3: Soft outer star blooms for selected/focused stars (non-interactive)
        self.map_glow = pg.ScatterPlotItem(
            pen=pg.mkPen(None),
            hoverable=False,
            pxMode=True,
        )
        self.map_glow.setZValue(3)
        self.vector_map.addItem(self.map_glow)

        # Layer 4: Crisp clickable star cores
        self.map_scatter = pg.ScatterPlotItem(
            size=6,
            pen=pg.mkPen(None),
            hoverable=True,
            hoverPen=pg.mkPen(245, 226, 156, 140, width=2.0),
            hoverBrush=pg.mkBrush(255, 236, 165, 245),
            hoverSize=10,
            pxMode=True,
            tip=lambda x, y, data: self._format_node_label(data),
        )
        self.map_scatter.setZValue(4)
        self.map_scatter.sigClicked.connect(self._on_map_node_clicked)
        self.vector_map.addItem(self.map_scatter)
        self.vector_map.scene().sigMouseClicked.connect(self._on_map_scene_clicked)

        self.map_stack.addWidget(self.loading_label)
        self.map_stack.addWidget(self.vector_map)
        map_layout.addWidget(self.map_stack, stretch=1)

        # --- BOTTOM HALF: THE VAULT SPLITTER (LIST + PREVIEW) ---
        self.vault_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Card: Archive List + Search Bar
        list_card = QFrame()
        list_card.setObjectName("RelicCard")
        list_layout = QVBoxLayout(list_card)
        list_layout.setContentsMargins(14, 12, 14, 14)
        list_layout.setSpacing(8)

        list_header = QHBoxLayout()
        vault_title_widget, _ = _create_icon_title(
            "vault", "Inscribed Relics", theme.GOLD_PRIMARY, size=15
        )
        self.entry_count_lbl = QLabel("0 relics")
        self.entry_count_lbl.setObjectName("FieldLabel")
        list_header.addWidget(vault_title_widget)
        list_header.addStretch()
        list_header.addWidget(self.entry_count_lbl)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter relics by date, title, or #tag...")
        self.search_input.addAction(
            icons.get_icon("search", theme.SILVER_MUTED, 14),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_input.textChanged.connect(self._filter_archive_list)

        self.archive_list = QListWidget()
        self.archive_list.itemClicked.connect(self._on_list_item_clicked)

        list_layout.addLayout(list_header)
        list_layout.addWidget(self.search_input)
        list_layout.addWidget(self.archive_list, stretch=1)

        # Right Card: Relic Reader & Actions
        preview_card = QFrame()
        preview_card.setObjectName("RelicCard")
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(14, 12, 14, 14)
        preview_layout.setSpacing(8)

        preview_header = QHBoxLayout()
        preview_title_widget, self.preview_title_lbl = _create_icon_title(
            "scroll", "Relic Inspection", theme.GOLD_PRIMARY, size=15
        )
        preview_header.addWidget(preview_title_widget)
        preview_header.addStretch()

        self.edit_btn = QPushButton("  Edit Relic")
        self.edit_btn.setObjectName("RelicToolButton")
        self.edit_btn.setIcon(icons.get_icon("edit", theme.BRONZE_BRIGHT, 14))
        self.edit_btn.setIconSize(QSize(14, 14))
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.delete_btn = QPushButton("  Expunge")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.setIcon(icons.get_icon("trash", theme.CRIMSON_TEXT, 14))
        self.delete_btn.setIconSize(QSize(14, 14))
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.edit_btn.clicked.connect(self._on_edit_clicked)
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        self._sync_preview_actions()

        preview_header.addWidget(self.edit_btn)
        preview_header.addWidget(self.delete_btn)

        self.preview_text = _create_relic_browser(
            "Select a relic from the Sanctum or click a node in the Psychic Map to inspect..."
        )

        preview_layout.addLayout(preview_header)
        preview_layout.addWidget(self.preview_text, stretch=1)

        self.vault_splitter.addWidget(list_card)
        self.vault_splitter.addWidget(preview_card)
        self.vault_splitter.setSizes(self._saved_vault_sizes)

        self.main_splitter.addWidget(map_card)
        self.main_splitter.addWidget(self.vault_splitter)
        self.main_splitter.setSizes(self._saved_main_sizes)

        self.main_splitter.splitterMoved.connect(self._on_main_splitter_moved)
        self.vault_splitter.splitterMoved.connect(self._on_vault_splitter_moved)

        root_layout.addWidget(self.main_splitter, stretch=1)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_layout_applied:
            self._initial_layout_applied = True
            QTimer.singleShot(0, self._reapply_saved_splitters)

    def _reapply_saved_splitters(self):
        self._applying_layout = True
        try:
            self.main_splitter.setSizes(self._saved_main_sizes)
            self.vault_splitter.setSizes(self._saved_vault_sizes)
        finally:
            self._applying_layout = False

    def _on_main_splitter_moved(self, _pos: int, _index: int):
        if self._applying_layout:
            return
        sizes = self.main_splitter.sizes()
        if len(sizes) == 2 and sum(sizes) > 0:
            self._saved_main_sizes = sizes
            self.layout_changed.emit()

    def _on_vault_splitter_moved(self, _pos: int, _index: int):
        if self._applying_layout:
            return
        sizes = self.vault_splitter.sizes()
        if len(sizes) == 2 and sum(sizes) > 0:
            self._saved_vault_sizes = sizes
            self.layout_changed.emit()

    def get_layout_state(self) -> dict:
        """Returns the last valid splitter proportions for the Sanctum page."""
        return {
            "archive_main_splitter": list(self._saved_main_sizes),
            "archive_vault_splitter": list(self._saved_vault_sizes),
        }

    def apply_layout_state(self, layout: dict):
        """Restores saved splitter sizes from configuration."""
        if not isinstance(layout, dict):
            return
        self._applying_layout = True
        try:
            main_sizes = _sanitize_splitter_sizes(layout.get("archive_main_splitter"), 2)
            if main_sizes is not None:
                self._saved_main_sizes = main_sizes
                self.main_splitter.setSizes(main_sizes)

            vault_sizes = _sanitize_splitter_sizes(layout.get("archive_vault_splitter"), 2)
            if vault_sizes is not None:
                self._saved_vault_sizes = vault_sizes
                self.vault_splitter.setSizes(vault_sizes)

            if not self.isVisible():
                self._initial_layout_applied = False
        finally:
            self._applying_layout = False

    # --- LOADING ANIMATION & MAP RENDERING ---
    def start_map_loading(self):
        self.map_stack.setCurrentIndex(0)
        self.loading_timer.start(250)

    def show_cached_map(self):
        self.map_stack.setCurrentIndex(1 if self.current_map_data else 0)

    def _update_loading_animation(self):
        stars = ["✧", "✧", "✧"]
        stars[self.loading_step] = "<span style='color: transparent;'>✧</span>"
        star_str = " ".join(stars)
        self.loading_label.setText(
            f"<span style='color:{theme.GOLD_PRIMARY}; font-size:15px;'>"
            "Charting Psychic Constellation</span><br><br>"
            f"<span style='color:{theme.GOLD_BRIGHT};'>( {star_str} )</span>"
        )
        self.loading_step = (self.loading_step + 1) % 3

    def _clear_astrolabe(self):
        for item in self._astrolabe_items:
            self.vector_map.removeItem(item)
        self._astrolabe_items.clear()

    def _build_astrolabe(self, cx: float, cy: float, radius: float):
        """Draws faint metallic astrolabe rings and crosshairs behind the starfield."""
        self._clear_astrolabe()
        ring_pen = pg.mkPen(120, 134, 156, 26, width=1.0, cosmetic=True)
        axis_pen = pg.mkPen(
            120, 134, 156, 20, width=1.0, style=Qt.PenStyle.DashLine, cosmetic=True
        )

        # Three concentric celestial rings
        steps = 128
        for scale in (0.45, 0.85, 1.25):
            r = radius * scale
            xs = [cx + r * math.cos(2.0 * math.pi * i / steps) for i in range(steps + 1)]
            ys = [cy + r * math.sin(2.0 * math.pi * i / steps) for i in range(steps + 1)]
            ring = pg.PlotDataItem(xs, ys, pen=ring_pen, antialias=True)
            ring.setZValue(0)
            self.vector_map.addItem(ring)
            self._astrolabe_items.append(ring)

        # Subtle horizontal & vertical celestial crosshairs
        span = radius * 1.45
        h_axis = pg.PlotDataItem([cx - span, cx + span], [cy, cy], pen=axis_pen)
        v_axis = pg.PlotDataItem([cx, cx], [cy - span, cy + span], pen=axis_pen)
        h_axis.setZValue(0)
        v_axis.setZValue(0)
        self.vector_map.addItem(h_axis)
        self.vector_map.addItem(v_axis)
        self._astrolabe_items.extend([h_axis, v_axis])

    @staticmethod
    def _assign_recency_scores(map_data: list[dict]):
        """Normalizes entry dates to [0.0, 1.0] so newer memories shine slightly brighter."""
        ordinals = []
        for item in map_data:
            date_str = item.get("entry_date", "")
            ordinal = None
            if date_str:
                try:
                    ordinal = datetime.strptime(date_str[:10], "%Y-%m-%d").toordinal()
                except ValueError:
                    ordinal = None
            ordinals.append(ordinal)

        valid = [o for o in ordinals if o is not None]
        if not valid or min(valid) == max(valid):
            for item in map_data:
                item["recency"] = 0.75
            return

        lo, hi = min(valid), max(valid)
        span = float(hi - lo)
        for item, ordinal in zip(map_data, ordinals):
            item["recency"] = 0.5 if ordinal is None else (ordinal - lo) / span

    def clear_map(self):
        """Clears cached Psychic Map points (e.g. when switching Vaults)."""
        self.loading_timer.stop()
        self.current_map_data = []
        self.last_selected_node_id = None
        self._clear_astrolabe()
        self.map_nebula.setData([])
        self.constellation_lines.setData([], [])
        self.map_glow.setData([])
        self.map_scatter.setData([])
        self.map_stack.setCurrentIndex(0)

    def render_map(self, map_data: list[dict]):
        self.loading_timer.stop()
        self.last_selected_node_id = None

        # Assign a stable node_id to each point for deterministic overlap cycling
        for idx, item in enumerate(map_data):
            item["node_id"] = idx

        self.current_map_data = map_data
        if not map_data:
            self._clear_astrolabe()
            self.map_nebula.setData([])
            self.constellation_lines.setData([], [])
            self.map_glow.setData([])
            self.map_scatter.setData([])
            self.loading_label.setText(
                f"<span style='color:{theme.SILVER_MUTED};'>"
                "Inscribe at least three relics or paragraphs to project the Psychic Constellation."
                "</span>"
            )
            self.map_stack.setCurrentIndex(0)
            return

        self._assign_recency_scores(map_data)

        xs = [item["x"] for item in map_data]
        ys = [item["y"] for item in map_data]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0
        max_r = max(
            (math.hypot(item["x"] - cx, item["y"] - cy) for item in map_data),
            default=1.0,
        ) or 1.0

        self._build_astrolabe(cx, cy, max_r)
        selected_filename = self.preview_data["filename"] if self.preview_data else None
        self.refresh_map_colors(selected_filename=selected_filename)

        # Frame the actual starfield comfortably without zooming out to the outer rings
        pad_x = max((max_x - min_x) * 0.12, 0.35)
        pad_y = max((max_y - min_y) * 0.12, 0.35)
        self.vector_map.setRange(
            xRange=(min_x - pad_x, max_x + pad_x),
            yRange=(min_y - pad_y, max_y + pad_y),
            padding=0,
        )
        self.map_stack.setCurrentIndex(1)

    def refresh_map_colors(
        self,
        selected_filename: str = None,
        selected_chunk: str = None,
        selected_node_id: int = None,
    ):
        if not self.current_map_data:
            return

        nebula_brush = pg.mkBrush(155, 174, 206, 9)

        nebula_spots = []
        glow_spots = []
        base_spots = []
        file_spots = []
        active_spots = []
        constellation_pts = []

        for item in self.current_map_data:
            pos = (item["x"], item["y"])
            recency = item.get("recency", 0.75)

            nebula_spots.append({
                "pos": pos,
                "size": 24,
                "brush": nebula_brush,
                "pen": pg.mkPen(None),
            })

            is_same_file = bool(selected_filename and item["filename"] == selected_filename)
            if is_same_file:
                constellation_pts.append(pos)

            is_active_node = (
                (selected_node_id is not None and item.get("node_id") == selected_node_id)
                or (
                    selected_node_id is None
                    and is_same_file
                    and selected_chunk
                    and item["chunk_text"] == selected_chunk
                )
            )

            if is_active_node:
                # Layered Radiant Gold star bloom + crisp champagne-gold core
                glow_spots.append({
                    "pos": pos,
                    "size": 26,
                    "brush": pg.mkBrush(245, 198, 48, 42),
                    "pen": pg.mkPen(None),
                })
                glow_spots.append({
                    "pos": pos,
                    "size": 15,
                    "brush": pg.mkBrush(245, 212, 88, 105),
                    "pen": pg.mkPen(None),
                })
                active_spots.append({
                    "pos": pos,
                    "data": item,
                    "size": 8.5,
                    "brush": pg.mkBrush(255, 240, 178, 255),
                    "pen": pg.mkPen(245, 198, 48, 220, width=1.2),
                })
            elif is_same_file:
                # Layered Copper-Bronze ember bloom + crisp burnished copper core
                glow_spots.append({
                    "pos": pos,
                    "size": 18,
                    "brush": pg.mkBrush(218, 86, 46, 52),
                    "pen": pg.mkPen(None),
                })
                file_spots.append({
                    "pos": pos,
                    "data": item,
                    "size": 7.5,
                    "brush": pg.mkBrush(240, 126, 86, 245),
                    "pen": pg.mkPen(250, 182, 152, 170, width=1.0),
                })
            else:
                # Crisp recency-shaded Silver starlight (pewter -> sterling)
                r = int(136 + 74 * recency)
                g = int(148 + 74 * recency)
                b = int(170 + 70 * recency)
                alpha = int(85 + 105 * recency)
                star_size = 4.6 + 1.8 * recency
                base_spots.append({
                    "pos": pos,
                    "data": item,
                    "size": star_size,
                    "brush": pg.mkBrush(r, g, b, alpha),
                    "pen": pg.mkPen(None),
                })

        # Draw delicate constellation trace connecting the selected relic's fragments
        if len(constellation_pts) >= 2:
            self.constellation_lines.setData(
                [p[0] for p in constellation_pts],
                [p[1] for p in constellation_pts],
            )
        else:
            self.constellation_lines.setData([], [])

        self.map_nebula.setData(nebula_spots)
        self.map_glow.setData(glow_spots)
        # Render active gold star last so it always sits on top of overlapping points
        self.map_scatter.setData(base_spots + file_spots + active_spots)

    def _on_map_node_clicked(self, _plot, points, *_args):
        if len(points) == 0:
            return

        # Sort clicked nodes by stable node_id so cycling order stays deterministic
        clicked_nodes = sorted(
            (p.data() for p in points if p.data() is not None),
            key=lambda d: d.get("node_id", 0),
        )
        if not clicked_nodes:
            return

        clicked_ids = [d.get("node_id") for d in clicked_nodes]
        if self.last_selected_node_id in clicked_ids:
            next_idx = (clicked_ids.index(self.last_selected_node_id) + 1) % len(clicked_nodes)
            node_data = clicked_nodes[next_idx]
        else:
            node_data = clicked_nodes[0]

        self.last_selected_node_id = node_data.get("node_id")
        self._preview_mode = "fragment"

        self.refresh_map_colors(
            selected_filename=node_data["filename"],
            selected_chunk=node_data["chunk_text"],
            selected_node_id=self.last_selected_node_id,
        )

        header_label = self._format_node_label(node_data)
        overlap_note = (
            f" *(Point {clicked_nodes.index(node_data) + 1} of {len(clicked_nodes)} overlapping)*"
            if len(clicked_nodes) > 1
            else ""
        )
        self.preview_title_lbl.setText(header_label)
        preview_content = (
            f"### {header_label}{overlap_note}\n\n"
            f"**Constellation Fragment:**\n\n{node_data['chunk_text']}"
        )
        theme.render_markdown(self.preview_text, preview_content)

        for i in range(self.archive_list.count()):
            item = self.archive_list.item(i)
            entry_data = item.data(Qt.ItemDataRole.UserRole)
            if entry_data["filename"] == node_data["filename"]:
                self.archive_list.setCurrentItem(item)
                self.preview_data = entry_data
                break
        self._sync_preview_actions()

    def _sync_preview_actions(self):
        has_selection = self.preview_data is not None
        self.edit_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)

    def clear_selection(self):
        """Clears the active selection across the Vault list, preview pane, and Psychic Map."""
        self.preview_data = None
        self._preview_mode = "none"
        self.last_selected_node_id = None
        self.archive_list.clearSelection()
        self.archive_list.setCurrentItem(None)
        self.preview_text.clear()
        self.preview_title_lbl.setText("Relic Inspection")
        self._sync_preview_actions()
        self.refresh_map_colors()

    def _on_map_scene_clicked(self, event):
        """Deselects everything when left-clicking empty space inside the Psychic Map."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if not self.current_map_data or self.preview_data is None:
            return

        vb = self.vector_map.getViewBox()
        if not vb.sceneBoundingRect().contains(event.scenePos()):
            return

        local_pos = self.map_scatter.mapFromScene(event.scenePos())
        if len(self.map_scatter.pointsAt(local_pos)) == 0:
            self.clear_selection()

    # --- VAULT LIST OPERATIONS ---
    def _filter_archive_list(self, query: str):
        """Filters the archive list items in real time without altering selection state."""
        q = query.strip().lower()
        for i in range(self.archive_list.count()):
            item = self.archive_list.item(i)
            item.setHidden(bool(q and q not in item.text().lower()))

    def populate_entries(self, entries: list[dict]):
        self.archive_list.clear()
        self.preview_text.clear()
        self.preview_data = None
        self._preview_mode = "none"
        self.last_selected_node_id = None
        self.preview_title_lbl.setText("Relic Inspection")
        self.entry_count_lbl.setText(f"{len(entries)} relics")
        self._sync_preview_actions()

        # Assign chronological same-day numbers purely from metadata
        # (entries arrive newest-first, so walk in reverse to number oldest -> newest)
        key_counts: dict[tuple[str, str], int] = {}
        entry_indices: list[int] = [1] * len(entries)
        for rev_idx in range(len(entries) - 1, -1, -1):
            entry = entries[rev_idx]
            key = (entry.get("entry_date", ""), (entry.get("title") or "").strip().lower())
            count = key_counts.get(key, 0) + 1
            key_counts[key] = count
            entry_indices[rev_idx] = count

        for entry, same_day_index in zip(entries, entry_indices):
            display_text = storage.format_archive_label(entry, same_day_index=same_day_index)
            item = QListWidgetItem(display_text)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.archive_list.addItem(item)

        if self.search_input.text().strip():
            self._filter_archive_list(self.search_input.text())

    def select_entry_by_filename(self, filename: str):
        for i in range(self.archive_list.count()):
            item = self.archive_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole)["filename"] == filename:
                self.archive_list.setCurrentItem(item)
                self._on_list_item_clicked(item)
                break

    def _on_list_item_clicked(self, item: QListWidgetItem):
        clicked_data = item.data(Qt.ItemDataRole.UserRole)
        clicked_filename = clicked_data["filename"]
        is_same_entry = bool(
            self.preview_data and self.preview_data["filename"] == clicked_filename
        )

        # Clicking the already-selected entry while viewing the full relic deselects it.
        # If currently viewing only a map fragment, the first click promotes it to the full relic.
        if is_same_entry and self._preview_mode == "full":
            self.clear_selection()
            return

        self.preview_data = clicked_data
        self._preview_mode = "full"
        self.last_selected_node_id = None
        header_label = self._format_node_label(self.preview_data)
        self.preview_title_lbl.setText(header_label)
        self._sync_preview_actions()
        self.refresh_map_colors(selected_filename=clicked_filename)
        self.entry_selected.emit(self.preview_data)

    def set_preview_content(self, content: str):
        if content is not None:
            theme.render_markdown(self.preview_text, content)
        else:
            self.preview_text.setPlainText("[ Error: Markdown file not found on disk ]")

    def _on_edit_clicked(self):
        if self.preview_data:
            self.edit_requested.emit(self.preview_data)

    def _on_delete_clicked(self):
        if self.preview_data:
            self.delete_requested.emit(self.preview_data["filename"])