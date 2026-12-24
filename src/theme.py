# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

from markdown_it import MarkdownIt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QTextEdit

# ==============================================================================
# RELAIQUARY METALLIC PALETTE
# - SILVER: Structural borders, frames, dividers, and crisp typography
# - COPPER-BRONZE (Saturated Reddish): Functional UI controls (Date, Edit, Settings)
# - GOLD: Primary sacred actions, active chamber highlights, and main titles
# ==============================================================================

# Sanctum Backgrounds (Cool dark obsidian so Silver, Copper-Bronze & Gold pop)
BG_ABYSS = "#0C0D10"         # Deepest obsidian backdrop
BG_SANCTUM = "#121418"       # Sidebar & recessed sanctum background
BG_SURFACE = "#171A20"       # Card & panel surface
BG_ELEVATED = "#1E222A"      # Input fields & elevated controls
BG_HOVER = "#272C36"         # Hover state surface

# Silver (Structural Borders, Dividers & Typography)
SILVER_BRIGHT = "#E4E9F2"    # Polished silver (active text & highlights)
SILVER_PRIMARY = "#C8D0DC"   # Sterling silver (primary body text)
SILVER_PEWTER = "#A0ACBE"    # Mid-tone steel silver (used for map & secondary accents)
SILVER_MUTED = "#868F9E"     # Aged pewter (subtitles, placeholders, labels)
SILVER_BORDER = "#5A6270"    # Crisp metallic silver border for cards & frames
SILVER_SUBTLE = "#363B45"    # Subtle inner silver filigree border

# Copper-Bronze (Saturated Reddish-Copper for UI Functions: Date, Edit, Settings)
BRONZE_BRIGHT = "#E87A5A"    # Bright burnished copper (hover/text)
BRONZE_PRIMARY = "#D24E2B"   # Saturated reddish copper-bronze (controls & map base)
BRONZE_DEEP = "#8F321B"      # Deep copper-bronze (control fill/border)
BRONZE_TINT = "#291510"      # Subtle warm copper-bronze background tint

# Gold (Primary Sacred Actions & Active Highlights)
GOLD_BRIGHT = "#F5E29C"      # Pale champagne gold
GOLD_PRIMARY = "#E5B832"     # Saturated metallic gold
GOLD_BURNISHED = "#9E7B1C"   # Deep antique gold
GOLD_TINT = "#292312"        # Subtle gold background tint

# Status Colors
CRIMSON_RELIC = "#C94A4A"    # Danger / Delete
CRIMSON_BG = "#2D1414"       # Danger button background
CRIMSON_TEXT = "#F29B9B"     # Danger button text/icon


# ==============================================================================
# MARKDOWN -> HTML RENDERER (markdown-it-py)
# Safe (raw HTML disabled), supports GFM tables & strikethrough, and eliminates
# Qt6's built-in QMarkdownTextImporter margin/streaming quirks.
# ==============================================================================
_MD_PARSER = (
    MarkdownIt("commonmark", {"html": False, "breaks": False, "typographer": False})
    .enable(["table", "strikethrough"])
)

MARKDOWN_HTML_CSS = f"""
body {{
    color: {SILVER_PRIMARY};
    font-family: 'Segoe UI', 'Inter', 'Noto Sans', sans-serif;
    font-size: 14px;
    line-height: 145%;
    margin: 0px;
}}
p {{
    margin-top: 0px;
    margin-bottom: 11px;
    line-height: 145%;
}}
h1, h2, h3, h4 {{
    color: {GOLD_PRIMARY};
    font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
    font-weight: bold;
    margin-top: 14px;
    margin-bottom: 6px;
}}
h1 {{ font-size: 20px; }}
h2 {{ font-size: 17px; }}
h3 {{ font-size: 15px; }}
h4 {{ font-size: 14px; color: {GOLD_BRIGHT}; }}
strong, b {{
    color: {GOLD_BRIGHT};
    font-weight: bold;
}}
em, i {{
    color: {SILVER_BRIGHT};
    font-style: italic;
}}
s, del {{
    color: {SILVER_MUTED};
}}
a {{
    color: {GOLD_PRIMARY};
    text-decoration: underline;
}}
ul, ol {{
    margin-top: 0px;
    margin-bottom: 11px;
}}
li {{
    margin-bottom: 4px;
    line-height: 140%;
}}
hr {{
    border: none;
    background-color: {SILVER_SUBTLE};
    height: 1px;
    margin-top: 12px;
    margin-bottom: 12px;
}}
blockquote {{
    color: {SILVER_MUTED};
    background-color: #14171D;
    margin-left: 10px;
    margin-right: 4px;
    margin-top: 6px;
    margin-bottom: 11px;
    padding: 6px 10px;
}}
code {{
    background-color: {BG_ABYSS};
    color: {BRONZE_BRIGHT};
    font-family: 'JetBrains Mono', 'Fira Code', 'Consolas', monospace;
    font-size: 13px;
}}
pre {{
    background-color: {BG_ABYSS};
    color: {BRONZE_BRIGHT};
    font-family: 'JetBrains Mono', 'Fira Code', 'Consolas', monospace;
    font-size: 13px;
    padding: 8px 10px;
    margin-top: 4px;
    margin-bottom: 11px;
}}
table {{
    border-collapse: collapse;
    margin-top: 6px;
    margin-bottom: 12px;
}}
th {{
    background-color: {BG_ELEVATED};
    color: {GOLD_BRIGHT};
    font-weight: bold;
    border: 1px solid {SILVER_SUBTLE};
    padding: 5px 9px;
    text-align: left;
}}
td {{
    border: 1px solid {SILVER_SUBTLE};
    padding: 5px 9px;
}}
"""


def markdown_to_body_html(markdown_text: str) -> str:
    """
    Converts Markdown into a lightweight HTML fragment for QTextDocuments
    that already have MARKDOWN_HTML_CSS installed via setDefaultStyleSheet().
    """
    body_html = _MD_PARSER.render(markdown_text or "")
    return f"<html><body>{body_html}</body></html>"


def markdown_to_html(markdown_text: str) -> str:
    """Converts Markdown text into a standalone styled HTML document."""
    body_html = _MD_PARSER.render(markdown_text or "")
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{MARKDOWN_HTML_CSS}</style></head>"
        f"<body>{body_html}</body></html>"
    )


def style_markdown_editor(text_edit: QTextEdit):
    """Applies Reliquary metallic typography rules and margins once per document."""
    doc = text_edit.document()
    if doc.defaultStyleSheet() != MARKDOWN_HTML_CSS:
        doc.setDefaultStyleSheet(MARKDOWN_HTML_CSS)
    if doc.documentMargin() != 14:
        doc.setDocumentMargin(14)


def render_markdown(text_edit: QTextEdit, markdown_text: str):
    """Renders Markdown cleanly into a QTextBrowser / QTextEdit via markdown-it-py."""
    style_markdown_editor(text_edit)
    if not markdown_text:
        text_edit.clear()
        return
    text_edit.setHtml(markdown_to_body_html(markdown_text))


# ==============================================================================
# GLOBAL APPLICATION STYLESHEET (QSS)
# ==============================================================================
def get_stylesheet() -> str:
    return f"""
    /* --- Base Window & Widgets --- */
    QMainWindow, QDialog {{
        background-color: {BG_ABYSS};
        color: {SILVER_PRIMARY};
    }}
    QWidget {{
        color: {SILVER_PRIMARY};
        font-family: 'Segoe UI', 'Inter', 'Noto Sans', sans-serif;
        font-size: 13px;
        selection-background-color: {BRONZE_PRIMARY};
        selection-color: {SILVER_BRIGHT};
    }}

    /* --- Ornate Sidebar (Silver-Framed) --- */
    QFrame#Sidebar {{
        background-color: {BG_SANCTUM};
        border-right: 1px solid {SILVER_BORDER};
    }}
    QFrame#SidebarHeader {{
        background-color: {BG_SURFACE};
        border: 1px solid {SILVER_BORDER};
        border-radius: 8px;
    }}
    QLabel#AppTitle {{
        color: {GOLD_PRIMARY};
        font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
        font-size: 19px;
        font-weight: bold;
        letter-spacing: 0.6px;
    }}
    QLabel#AppSubtitle {{
        color: {SILVER_MUTED};
        font-size: 10px;
        font-weight: bold;
        letter-spacing: 1.5px;
    }}
    QFrame#StatusBox {{
        background-color: {BG_SURFACE};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
    }}
    QLabel#StatusTitle {{
        color: {BRONZE_BRIGHT};
        font-size: 10px;
        font-weight: bold;
        letter-spacing: 1px;
    }}
    QLabel#StatusValue {{
        color: {SILVER_PRIMARY};
        font-size: 11px;
    }}

    /* --- Sidebar Navigation Buttons --- */
    QPushButton#NavButton {{
        background-color: transparent;
        color: {SILVER_MUTED};
        border: 1px solid transparent;
        border-left: 3px solid transparent;
        border-radius: 5px;
        padding: 10px 14px;
        text-align: left;
        font-size: 14px;
        font-weight: 600;
    }}
    QPushButton#NavButton:hover {{
        background-color: {BG_ELEVATED};
        color: {SILVER_BRIGHT};
        border-left: 3px solid {BRONZE_PRIMARY};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {GOLD_TINT};
        color: {GOLD_BRIGHT};
        border: 1px solid {SILVER_BORDER};
        border-left: 4px solid {GOLD_PRIMARY};
        font-weight: bold;
    }}

    /* --- Reliquary Cards & Containers (Silver Borders) --- */
    QFrame#RelicCard {{
        background-color: {BG_SURFACE};
        border: 1px solid {SILVER_BORDER};
        border-radius: 8px;
    }}
    QFrame#RelicSubCard {{
        background-color: {BG_SANCTUM};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
    }}
    QFrame#PageBanner {{
        background-color: {BG_SURFACE};
        border-bottom: 1px solid {SILVER_BORDER};
    }}
    QFrame#MetallicDivider {{
        background-color: {SILVER_SUBTLE};
        max-height: 1px;
        min-height: 1px;
    }}

    /* --- Typography & Headers --- */
    QLabel#PageTitle {{
        color: {GOLD_PRIMARY};
        font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
        font-size: 20px;
        font-weight: bold;
        letter-spacing: 1px;
    }}
    QLabel#PageSubtitle {{
        color: {SILVER_MUTED};
        font-size: 12px;
    }}
    QLabel#SectionTitle {{
        color: {GOLD_BRIGHT};
        font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
        font-size: 15px;
        font-weight: bold;
        letter-spacing: 0.5px;
    }}
    QLabel#BronzeSectionTitle {{
        color: {BRONZE_BRIGHT};
        font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
        font-size: 15px;
        font-weight: bold;
        letter-spacing: 0.5px;
    }}
    QLabel#FieldLabel {{
        color: {SILVER_MUTED};
        font-size: 11px;
        font-weight: bold;
        letter-spacing: 0.6px;
    }}
    /* Non-button engraved status text for Inscribe mode */
    QLabel#InscriptionStatus {{
        background-color: transparent;
        border: none;
        color: {BRONZE_BRIGHT};
        font-family: 'Georgia', 'Garamond', 'Noto Serif', serif;
        font-size: 13px;
        font-style: italic;
        font-weight: bold;
        letter-spacing: 0.8px;
        padding: 0px;
    }}

    /* --- Functional UI Buttons (Copper-Bronze) --- */
    QPushButton {{
        background-color: {BRONZE_TINT};
        color: {BRONZE_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        border-radius: 6px;
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {BRONZE_DEEP};
        border: 1px solid {BRONZE_BRIGHT};
        color: {SILVER_BRIGHT};
    }}
    QPushButton:pressed {{
        background-color: {BG_ABYSS};
    }}
    QPushButton:disabled {{
        background-color: {BG_SANCTUM};
        color: {SILVER_SUBTLE};
        border: 1px solid {SILVER_SUBTLE};
    }}

    /* Primary Action Button (Dark Burnished Gold — matches obsidian sanctum UI) */
    QPushButton#GoldButton {{
        background-color: {GOLD_TINT};
        color: {GOLD_BRIGHT};
        border: 1px solid {GOLD_PRIMARY};
        border-radius: 6px;
        padding: 8px 18px;
        font-size: 13px;
        font-weight: bold;
    }}
    QPushButton#GoldButton:hover {{
        background-color: #3D3114;
        border: 1px solid {GOLD_BRIGHT};
        color: #FFF7D6;
    }}
    QPushButton#GoldButton:pressed {{
        background-color: #1F190A;
        border: 1px solid {GOLD_BURNISHED};
    }}
    QPushButton#GoldButton:disabled {{
        background-color: {BG_SANCTUM};
        color: {SILVER_MUTED};
        border: 1px solid {SILVER_SUBTLE};
    }}

    /* Copper-Bronze Functional Tool Button (Edit, Browse, Sync, Distill, Reset) */
    QPushButton#RelicToolButton {{
        background-color: {BRONZE_TINT};
        color: {BRONZE_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        border-radius: 5px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#RelicToolButton:hover {{
        background-color: {BRONZE_PRIMARY};
        color: {SILVER_BRIGHT};
        border: 1px solid {BRONZE_BRIGHT};
    }}
    QPushButton#RelicToolButton[active="true"] {{
        background-color: {GOLD_TINT};
        color: {GOLD_BRIGHT};
        border: 1px solid {GOLD_PRIMARY};
    }}
    QPushButton#RelicToolButton[active="true"]:hover {{
        background-color: #3D3114;
        color: #FFF7D6;
        border: 1px solid {GOLD_BRIGHT};
    }}

    /* Divination Horizon Enable/Disable Toggle in Settings */
    QPushButton#HorizonToggle {{
        background-color: {BG_SANCTUM};
        color: {SILVER_MUTED};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 5px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
        text-align: left;
    }}
    QPushButton#HorizonToggle:hover {{
        background-color: {BG_ELEVATED};
        color: {SILVER_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
    }}
    QPushButton#HorizonToggle[active="true"] {{
        background-color: {GOLD_TINT};
        color: {GOLD_BRIGHT};
        border: 1px solid {GOLD_PRIMARY};
    }}
    QPushButton#HorizonToggle[active="true"]:hover {{
        background-color: #3D3114;
        color: #FFF7D6;
        border: 1px solid {GOLD_BRIGHT};
    }}

    /* Horizon Tab / Pill Buttons */
    QPushButton#HorizonTab {{
        background-color: {BG_SANCTUM};
        color: {SILVER_MUTED};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 5px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton#HorizonTab:hover {{
        color: {BRONZE_BRIGHT};
        border-color: {BRONZE_PRIMARY};
    }}
    QPushButton#HorizonTab[active="true"] {{
        background-color: {BRONZE_TINT};
        color: {BRONZE_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        font-weight: bold;
    }}

    /* Danger / Delete Button */
    QPushButton#DangerButton {{
        background-color: {CRIMSON_BG};
        color: {CRIMSON_TEXT};
        border: 1px solid #7A3030;
        border-radius: 6px;
        padding: 7px 14px;
        font-weight: bold;
    }}
    QPushButton#DangerButton:hover {{
        background-color: {CRIMSON_RELIC};
        color: #FFFFFF;
        border: 1px solid #FF8080;
    }}

    /* --- Text Inputs & Editors (Silver Borders, Copper-Bronze Interactive Controls) --- */
    QLineEdit, QTextEdit, QTextBrowser, QPlainTextEdit {{
        background-color: {BG_ELEVATED};
        color: {SILVER_BRIGHT};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
        padding: 6px 10px;
    }}
    QLineEdit:focus, QTextEdit:focus, QTextBrowser:focus, QPlainTextEdit:focus {{
        border: 1px solid {SILVER_BORDER};
        background-color: #232832;
    }}

    /* Copper-Bronze Styled Functional Controls (Relic Date, SpinBoxes, ComboBoxes) */
    QDateEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {BRONZE_TINT};
        color: {BRONZE_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        border-radius: 6px;
        padding: 6px 10px;
        font-weight: 600;
    }}
    QDateEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{
        border: 1px solid {BRONZE_BRIGHT};
        color: {SILVER_BRIGHT};
    }}
    QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border: 1px solid {GOLD_PRIMARY};
        background-color: #361C15;
        color: {SILVER_BRIGHT};
    }}
    QLineEdit:disabled, QDateEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
        background-color: {BG_SANCTUM};
        color: {SILVER_MUTED};
        border: 1px solid {SILVER_SUBTLE};
    }}

    /* Relic Date Picker Button & Calendar Popup */
    QPushButton#RelicDateButton {{
        background-color: {BRONZE_TINT};
        color: {BRONZE_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        border-radius: 6px;
        padding: 6px 12px;
        font-weight: 600;
        text-align: left;
    }}
    QPushButton#RelicDateButton:hover {{
        background-color: #361C15;
        border: 1px solid {BRONZE_BRIGHT};
        color: {SILVER_BRIGHT};
    }}
    QPushButton#RelicDateButton:disabled {{
        background-color: {BG_SANCTUM};
        color: {SILVER_MUTED};
        border: 1px solid {SILVER_SUBTLE};
    }}
    QMenu#CalendarPopupMenu {{
        background-color: {BG_SURFACE};
        border: 1px solid {SILVER_BORDER};
        border-radius: 6px;
        padding: 4px;
    }}

    QPushButton#CalendarNavButton {{
        background-color: {BRONZE_TINT};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 5px;
        padding: 0px;
    }}
    QPushButton#CalendarNavButton:hover {{
        background-color: {BRONZE_DEEP};
        border: 1px solid {BRONZE_BRIGHT};
    }}
    QLabel#CalendarMonthLabel {{
        color: {GOLD_BRIGHT};
        font-weight: bold;
        font-size: 13px;
    }}
    QLabel#CalendarYearLabel {{
        color: {SILVER_BRIGHT};
        font-weight: bold;
        font-size: 13px;
    }}
    QCalendarWidget QWidget {{
        background-color: {BG_SURFACE};
        color: {SILVER_PRIMARY};
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        background-color: {BG_ABYSS};
        color: {SILVER_PRIMARY};
        selection-background-color: {BRONZE_PRIMARY};
        selection-color: {SILVER_BRIGHT};
        outline: none;
    }}
    QCalendarWidget QAbstractItemView:disabled {{
        color: {SILVER_BORDER};
    }}

    QTextEdit#ManuscriptEditor {{
        background-color: #101216;
        color: {SILVER_BRIGHT};
        border: 1px solid {SILVER_BORDER};
        border-radius: 8px;
        padding: 14px;
        font-size: 15px;
    }}
    QTextEdit#ManuscriptEditor:focus {{
        border: 1px solid {GOLD_PRIMARY};
    }}
    QTextEdit#RelicDisplay, QTextBrowser#RelicDisplay {{
        background-color: #101216;
        color: {SILVER_PRIMARY};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
        padding: 6px;
    }}
    QPlainTextEdit#ConsoleOutput {{
        background-color: #0B0C0F;
        color: {SILVER_PRIMARY};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
        padding: 10px 12px;
        font-family: 'JetBrains Mono', 'Fira Code', 'Cascadia Mono', 'Consolas', monospace;
        font-size: 12px;
    }}
    QPlainTextEdit#ConsoleOutput:focus {{
        border: 1px solid {SILVER_BORDER};
        background-color: #0B0C0F;
    }}

    /* --- ComboBox Dropdowns --- */
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {BG_SURFACE};
        color: {SILVER_BRIGHT};
        border: 1px solid {BRONZE_PRIMARY};
        selection-background-color: {BRONZE_DEEP};
        selection-color: {SILVER_BRIGHT};
        outline: none;
    }}

    /* --- Archive List Widget (Silver Borders, Copper-Bronze Selection) --- */
    QListWidget {{
        background-color: #101216;
        color: {SILVER_PRIMARY};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 6px;
        padding: 4px;
        outline: none;
    }}
    QListWidget::item {{
        background-color: {BG_SURFACE};
        border: 1px solid {SILVER_SUBTLE};
        border-radius: 5px;
        padding: 9px 10px;
        margin: 3px 2px;
    }}
    QListWidget::item:hover {{
        background-color: {BG_ELEVATED};
        border: 1px solid {SILVER_BORDER};
        color: {SILVER_BRIGHT};
    }}
    QListWidget::item:selected {{
        background-color: {BRONZE_TINT};
        border: 1px solid {BRONZE_PRIMARY};
        color: {BRONZE_BRIGHT};
    }}

    /* --- Splitters (Silver Filigree) --- */
    QSplitter::handle {{
        background-color: {SILVER_SUBTLE};
    }}
    QSplitter::handle:hover {{
        background-color: {BRONZE_PRIMARY};
    }}
    QSplitter::handle:horizontal {{
        width: 3px;
        margin: 0px 3px;
    }}
    QSplitter::handle:vertical {{
        height: 3px;
        margin: 3px 0px;
    }}

    /* --- Scroll Areas & ScrollBars (Silver) --- */
    QScrollArea {{
        background-color: transparent;
        border: none;
    }}
    QScrollBar:vertical {{
        background: {BG_SANCTUM};
        width: 10px;
        margin: 2px;
        border-radius: 5px;
    }}
    QScrollBar::handle:vertical {{
        background: {SILVER_SUBTLE};
        min-height: 24px;
        border-radius: 5px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {SILVER_BORDER};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: {BG_SANCTUM};
        height: 10px;
        margin: 2px;
        border-radius: 5px;
    }}
    QScrollBar::handle:horizontal {{
        background: {SILVER_SUBTLE};
        min-width: 24px;
        border-radius: 5px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {SILVER_BORDER};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    /* --- ToolTips & MessageBoxes --- */
    QToolTip {{
        background-color: {BG_SURFACE};
        color: {SILVER_BRIGHT};
        border: 1px solid {SILVER_BORDER};
        padding: 5px 8px;
        border-radius: 4px;
    }}
    QMessageBox {{
        background-color: {BG_SURFACE};
    }}
    """


def apply_theme(app: QApplication):
    """Applies the Reliquary dark metallic palette and global QSS to the QApplication."""
    app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_ABYSS))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(SILVER_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(BG_ELEVATED))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(BG_SURFACE))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(BG_SURFACE))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(SILVER_BRIGHT))
    palette.setColor(QPalette.ColorRole.Text, QColor(SILVER_BRIGHT))
    palette.setColor(QPalette.ColorRole.Button, QColor(BRONZE_TINT))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(BRONZE_BRIGHT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(GOLD_BRIGHT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(BRONZE_PRIMARY))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(SILVER_BRIGHT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(SILVER_MUTED))

    app.setPalette(palette)
    app.setStyleSheet(get_stylesheet())