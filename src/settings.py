# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import config
import icons
import notices
import prompts
import theme

# Model formatting presets
PRESETS = {
    "Gemma (<start_of_turn>)": {
        "user_prefix": "<start_of_turn>user\\n",
        "user_suffix": "<end_of_turn>",
        "model_prefix": "<start_of_turn>model\\n",
        "stop_tokens": "<start_of_turn>, <end_of_turn>, <eos>",
    },
    "Qwen / ChatML (<|im_start|>)": {
        "user_prefix": "<|im_start|>user\\n",
        "user_suffix": "<|im_end|>",
        "model_prefix": "<|im_start|>assistant\\n",
        "stop_tokens": "<|im_start|>, <|im_end|>, <|endoftext|>",
    },
    "Llama 3 (<|start_header_id|>)": {
        "user_prefix": "<|start_header_id|>user<|end_header_id|>\\n\\n",
        "user_suffix": "<|eot_id|>",
        "model_prefix": "<|start_header_id|>assistant<|end_header_id|>\\n\\n",
        "stop_tokens": "<|eot_id|>, <|end_of_text|>",
    },
}

class _IgnoreWheelEventFilter(QObject):
    """Prevents accidental mouse-wheel changes on closed dropdowns and spinboxes inside scroll areas."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)

class SettingsPage(QWidget):
    """
    Application Settings page widget.
    Emits `settings_saved(chosen_vault_dir, new_config_dict)` when configuration changes
    are saved so the main window can safely confirm vault switches, stop the AI Engine,
    preserve UI layout settings, persist config, and spin up the updated engine.
    """
    settings_saved = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._models_found = False
        self._loaded_presets: dict[str, dict] = {}
        self._saved_snapshot: tuple[str, dict] | None = None
        self._build_ui()

    def _create_context_spinbox(self, default_value: int) -> QSpinBox:
        """Creates a standardized spinbox for token context length settings."""
        spin = QSpinBox()
        spin.setRange(1024, 131072)
        spin.setSingleStep(1024)
        spin.setValue(default_value)
        spin.setFixedWidth(140)
        spin.valueChanged.connect(self._update_effective_context_label)
        return spin

    def _create_horizon_toggle(self, initial_enabled: bool, spin: QSpinBox) -> QPushButton:
        """Creates a checkable Enabled/Disabled toggle paired with a context spinbox."""
        btn = QPushButton()
        btn.setObjectName("HorizonToggle")
        btn.setCheckable(True)
        btn.setChecked(initial_enabled)
        btn.setIconSize(QSize(14, 14))
        btn.setFixedWidth(112)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.toggled.connect(
            lambda _checked, b=btn, s=spin: self._apply_horizon_toggle_visuals(b, s)
        )
        return btn

    def _create_horizon_row(
        self, toggle_btn: QPushButton, spin: QSpinBox, unit_text: str = "max tokens"
    ) -> QWidget:
        """Packs an enable toggle and its paired context spinbox into a single form row."""
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)

        unit_lbl = QLabel(unit_text)
        unit_lbl.setObjectName("PageSubtitle")

        row.addWidget(toggle_btn)
        row.addWidget(spin)
        row.addWidget(unit_lbl)
        row.addStretch()
        return container

    def _create_folder_picker_row(self, line_edit: QLineEdit, browse_callback) -> QWidget:
        """Creates a horizontal row with a path input and a 'Browse...' button."""
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        browse_btn = QPushButton("  Browse...")
        browse_btn.setObjectName("RelicToolButton")
        browse_btn.setIcon(icons.get_icon("folder", theme.BRONZE_BRIGHT, 14))
        browse_btn.setIconSize(QSize(14, 14))
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.setFixedWidth(115)
        browse_btn.clicked.connect(browse_callback)

        row.addWidget(line_edit, stretch=1)
        row.addWidget(browse_btn)
        return container

    def _create_section_card(self, title: str, subtitle: str) -> tuple[QFrame, QVBoxLayout]:
        """Creates a Silver-framed Reliquary section card with a Copper-Bronze header."""
        card = QFrame()
        card.setObjectName("RelicCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 16, 20, 18)
        card_layout.setSpacing(12)

        header_col = QVBoxLayout()
        header_col.setSpacing(2)
        title_lbl = QLabel(title)
        title_lbl.setObjectName("BronzeSectionTitle")
        sub_lbl = QLabel(subtitle)
        sub_lbl.setObjectName("PageSubtitle")
        header_col.addWidget(title_lbl)
        header_col.addWidget(sub_lbl)

        divider = QFrame()
        divider.setObjectName("MetallicDivider")

        card_layout.addLayout(header_col)
        card_layout.addWidget(divider)
        return card, card_layout

    def _build_ui(self):
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)

        # --- Top Banner ---
        banner = QFrame()
        banner.setObjectName("PageBanner")
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(24, 16, 24, 16)

        banner_col = QVBoxLayout()
        banner_col.setSpacing(2)
        title_lbl = QLabel("Sanctum Forge & Configuration")
        title_lbl.setObjectName("PageTitle")
        sub_lbl = QLabel(
            "Configure Vault directories, inference models, divination horizons, prompt presets, and delimiters."
        )
        sub_lbl.setObjectName("PageSubtitle")
        banner_col.addWidget(title_lbl)
        banner_col.addWidget(sub_lbl)
        banner_layout.addLayout(banner_col)
        banner_layout.addStretch()
        page_layout.addWidget(banner)

        # --- Scrollable Cards Area ---
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(18)

        # ==========================================
        # CARD 1: STORAGE & VAULT PATHS
        # ==========================================
        storage_card, storage_layout = self._create_section_card(
            "I. Vault & Model Directories",
            "External storage directories for your plaintext entries, prompt presets, SQLite vector database, and GGUF weights.",
        )
        storage_form = QFormLayout()
        storage_form.setVerticalSpacing(12)
        storage_form.setHorizontalSpacing(20)

        self.vault_dir_input = QLineEdit()
        self.vault_dir_input.setText(config.get_vault_dir())
        self.vault_dir_input.setPlaceholderText(config.DEFAULT_VAULT_DIR)
        self.vault_dir_input.editingFinished.connect(self._on_vault_dir_edited)
        storage_form.addRow(
            "Vault Location (entries/, prompts/, .db, config.json):",
            self._create_folder_picker_row(self.vault_dir_input, self._browse_vault_dir),
        )

        self.models_dir_input = QLineEdit()
        self.models_dir_input.setText(config.get_models_dir())
        self.models_dir_input.setPlaceholderText(config.get_default_models_dir())
        self.models_dir_input.editingFinished.connect(self.refresh_models)
        storage_form.addRow(
            "Models Folder (.gguf):",
            self._create_folder_picker_row(self.models_dir_input, self._browse_models_dir),
        )

        storage_layout.addLayout(storage_form)
        layout.addWidget(storage_card)

        # ==========================================
        # CARD 2: CORE DATA, MODELS & TEMPERATURES
        # ==========================================
        engine_card, engine_layout = self._create_section_card(
            "II. Models & Inference Engine",
            "Select your embedding and chat models, backend mode, retrieval depth, and generation creativity.",
        )
        engine_form = QFormLayout()
        engine_form.setVerticalSpacing(12)
        engine_form.setHorizontalSpacing(20)

        self.query_limit_spin = QSpinBox()
        self.query_limit_spin.setRange(1, 50)
        self.query_limit_spin.setValue(config.settings["DB_QUERY_LIMIT"])
        self.query_limit_spin.setFixedWidth(140)
        engine_form.addRow("Vault Search Limit (Context chunks):", self.query_limit_spin)

        self.embed_combo = QComboBox()
        engine_form.addRow("Embedding Model:", self.embed_combo)

        self.backend_combo = QComboBox()
        self.backend_combo.addItems(["local", "server"])
        self.backend_combo.setCurrentText(config.settings.get("CHAT_BACKEND", "local"))
        self.backend_combo.currentTextChanged.connect(self.toggle_backend_inputs)
        engine_form.addRow("Chat Backend:", self.backend_combo)

        self.chat_combo = QComboBox()
        engine_form.addRow("Internal Chat Model:", self.chat_combo)

        self.server_url_input = QLineEdit()
        self.server_url_input.setText(config.settings.get("SERVER_URL", ""))
        self.server_url_input.setPlaceholderText("e.g., http://127.0.0.1:8080")
        engine_form.addRow("Server URL:", self.server_url_input)

        self.server_cmd_input = QLineEdit()
        self.server_cmd_input.setText(config.settings.get("SERVER_LAUNCH_CMD", ""))
        self.server_cmd_input.setPlaceholderText("Optional: Command to start the server if offline")
        engine_form.addRow("Server Launch Command:", self.server_cmd_input)

        self.chat_temp_spin = QDoubleSpinBox()
        self.chat_temp_spin.setRange(0.0, 2.0)
        self.chat_temp_spin.setSingleStep(0.1)
        self.chat_temp_spin.setValue(config.settings.get("CHAT_TEMPERATURE", 0.6))
        self.chat_temp_spin.setFixedWidth(140)
        engine_form.addRow("Chat Temperature (Creativity):", self.chat_temp_spin)

        self.insight_temp_spin = QDoubleSpinBox()
        self.insight_temp_spin.setRange(0.0, 2.0)
        self.insight_temp_spin.setSingleStep(0.1)
        self.insight_temp_spin.setValue(config.settings.get("INSIGHT_TEMPERATURE", 0.7))
        self.insight_temp_spin.setFixedWidth(140)
        engine_form.addRow("Insight Temperature (Creativity):", self.insight_temp_spin)

        engine_layout.addLayout(engine_form)
        layout.addWidget(engine_card)

        # ==========================================
        # CARD 3: DIVINATION HORIZONS & CONTEXT BUDGETS
        # ==========================================
        ctx_card, ctx_layout = self._create_section_card(
            "III. Divination Horizons & Context Budgets",
            "Toggle individual divination horizons on or off and set token context budgets (prompt + response). Disabling larger horizons reduces local VRAM usage.",
        )
        ctx_form = QFormLayout()
        ctx_form.setVerticalSpacing(12)
        ctx_form.setHorizontalSpacing(20)

        self.entry_ctx_spin = self._create_context_spinbox(
            config.settings.get("ENTRY_MAX_CONTEXT", 8192)
        )
        self.entry_enable_btn = self._create_horizon_toggle(
            config.is_insight_enabled("entry"), self.entry_ctx_spin
        )
        ctx_form.addRow(
            "Latest Relic (Single Entry):",
            self._create_horizon_row(self.entry_enable_btn, self.entry_ctx_spin),
        )

        self.weekly_ctx_spin = self._create_context_spinbox(
            config.settings.get("WEEKLY_MAX_CONTEXT", 16384)
        )
        self.weekly_enable_btn = self._create_horizon_toggle(
            config.is_insight_enabled("weekly"), self.weekly_ctx_spin
        )
        ctx_form.addRow(
            "Weekly Arc (Past 7 Days):",
            self._create_horizon_row(self.weekly_enable_btn, self.weekly_ctx_spin),
        )

        self.monthly_ctx_spin = self._create_context_spinbox(
            config.settings.get("MONTHLY_MAX_CONTEXT", 32768)
        )
        self.monthly_enable_btn = self._create_horizon_toggle(
            config.is_insight_enabled("monthly"), self.monthly_ctx_spin
        )
        ctx_form.addRow(
            "Monthly Synthesis (Past 30 Days):",
            self._create_horizon_row(self.monthly_enable_btn, self.monthly_ctx_spin),
        )

        self.chat_ctx_spin = self._create_context_spinbox(
            config.settings.get("CHAT_MAX_CONTEXT", 8192)
        )
        chat_row_container = QWidget()
        chat_row = QHBoxLayout(chat_row_container)
        chat_row.setContentsMargins(0, 0, 0, 0)
        chat_row.setSpacing(10)
        chat_unit_lbl = QLabel("max tokens  (Oracle Chat is always available)")
        chat_unit_lbl.setObjectName("PageSubtitle")
        chat_row.addWidget(self.chat_ctx_spin)
        chat_row.addWidget(chat_unit_lbl)
        chat_row.addStretch()
        ctx_form.addRow("Oracle Chat (Vault RAG):", chat_row_container)

        self._horizon_toggle_pairs = [
            (self.entry_enable_btn, self.entry_ctx_spin),
            (self.weekly_enable_btn, self.weekly_ctx_spin),
            (self.monthly_enable_btn, self.monthly_ctx_spin),
        ]

        ctx_layout.addLayout(ctx_form)

        self.effective_ctx_label = QLabel()
        self.effective_ctx_label.setObjectName("PageSubtitle")
        self.effective_ctx_label.setWordWrap(True)
        ctx_layout.addWidget(self.effective_ctx_label)
        layout.addWidget(ctx_card)

        # ==========================================
        # CARD 4: DIVINATION & ORACLE PROMPT PRESETS
        # ==========================================
        persona_card, persona_layout = self._create_section_card(
            "IV. Divination & Oracle Prompt Presets",
            "Select the interpretive voice loaded from Markdown files in your Vault's prompts/ folder. Drop in custom .md files to create or share your own presets.",
        )
        persona_form = QFormLayout()
        persona_form.setVerticalSpacing(12)
        persona_form.setHorizontalSpacing(20)

        self.prompt_preset_combo = QComboBox()
        self.prompt_preset_combo.currentIndexChanged.connect(self._on_prompt_preset_changed)
        persona_form.addRow("Active Prompt Preset:", self.prompt_preset_combo)
        persona_layout.addLayout(persona_form)

        desc_box = QFrame()
        desc_box.setObjectName("RelicSubCard")
        desc_box_layout = QVBoxLayout(desc_box)
        desc_box_layout.setContentsMargins(12, 9, 12, 9)
        desc_box_layout.setSpacing(3)

        self.preset_meta_label = QLabel()
        self.preset_meta_label.setObjectName("FieldLabel")
        self.preset_desc_label = QLabel()
        self.preset_desc_label.setObjectName("StatusValue")
        self.preset_desc_label.setWordWrap(True)
        desc_box_layout.addWidget(self.preset_meta_label)
        desc_box_layout.addWidget(self.preset_desc_label)
        persona_layout.addWidget(desc_box)

        preset_btn_row = QHBoxLayout()
        preset_btn_row.setSpacing(8)

        self.open_prompts_btn = QPushButton("  Open Prompts Folder")
        self.open_prompts_btn.setObjectName("RelicToolButton")
        self.open_prompts_btn.setIcon(icons.get_icon("folder", theme.BRONZE_BRIGHT, 14))
        self.open_prompts_btn.setIconSize(QSize(14, 14))
        self.open_prompts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_prompts_btn.clicked.connect(self._open_prompts_folder)

        self.reload_presets_btn = QPushButton("  Reload Presets")
        self.reload_presets_btn.setObjectName("RelicToolButton")
        self.reload_presets_btn.setIcon(icons.get_icon("refresh", theme.BRONZE_BRIGHT, 14))
        self.reload_presets_btn.setIconSize(QSize(14, 14))
        self.reload_presets_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_presets_btn.clicked.connect(self._reload_prompt_presets_clicked)

        self.restore_presets_btn = QPushButton("  Restore Default Presets")
        self.restore_presets_btn.setObjectName("RelicToolButton")
        self.restore_presets_btn.setIcon(icons.get_icon("undo", theme.BRONZE_BRIGHT, 14))
        self.restore_presets_btn.setIconSize(QSize(14, 14))
        self.restore_presets_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_presets_btn.clicked.connect(self._restore_default_presets)

        preset_btn_row.addWidget(self.open_prompts_btn)
        preset_btn_row.addWidget(self.reload_presets_btn)
        preset_btn_row.addWidget(self.restore_presets_btn)
        preset_btn_row.addStretch()
        persona_layout.addLayout(preset_btn_row)

        layout.addWidget(persona_card)

        # ==========================================
        # CARD 5: MODEL PROMPT & TURN FORMATTING
        # ==========================================
        prompt_card, prompt_layout = self._create_section_card(
            "V. Model Turn Formatting & Delimiters",
            "Configure turn delimiters and stop tokens to match your active instruction-tuned model family.",
        )
        prompt_form = QFormLayout()
        prompt_form.setVerticalSpacing(12)
        prompt_form.setHorizontalSpacing(20)

        self.preset_combo = QComboBox()
        self.preset_combo.addItems(["Custom"] + list(PRESETS.keys()))
        self.preset_combo.currentTextChanged.connect(self._on_preset_selected)
        prompt_form.addRow("Format Preset:", self.preset_combo)

        self.user_prefix_input = QLineEdit()
        self.user_prefix_input.setText(
            config.settings.get("USER_TURN_PREFIX", "<start_of_turn>user\\n").replace("\n", "\\n")
        )
        prompt_form.addRow("User Turn Prefix:", self.user_prefix_input)

        self.user_suffix_input = QLineEdit()
        self.user_suffix_input.setText(
            config.settings.get("USER_TURN_SUFFIX", "<end_of_turn>").replace("\n", "\\n")
        )
        prompt_form.addRow("User Turn Suffix:", self.user_suffix_input)

        self.model_prefix_input = QLineEdit()
        self.model_prefix_input.setText(
            config.settings.get("MODEL_TURN_PREFIX", "<start_of_turn>model\\n").replace("\n", "\\n")
        )
        prompt_form.addRow("Model Turn Prefix:", self.model_prefix_input)

        self.stop_tokens_input = QLineEdit()
        stop_tokens_list = config.settings.get(
            "STOP_TOKENS", ["<start_of_turn>", "<end_of_turn>", "<eos>"]
        )
        self.stop_tokens_input.setText(", ".join(stop_tokens_list))
        self.stop_tokens_input.setPlaceholderText(
            "Comma-separated (e.g. <start_of_turn>, <end_of_turn>, <eos>)"
        )
        prompt_form.addRow("Stop Tokens:", self.stop_tokens_input)

        prompt_layout.addLayout(prompt_form)
        layout.addWidget(prompt_card)

        # ==========================================
        # CARD 6: OUTPUT SANITIZATION REGEXES
        # ==========================================
        regex_card, regex_layout = self._create_section_card(
            "VI. Output Sanitization",
            "Regex patterns stripped from AI outputs. Supports (?s) for multi-line reasoning blocks (<think>...</think>).",
        )

        self.regex_edit = QPlainTextEdit()
        self.regex_edit.setMinimumHeight(140)
        current_regexes = config.settings.get("CLEANING_REGEXES", config.DEFAULT_CLEANING_REGEXES)
        self.regex_edit.setPlainText("\n".join(current_regexes))
        regex_layout.addWidget(self.regex_edit)

        regex_btn_layout = QHBoxLayout()
        reset_regex_btn = QPushButton("  Reset Regexes to Defaults")
        reset_regex_btn.setObjectName("RelicToolButton")
        reset_regex_btn.setIcon(icons.get_icon("undo", theme.BRONZE_BRIGHT, 14))
        reset_regex_btn.setIconSize(QSize(14, 14))
        reset_regex_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_regex_btn.clicked.connect(self._reset_regexes_to_defaults)
        regex_btn_layout.addWidget(reset_regex_btn)
        regex_btn_layout.addStretch()
        regex_layout.addLayout(regex_btn_layout)

        layout.addWidget(regex_card)

        # ==========================================
        # CARD 7: STARTUP & UPDATE NOTICES
        # ==========================================
        notices_card, notices_layout = self._create_section_card(
            "VII. Startup & Update Notices",
            "Control first-launch and post-update release note popups on this machine (saved automatically without restarting the AI Engine).",
        )
        notices_form = QFormLayout()
        notices_form.setVerticalSpacing(12)
        notices_form.setHorizontalSpacing(20)

        notices_row_widget = QWidget()
        notices_row = QHBoxLayout(notices_row_widget)
        notices_row.setContentsMargins(0, 0, 0, 0)
        notices_row.setSpacing(10)

        self.startup_notices_btn = QPushButton()
        self.startup_notices_btn.setObjectName("HorizonToggle")
        self.startup_notices_btn.setCheckable(True)
        self.startup_notices_btn.setIconSize(QSize(14, 14))
        self.startup_notices_btn.setFixedWidth(112)
        self.startup_notices_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.startup_notices_btn.toggled.connect(self._on_startup_notices_toggled)

        self.view_notices_btn = QPushButton("  View Notices")
        self.view_notices_btn.setObjectName("RelicToolButton")
        self.view_notices_btn.setIcon(icons.get_icon("scroll", theme.BRONZE_BRIGHT, 14))
        self.view_notices_btn.setIconSize(QSize(14, 14))
        self.view_notices_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_notices_btn.clicked.connect(self._open_notices_viewer)

        notices_row.addWidget(self.startup_notices_btn)
        notices_row.addWidget(self.view_notices_btn)
        notices_row.addStretch()

        notices_form.addRow("Startup && Update Popups:", notices_row_widget)
        notices_layout.addLayout(notices_form)
        layout.addWidget(notices_card)

        layout.addStretch()

        # Prevent mouse-wheel scrolling over dropdowns/spinboxes from changing values accidentally
        self._wheel_guard = _IgnoreWheelEventFilter(self)
        for widget in (
            content_widget.findChildren(QComboBox)
            + content_widget.findChildren(QAbstractSpinBox)
        ):
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            widget.installEventFilter(self._wheel_guard)

        scroll_area.setWidget(content_widget)
        page_layout.addWidget(scroll_area, stretch=1)

        # ==========================================
        # STICKY FOOTER SAVE BAR
        # ==========================================
        footer_bar = QFrame()
        footer_bar.setObjectName("PageBanner")
        footer_layout = QHBoxLayout(footer_bar)
        footer_layout.setContentsMargins(24, 12, 24, 12)

        footer_hint = QLabel("Saving applies changes to your active Vault and restarts the AI Engine.")
        footer_hint.setObjectName("PageSubtitle")

        # Double '&&' escapes Qt's mnemonic shortcut parser so '&' displays literally
        self.save_settings_btn = QPushButton("Save && Apply")
        self.save_settings_btn.setObjectName("GoldButton")
        self.save_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_settings_btn.clicked.connect(self.save_settings)

        footer_layout.addWidget(footer_hint)
        footer_layout.addStretch()
        footer_layout.addWidget(self.save_settings_btn)

        page_layout.addWidget(footer_bar)

        # Apply initial toggle visuals, models, prompt presets, format preset, and notice preference
        self._sync_horizon_toggle_states()
        self._sync_format_preset_combo()
        self.refresh_models()
        self.refresh_prompt_presets()
        self._sync_startup_notices_toggle()
        self._saved_snapshot = self._build_snapshot()

    def _apply_horizon_toggle_visuals(self, btn: QPushButton, spin: QSpinBox):
        """Updates toggle button visuals, paired spinbox state, and live KV cache summary."""
        enabled = btn.isChecked()
        btn.setProperty("active", "true" if enabled else "false")
        if enabled:
            btn.setText("  Enabled")
            btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
        else:
            btn.setText("  Disabled")
            btn.setIcon(icons.get_icon("close", theme.SILVER_MUTED, 14))
        btn.style().unpolish(btn)
        btn.style().polish(btn)

        spin.setEnabled(enabled)
        self._update_effective_context_label()

    def _sync_horizon_toggle_states(self):
        for btn, spin in self._horizon_toggle_pairs:
            self._apply_horizon_toggle_visuals(btn, spin)

    def _apply_startup_notices_visuals(self, enabled: bool):
        self.startup_notices_btn.setProperty("active", "true" if enabled else "false")
        if enabled:
            self.startup_notices_btn.setText("  Enabled")
            self.startup_notices_btn.setIcon(icons.get_icon("check", theme.GOLD_BRIGHT, 14))
        else:
            self.startup_notices_btn.setText("  Muted")
            self.startup_notices_btn.setIcon(icons.get_icon("close", theme.SILVER_MUTED, 14))
        self.startup_notices_btn.style().unpolish(self.startup_notices_btn)
        self.startup_notices_btn.style().polish(self.startup_notices_btn)

    def _sync_startup_notices_toggle(self):
        enabled = not notices.is_notices_muted()
        self.startup_notices_btn.blockSignals(True)
        try:
            self.startup_notices_btn.setChecked(enabled)
            self._apply_startup_notices_visuals(enabled)
        finally:
            self.startup_notices_btn.blockSignals(False)

    def _on_startup_notices_toggled(self, enabled: bool):
        notices.set_notices_muted(not enabled)
        self._apply_startup_notices_visuals(enabled)

    def _open_notices_viewer(self):
        notices.show_all_notices_dialog(self)
        self._sync_startup_notices_toggle()

    def _update_effective_context_label(self):
        """Shows the effective local KV cache window implied by the current form toggles."""
        if not hasattr(self, "effective_ctx_label"):
            return

        if self.backend_combo.currentText() == "server":
            self.effective_ctx_label.setText(
                "Remote server backend active — enabled task budgets control prompt truncation and generation limits."
            )
            return

        draft_cfg = {
            "ENABLE_ENTRY_INSIGHT": self.entry_enable_btn.isChecked(),
            "ENABLE_WEEKLY_INSIGHT": self.weekly_enable_btn.isChecked(),
            "ENABLE_MONTHLY_INSIGHT": self.monthly_enable_btn.isChecked(),
            "ENTRY_MAX_CONTEXT": self.entry_ctx_spin.value(),
            "WEEKLY_MAX_CONTEXT": self.weekly_ctx_spin.value(),
            "MONTHLY_MAX_CONTEXT": self.monthly_ctx_spin.value(),
            "CHAT_MAX_CONTEXT": self.chat_ctx_spin.value(),
        }
        max_ctx = config.get_max_context_length(draft_cfg)
        self.effective_ctx_label.setText(
            f"Effective local model KV cache window: {max_ctx:,} tokens "
            "(allocated in VRAM from the largest enabled task above)."
        )

    def _is_active_vault_selected(self, target_vault: str = None) -> bool:
        raw_vault = (
            target_vault
            if target_vault is not None
            else (self.vault_dir_input.text().strip() or config.DEFAULT_VAULT_DIR)
        )
        return os.path.abspath(os.path.expanduser(raw_vault)) == os.path.abspath(
            config.get_vault_dir()
        )

    def sync_ui_from_config(self, cfg_dict: dict = None, vault_dir: str = None):
        """Updates all form fields from `cfg_dict` (or `config.settings` if None)."""
        active_cfg = cfg_dict if cfg_dict is not None else config.settings
        target_vault = vault_dir if vault_dir is not None else config.get_vault_dir()

        custom_models = active_cfg.get("MODELS_DIR", "").strip()
        target_models_dir = (
            os.path.abspath(os.path.expanduser(custom_models))
            if custom_models
            else config.get_default_models_dir(target_vault)
        )

        self.vault_dir_input.setText(target_vault)
        self.models_dir_input.setText(target_models_dir)
        self.query_limit_spin.setValue(active_cfg.get("DB_QUERY_LIMIT", 10))
        self.backend_combo.setCurrentText(active_cfg.get("CHAT_BACKEND", "local"))
        self.server_url_input.setText(active_cfg.get("SERVER_URL", ""))
        self.server_cmd_input.setText(active_cfg.get("SERVER_LAUNCH_CMD", ""))
        self.chat_temp_spin.setValue(active_cfg.get("CHAT_TEMPERATURE", 0.6))
        self.insight_temp_spin.setValue(active_cfg.get("INSIGHT_TEMPERATURE", 0.7))

        self.entry_ctx_spin.setValue(active_cfg.get("ENTRY_MAX_CONTEXT", 8192))
        self.weekly_ctx_spin.setValue(active_cfg.get("WEEKLY_MAX_CONTEXT", 16384))
        self.monthly_ctx_spin.setValue(active_cfg.get("MONTHLY_MAX_CONTEXT", 32768))
        self.chat_ctx_spin.setValue(active_cfg.get("CHAT_MAX_CONTEXT", 8192))

        self.entry_enable_btn.setChecked(config.is_insight_enabled("entry", active_cfg))
        self.weekly_enable_btn.setChecked(config.is_insight_enabled("weekly", active_cfg))
        self.monthly_enable_btn.setChecked(config.is_insight_enabled("monthly", active_cfg))
        self._sync_horizon_toggle_states()

        self.user_prefix_input.setText(
            active_cfg.get("USER_TURN_PREFIX", "<start_of_turn>user\\n").replace("\n", "\\n")
        )
        self.user_suffix_input.setText(
            active_cfg.get("USER_TURN_SUFFIX", "<end_of_turn>").replace("\n", "\\n")
        )
        self.model_prefix_input.setText(
            active_cfg.get("MODEL_TURN_PREFIX", "<start_of_turn>model\\n").replace("\n", "\\n")
        )
        stop_tokens_list = active_cfg.get(
            "STOP_TOKENS", ["<start_of_turn>", "<end_of_turn>", "<eos>"]
        )
        self.stop_tokens_input.setText(", ".join(stop_tokens_list))
        current_regexes = active_cfg.get("CLEANING_REGEXES", config.DEFAULT_CLEANING_REGEXES)
        self.regex_edit.setPlainText("\n".join(current_regexes))

        self._sync_format_preset_combo()
        self.refresh_models(preferred_cfg=active_cfg)
        self.refresh_prompt_presets(
            preferred_cfg=active_cfg,
            vault_dir=target_vault,
            auto_seed=(self._is_active_vault_selected(target_vault) and config.is_vault_ready()),
        )
        self._sync_startup_notices_toggle()

        # Capture a clean baseline only when loading the active Vault's saved config
        # (skip when previewing another Vault's config.json via Browse...)
        if cfg_dict is None and vault_dir is None:
            self._saved_snapshot = self._build_snapshot()

    def _sync_format_preset_combo(self):
        """Selects the matching Model Turn Format preset if the current delimiters match one."""
        u_pre = self.user_prefix_input.text()
        u_suf = self.user_suffix_input.text()
        m_pre = self.model_prefix_input.text()

        matched = "Custom"
        for name, preset in PRESETS.items():
            if (
                u_pre == preset["user_prefix"]
                and u_suf == preset["user_suffix"]
                and m_pre == preset["model_prefix"]
            ):
                matched = name
                break

        self.preset_combo.blockSignals(True)
        try:
            self.preset_combo.setCurrentText(matched)
        finally:
            self.preset_combo.blockSignals(False)

    def _on_vault_dir_edited(self):
        """Refreshes preset preview read-only when the user edits the Vault path manually."""
        target_vault = self.vault_dir_input.text().strip() or config.DEFAULT_VAULT_DIR
        self.refresh_prompt_presets(vault_dir=target_vault, auto_seed=False)

    def _browse_vault_dir(self):
        """
        Lets the user pick a folder for entries, prompts, DB, and config.json.
        Previews settings from the chosen folder without mutating global config until Save is clicked.
        """
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select Vault Location (entries/, prompts/, relaiquary.db, config.json)",
            self.vault_dir_input.text(),
        )
        if chosen:
            old_vault = self.vault_dir_input.text().strip()
            self.vault_dir_input.setText(chosen)

            existing_cfg = os.path.join(chosen, "config.json")
            if os.path.isfile(existing_cfg):
                preview_cfg = config.load_config(chosen)
                self.sync_ui_from_config(cfg_dict=preview_cfg, vault_dir=chosen)
            else:
                if self.models_dir_input.text().strip() == os.path.join(old_vault, "models"):
                    # Keep default models path relative to the new Vault unless customized
                    self.models_dir_input.setText(os.path.join(chosen, "models"))
                    self.refresh_models()
                self.refresh_prompt_presets(vault_dir=chosen, auto_seed=False)

    def _browse_models_dir(self):
        """Lets the user pick any folder for .gguf models and refreshes the dropdowns."""
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Models Folder (.gguf)", self.models_dir_input.text()
        )
        if chosen:
            self.models_dir_input.setText(chosen)
            self.refresh_models()

    def refresh_prompt_presets(
        self,
        preferred_cfg: dict = None,
        preferred_id: str = None,
        vault_dir: str = None,
        auto_seed: bool = True,
    ):
        """Loads Markdown prompt presets from the Vault's prompts/ folder into the dropdown."""
        target_vault = (
            vault_dir
            if vault_dir is not None
            else (self.vault_dir_input.text().strip() or config.get_vault_dir())
        )
        is_active = self._is_active_vault_selected(target_vault)
        prompts_dir = None if is_active else config.get_prompts_dir(target_vault)
        should_seed = auto_seed and is_active and config.is_vault_ready()

        loaded = prompts.load_presets(prompts_dir=prompts_dir, auto_seed=should_seed)
        self._loaded_presets = loaded

        active_cfg = preferred_cfg if preferred_cfg is not None else config.settings
        target_id = (
            preferred_id
            if preferred_id is not None
            else active_cfg.get("PROMPT_PRESET", prompts.DEFAULT_PRESET_ID)
        )

        self.prompt_preset_combo.blockSignals(True)
        try:
            self.prompt_preset_combo.clear()
            selected_idx = 0
            for idx, (preset_id, preset_data) in enumerate(loaded.items()):
                self.prompt_preset_combo.addItem(preset_data["name"], preset_id)
                if preset_id == target_id:
                    selected_idx = idx
            if self.prompt_preset_combo.count() > 0:
                self.prompt_preset_combo.setCurrentIndex(selected_idx)
        finally:
            self.prompt_preset_combo.blockSignals(False)

        self._on_prompt_preset_changed()

    def _on_prompt_preset_changed(self):
        """Updates the description preview box for the currently selected prompt preset."""
        preset_id = self.prompt_preset_combo.currentData()
        preset = self._loaded_presets.get(preset_id)
        if not preset:
            self.preset_meta_label.setText("NO PRESET SELECTED")
            self.preset_desc_label.setText("")
            return

        file_label = (
            os.path.basename(preset["path"])
            if preset.get("path")
            else f"{preset_id}.md (built-in default)"
        )
        defined = [s for s in prompts.VALID_SECTIONS if s in preset.get("sections", {})]
        sections_label = ", ".join(defined) if defined else "using built-in fallbacks"
        self.preset_meta_label.setText(f"{file_label}  •  sections: {sections_label}")
        self.preset_desc_label.setText(
            preset.get("description")
            or "Custom Markdown prompt preset (no description specified in frontmatter)."
        )

    def _open_prompts_folder(self):
        """Opens the Vault's prompts/ folder in the OS file manager."""
        target_vault = self.vault_dir_input.text().strip() or config.get_vault_dir()
        prompts_dir = config.get_prompts_dir(target_vault)

        if self._is_active_vault_selected(target_vault) and config.is_vault_ready():
            prompts.ensure_default_presets(prompts_dir, overwrite=False, only_if_empty=True)
            os.makedirs(prompts_dir, exist_ok=True)
        elif not os.path.isdir(prompts_dir):
            QMessageBox.information(
                self,
                "Prompts Folder Not Created Yet",
                f"No prompts folder exists yet at:\n{prompts_dir}\n\n"
                "Click 'Save & Apply' first to switch to and initialize this Vault.",
            )
            return

        QDesktopServices.openUrl(QUrl.fromLocalFile(prompts_dir))

    def _reload_prompt_presets_clicked(self):
        """Rescans the prompts/ folder while preserving the current dropdown choice if present."""
        current_id = self.prompt_preset_combo.currentData()
        target_vault = self.vault_dir_input.text().strip() or config.get_vault_dir()
        self.refresh_prompt_presets(
            preferred_id=current_id,
            vault_dir=target_vault,
            auto_seed=False,
        )

    def _restore_default_presets(self):
        """Restores the 5 built-in Markdown presets without removing custom user presets."""
        target_vault = self.vault_dir_input.text().strip() or config.get_vault_dir()
        if not (self._is_active_vault_selected(target_vault) and config.is_vault_ready()):
            QMessageBox.information(
                self,
                "Save Vault First",
                "Click 'Save & Apply' to activate this Vault before restoring its default prompt presets.",
            )
            return

        reply = QMessageBox.question(
            self,
            "Restore Default Prompt Presets",
            "Rewrite the 5 built-in Markdown presets (empathetic, analytical, socratic, actionable, philosophical) "
            "in your Vault's prompts/ folder?\n\n"
            "Any custom .md preset files you added will be left untouched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        current_id = self.prompt_preset_combo.currentData()
        prompts.ensure_default_presets(
            config.get_prompts_dir(target_vault), overwrite=True, only_if_empty=False
        )
        self.refresh_prompt_presets(
            preferred_id=current_id,
            vault_dir=target_vault,
            auto_seed=False,
        )

    def _on_preset_selected(self, preset_name: str):
        """Applies pre-defined formatting tokens when a model turn preset is chosen."""
        if preset_name in PRESETS:
            preset = PRESETS[preset_name]
            self.user_prefix_input.setText(preset["user_prefix"])
            self.user_suffix_input.setText(preset["user_suffix"])
            self.model_prefix_input.setText(preset["model_prefix"])
            self.stop_tokens_input.setText(preset["stop_tokens"])

    def _reset_regexes_to_defaults(self):
        """Restores the output sanitization box with the default regex patterns."""
        self.regex_edit.setPlainText("\n".join(config.DEFAULT_CLEANING_REGEXES))

    def refresh_models(self, preferred_cfg: dict = None):
        """Scans the models directory and updates the dropdowns in real-time."""
        active_cfg = preferred_cfg if preferred_cfg is not None else config.settings
        candidate_models_dir = self.models_dir_input.text().strip() or config.get_models_dir()
        available_models = config.get_available_models(custom_dir=candidate_models_dir)
        self._models_found = len(available_models) > 0

        self.embed_combo.clear()
        self.chat_combo.clear()

        if not self._models_found:
            warning_msg = "No .gguf models found in configured Models folder"
            self.embed_combo.addItem(warning_msg)
            self.chat_combo.addItem(warning_msg)
            self.embed_combo.setDisabled(True)
            self.chat_combo.setDisabled(True)
        else:
            self.embed_combo.setDisabled(False)
            self.embed_combo.addItems(available_models)
            self.chat_combo.addItems(available_models)

            embed_text = active_cfg.get("EMBED_MODEL_NAME", "")
            chat_text = active_cfg.get("CHAT_MODEL_NAME", "")

            if embed_text in available_models:
                self.embed_combo.setCurrentText(embed_text)
            if chat_text in available_models:
                self.chat_combo.setCurrentText(chat_text)

        self.toggle_backend_inputs(self.backend_combo.currentText())

    def toggle_backend_inputs(self, backend_text: str):
        """Toggles local model vs. remote server inputs based on the active backend."""
        is_server = (backend_text == "server")
        self.server_url_input.setEnabled(is_server)
        self.server_cmd_input.setEnabled(is_server)
        self.chat_combo.setEnabled(self._models_found and not is_server)
        self._update_effective_context_label()

    def collect_settings(self) -> tuple[str, dict]:
        """Collects and normalizes all persistable form values as (chosen_vault, new_config)."""
        for spin in (
            self.query_limit_spin,
            self.chat_temp_spin,
            self.insight_temp_spin,
            self.entry_ctx_spin,
            self.weekly_ctx_spin,
            self.monthly_ctx_spin,
            self.chat_ctx_spin,
        ):
            spin.interpretText()

        chosen_vault = self.vault_dir_input.text().strip() or config.DEFAULT_VAULT_DIR

        embed_to_save = self.embed_combo.currentText() if self._models_found else ""
        chat_to_save = self.chat_combo.currentText() if self._models_found else ""
        prompt_preset_id = self.prompt_preset_combo.currentData() or prompts.DEFAULT_PRESET_ID

        # Parse stop tokens from comma-separated string
        stop_tokens_list = [
            t.strip() for t in self.stop_tokens_input.text().split(",") if t.strip()
        ]

        # Parse cleaning regexes line-by-line
        cleaning_regexes = [
            line.strip() for line in self.regex_edit.toPlainText().splitlines() if line.strip()
        ]

        raw_models_dir = self.models_dir_input.text().strip()
        default_models_dir = os.path.abspath(config.get_default_models_dir(chosen_vault))
        models_dir_to_save = (
            raw_models_dir
            if raw_models_dir
            and os.path.abspath(os.path.expanduser(raw_models_dir)) != default_models_dir
            else ""
        )

        new_config = {
            "MODELS_DIR": models_dir_to_save,
            "DB_QUERY_LIMIT": self.query_limit_spin.value(),
            "EMBED_MODEL_NAME": embed_to_save,
            "CHAT_MODEL_NAME": chat_to_save,
            "CHAT_TEMPERATURE": round(self.chat_temp_spin.value(), 4),
            "INSIGHT_TEMPERATURE": round(self.insight_temp_spin.value(), 4),

            # Active prompt preset & enabled Divination horizons
            "PROMPT_PRESET": prompt_preset_id,
            "ENABLE_ENTRY_INSIGHT": self.entry_enable_btn.isChecked(),
            "ENABLE_WEEKLY_INSIGHT": self.weekly_enable_btn.isChecked(),
            "ENABLE_MONTHLY_INSIGHT": self.monthly_enable_btn.isChecked(),

            # Task context lengths
            "ENTRY_MAX_CONTEXT": self.entry_ctx_spin.value(),
            "WEEKLY_MAX_CONTEXT": self.weekly_ctx_spin.value(),
            "MONTHLY_MAX_CONTEXT": self.monthly_ctx_spin.value(),
            "CHAT_MAX_CONTEXT": self.chat_ctx_spin.value(),

            # Prompt formatting & Delimiters (unescape literal \n)
            "USER_TURN_PREFIX": self.user_prefix_input.text().replace("\\n", "\n"),
            "USER_TURN_SUFFIX": self.user_suffix_input.text().replace("\\n", "\n"),
            "MODEL_TURN_PREFIX": self.model_prefix_input.text().replace("\\n", "\n"),
            "STOP_TOKENS": stop_tokens_list,

            # Cleaning Regexes
            "CLEANING_REGEXES": cleaning_regexes,

            # Backend
            "CHAT_BACKEND": self.backend_combo.currentText(),
            "SERVER_URL": self.server_url_input.text().strip(),
            "SERVER_LAUNCH_CMD": self.server_cmd_input.text().strip(),
        }

        return chosen_vault, new_config

    def _build_snapshot(self) -> tuple[str, dict]:
        """Builds a normalized comparison snapshot of the current Settings form values."""
        chosen_vault, cfg = self.collect_settings()
        norm_vault = os.path.abspath(os.path.expanduser(chosen_vault))
        snapshot_cfg = dict(cfg)
        if snapshot_cfg["MODELS_DIR"]:
            snapshot_cfg["MODELS_DIR"] = os.path.abspath(
                os.path.expanduser(snapshot_cfg["MODELS_DIR"])
            )
        return norm_vault, snapshot_cfg

    def has_unsaved_changes(self) -> bool:
        """Returns True if any persistable setting differs from the last loaded/saved state."""
        if self._saved_snapshot is None:
            return False
        return self._build_snapshot() != self._saved_snapshot

    def save_settings(self):
        """Collects form values and emits `settings_saved` so the main window can apply them safely."""
        chosen_vault, new_config = self.collect_settings()
        self.settings_saved.emit(chosen_vault, new_config)