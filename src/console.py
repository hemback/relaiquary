# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0
import re
import sys
import threading
from collections import deque
from datetime import datetime

from PySide6.QtCore import (
    QObject,
    QSize,
    Qt,
    QTimer,
    QtMsgType,
    Signal,
    qInstallMessageHandler,
)
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import icons
import theme

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

class StreamTee:
    """
    Wraps stdout or stderr so output continues to any attached terminal while
    simultaneously forwarding chunks to ConsoleManager.
    """

    def __init__(self, stream_name: str, original_stream, manager: "ConsoleManager"):
        self._stream_name = stream_name
        self._original = original_stream
        self._manager = manager
        self._local = threading.local()

    def write(self, text) -> int:
        if text is None:
            return 0
        if not isinstance(text, str):
            text = str(text)
        if not text:
            return 0

        if self._original is not None:
            try:
                self._original.write(text)
            except Exception:
                pass

        if getattr(self._local, "writing", False):
            return len(text)

        self._local.writing = True
        try:
            self._manager.record(self._stream_name, text)
        except Exception:
            pass
        finally:
            self._local.writing = False

        return len(text)

    def flush(self):
        if self._original is not None:
            try:
                self._original.flush()
            except Exception:
                pass

    def isatty(self) -> bool:
        if self._original is not None and hasattr(self._original, "isatty"):
            try:
                return bool(self._original.isatty())
            except Exception:
                return False
        return False

    def writable(self) -> bool:
        return True

    @property
    def encoding(self) -> str:
        return getattr(self._original, "encoding", None) or "utf-8"

    @property
    def errors(self) -> str:
        return getattr(self._original, "errors", None) or "replace"

    def __getattr__(self, name: str):
        if self._original is not None:
            return getattr(self._original, name)
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")


class ConsoleManager(QObject):
    """
    Thread-safe log capture hub installed at application startup.
    Buffers early boot logs before UI creation and streams live chunks to ConsolePage
    via queued Qt signals.
    """

    # Emits a list of (kind, text) tuples where kind is 'ts', 'stdout', 'stderr', or 'qt'
    chunks_emitted = Signal(list)

    def __init__(self, max_chunks: int = 12000, parent=None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._buffer: deque[tuple[str, str]] = deque(maxlen=max_chunks)
        self._at_line_start = True
        self._installed = False
        self._active = False

        self._orig_stdout = None
        self._orig_stderr = None
        self._prev_qt_handler = None
        self._qt_local = threading.local()

    def install(self):
        """Installs stdout/stderr tee wrappers and Qt's diagnostic message handler."""
        if self._installed:
            return

        self._orig_stdout = sys.stdout
        self._orig_stderr = sys.stderr
        with self._lock:
            self._active = True
        self._installed = True

        sys.stdout = StreamTee("stdout", self._orig_stdout, self)
        sys.stderr = StreamTee("stderr", self._orig_stderr, self)
        self._prev_qt_handler = qInstallMessageHandler(self._qt_message_handler)

    def uninstall(self):
        """Restores original system streams and Qt message handler cleanly on shutdown."""
        if not self._installed:
            return

        with self._lock:
            self._active = False

        qInstallMessageHandler(self._prev_qt_handler)
        self._prev_qt_handler = None

        if isinstance(sys.stdout, StreamTee):
            sys.stdout = self._orig_stdout
        if isinstance(sys.stderr, StreamTee):
            sys.stderr = self._orig_stderr

        self._installed = False

    def _qt_message_handler(self, msg_type, context, message: str):
        """Routes Qt warnings/errors into both the terminal and the in-app Console."""
        if getattr(self._qt_local, "handling", False):
            return

        self._qt_local.handling = True
        try:
            level_map = {
                QtMsgType.QtDebugMsg: ("Qt Debug", "qt"),
                QtMsgType.QtInfoMsg: ("Qt Info", "qt"),
                QtMsgType.QtWarningMsg: ("Qt Warning", "qt"),
                QtMsgType.QtCriticalMsg: ("Qt Critical", "stderr"),
                QtMsgType.QtFatalMsg: ("Qt Fatal", "stderr"),
            }
            level, kind = level_map.get(msg_type, ("Qt", "qt"))
            formatted = f"[{level}] {message}\n"

            if self._prev_qt_handler is not None:
                try:
                    self._prev_qt_handler(msg_type, context, message)
                except Exception:
                    pass
            elif self._orig_stderr is not None:
                try:
                    self._orig_stderr.write(formatted)
                    self._orig_stderr.flush()
                except Exception:
                    pass

            self.record(kind, formatted)
        finally:
            self._qt_local.handling = False

    def record(self, stream_name: str, text: str):
        """Splits incoming text into line-timestamped tokens and broadcasts to listeners."""
        clean_text = _ANSI_ESCAPE_RE.sub("", text)
        normalized = clean_text.replace("\r\n", "\n").replace("\r", "\n")
        parts = normalized.splitlines(keepends=True)

        with self._lock:
            if not self._active:
                return

            emitted: list[tuple[str, str]] = []
            for part in parts:
                ends_with_nl = part.endswith("\n")
                body = part[:-1] if ends_with_nl else part

                if body:
                    if self._at_line_start:
                        ts = datetime.now().strftime("[%H:%M:%S] ")
                        emitted.append(("ts", ts))
                        self._at_line_start = False
                    emitted.append((stream_name, body))

                if ends_with_nl:
                    emitted.append((stream_name, "\n"))
                    self._at_line_start = True

            if emitted:
                self._buffer.extend(emitted)
            should_emit = bool(emitted) and self._active

        if should_emit:
            try:
                self.chunks_emitted.emit(emitted)
            except RuntimeError:
                pass

    def get_snapshot(self) -> list[tuple[str, str]]:
        """Returns a thread-safe copy of all buffered log chunks."""
        with self._lock:
            return list(self._buffer)

    def clear_buffer(self):
        """Clears the in-memory log buffer."""
        with self._lock:
            self._buffer.clear()
            self._at_line_start = True


class ConsolePage(QWidget):
    """In-app diagnostic Console chamber mirroring stdout, stderr, and Qt messages."""

    MAX_LINES = 5000

    def __init__(self, console_manager: ConsoleManager = None, parent=None):
        super().__init__(parent)
        self._console_manager = console_manager
        self._connected = False
        self._auto_scroll = True
        self._programmatic_scroll = False
        self._pending_chunks: list[tuple[str, str]] = []

        self._formats = {
            "ts": self._make_format(theme.SILVER_MUTED),
            "stdout": self._make_format(theme.SILVER_PRIMARY),
            "qt": self._make_format(theme.BRONZE_BRIGHT),
            "stderr": self._make_format(theme.CRIMSON_TEXT),
        }

        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(40)
        self._flush_timer.timeout.connect(self._flush_pending)

        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.setInterval(1500)
        self._copy_reset_timer.timeout.connect(self._reset_copy_button)

        self._build_ui()
        self._attach_manager()

    @staticmethod
    def _make_format(hex_color: str) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(hex_color))
        return fmt

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Banner ---
        banner = QFrame()
        banner.setObjectName("PageBanner")
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(24, 16, 24, 16)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title_lbl = QLabel("Console")
        title_lbl.setObjectName("PageTitle")
        sub_lbl = QLabel(
            "Live background AI engine, indexing, and diagnostic log output."
        )
        sub_lbl.setObjectName("PageSubtitle")
        text_col.addWidget(title_lbl)
        text_col.addWidget(sub_lbl)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.autoscroll_btn = QPushButton("  Auto-Scroll")
        self.autoscroll_btn.setObjectName("RelicToolButton")
        self.autoscroll_btn.setIconSize(QSize(14, 14))
        self.autoscroll_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.autoscroll_btn.setToolTip("Automatically follow new console output")
        self.autoscroll_btn.clicked.connect(self._toggle_auto_scroll)

        self.copy_btn = QPushButton("  Copy All")
        self.copy_btn.setObjectName("RelicToolButton")
        self.copy_btn.setIcon(icons.get_icon("copy", theme.BRONZE_BRIGHT, 14))
        self.copy_btn.setIconSize(QSize(14, 14))
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setToolTip("Copy all captured console output to clipboard")
        self.copy_btn.clicked.connect(self._copy_all)

        self.clear_btn = QPushButton("  Clear")
        self.clear_btn.setObjectName("RelicToolButton")
        self.clear_btn.setIcon(icons.get_icon("trash", theme.BRONZE_BRIGHT, 14))
        self.clear_btn.setIconSize(QSize(14, 14))
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip("Clear console history")
        self.clear_btn.clicked.connect(self._clear_console)

        toolbar.addWidget(self.autoscroll_btn)
        toolbar.addWidget(self.copy_btn)
        toolbar.addWidget(self.clear_btn)

        banner_layout.addLayout(text_col)
        banner_layout.addStretch()
        banner_layout.addLayout(toolbar)
        root_layout.addWidget(banner)

        # --- Main Console Card ---
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(20, 16, 20, 18)

        card = QFrame()
        card.setObjectName("RelicCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 14)
        card_layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.setSpacing(7)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(icons.get_pixmap("terminal", theme.GOLD_PRIMARY, 15))
        icon_lbl.setFixedSize(15, 15)
        section_lbl = QLabel("System Output")
        section_lbl.setObjectName("SectionTitle")

        self.line_count_lbl = QLabel("0 lines")
        self.line_count_lbl.setObjectName("FieldLabel")

        legend_lbl = QLabel(
            f"<span style='color:{theme.SILVER_PRIMARY};'>●</span> stdout &nbsp;&nbsp;"
            f"<span style='color:{theme.BRONZE_BRIGHT};'>●</span> Qt &nbsp;&nbsp;"
            f"<span style='color:{theme.CRIMSON_TEXT};'>●</span> stderr"
        )
        legend_lbl.setStyleSheet("font-size: 11px;")

        header_row.addWidget(icon_lbl)
        header_row.addWidget(section_lbl)
        header_row.addSpacing(10)
        header_row.addWidget(self.line_count_lbl)
        header_row.addStretch()
        header_row.addWidget(legend_lbl)

        self.console_output = QPlainTextEdit()
        self.console_output.setObjectName("ConsoleOutput")
        self.console_output.setReadOnly(True)
        self.console_output.setUndoRedoEnabled(False)
        self.console_output.setMaximumBlockCount(self.MAX_LINES)
        self.console_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.console_output.setPlaceholderText(
            "Background AI engine, indexing, and system logs will appear here..."
        )
        self.console_output.verticalScrollBar().valueChanged.connect(
            self._on_scrollbar_moved
        )

        card_layout.addLayout(header_row)
        card_layout.addWidget(self.console_output, stretch=1)
        body_layout.addWidget(card, stretch=1)
        root_layout.addWidget(body, stretch=1)

        self._update_autoscroll_button()

    def _attach_manager(self):
        if self._console_manager is None:
            return
        snapshot = self._console_manager.get_snapshot()
        self._console_manager.chunks_emitted.connect(self._enqueue_chunks)
        self._connected = True
        if snapshot:
            self._enqueue_chunks(snapshot)
            self._flush_pending()

    def detach(self):
        """Disconnects timers and manager signals safely before widget teardown."""
        self._flush_timer.stop()
        self._copy_reset_timer.stop()
        if self._console_manager is not None and self._connected:
            try:
                self._console_manager.chunks_emitted.disconnect(self._enqueue_chunks)
            except (RuntimeError, TypeError):
                pass
            self._connected = False

    def _enqueue_chunks(self, chunks: list[tuple[str, str]]):
        if not chunks:
            return
        self._pending_chunks.extend(chunks)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush_pending(self):
        if not self._pending_chunks:
            return

        batch = self._pending_chunks
        self._pending_chunks = []

        # Coalesce consecutive tokens with identical formatting to minimize cursor ops
        merged: list[tuple[str, str]] = []
        for kind, text in batch:
            if merged and merged[-1][0] == kind:
                merged[-1] = (kind, merged[-1][1] + text)
            else:
                merged.append((kind, text))

        bar = self.console_output.verticalScrollBar()
        saved_scroll = bar.value()

        self._programmatic_scroll = True
        try:
            doc = self.console_output.document()
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.beginEditBlock()
            try:
                for kind, text in merged:
                    fmt = self._formats.get(kind, self._formats["stdout"])
                    cursor.insertText(text, fmt)
            finally:
                cursor.endEditBlock()

            if self._auto_scroll:
                bar.setValue(bar.maximum())
            else:
                bar.setValue(min(saved_scroll, bar.maximum()))
        finally:
            self._programmatic_scroll = False

        self._update_line_count()

    def _update_line_count(self):
        doc = self.console_output.document()
        if doc.isEmpty():
            count = 0
        else:
            count = doc.blockCount()
            if count > 1 and not doc.lastBlock().text():
                count -= 1
        unit = "line" if count == 1 else "lines"
        self.line_count_lbl.setText(f"{count} {unit}")

    def _on_scrollbar_moved(self, value: int):
        if self._programmatic_scroll:
            return
        bar = self.console_output.verticalScrollBar()
        at_bottom = (bar.maximum() == 0) or (value >= bar.maximum() - 12)
        if at_bottom != self._auto_scroll:
            self._auto_scroll = at_bottom
            self._update_autoscroll_button()

    def _toggle_auto_scroll(self):
        self._auto_scroll = not self._auto_scroll
        self._update_autoscroll_button()
        if self._auto_scroll:
            bar = self.console_output.verticalScrollBar()
            self._programmatic_scroll = True
            try:
                bar.setValue(bar.maximum())
            finally:
                self._programmatic_scroll = False

    def _update_autoscroll_button(self):
        self.autoscroll_btn.setProperty("active", "true" if self._auto_scroll else "false")
        if self._auto_scroll:
            self.autoscroll_btn.setText("  Auto-Scroll: On")
            self.autoscroll_btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
        else:
            self.autoscroll_btn.setText("  Auto-Scroll: Paused")
            self.autoscroll_btn.setIcon(icons.get_icon("close", theme.BRONZE_BRIGHT, 14))
        self.autoscroll_btn.style().unpolish(self.autoscroll_btn)
        self.autoscroll_btn.style().polish(self.autoscroll_btn)

    def _copy_all(self):
        text = self.console_output.toPlainText()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
            self.copy_btn.setText("  Copied")
            self.copy_btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
            self._copy_reset_timer.start()

    def _reset_copy_button(self):
        self.copy_btn.setText("  Copy All")
        self.copy_btn.setIcon(icons.get_icon("copy", theme.BRONZE_BRIGHT, 14))

    def _clear_console(self):
        self._flush_timer.stop()
        self._pending_chunks.clear()
        if self._console_manager is not None:
            self._console_manager.clear_buffer()
        self.console_output.clear()
        self._update_line_count()