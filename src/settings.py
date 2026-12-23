# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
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


class SettingsPage(QWidget):
    """
    Application Settings page widget.
    Emits `settings_saved(chosen_vault_dir, new_config_dict)` when configuration changes
    are saved so the main window can safely stop the AI Engine first, switch vaults,
    persist settings, and spin up the updated engine.
    """
    settings_saved = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._models_found = False
        self._build_ui()

    def _create_context_spinbox(self, default_value: int) -> QSpinBox:
        """Creates a standardized spinbox for token context length settings."""
        spin = QSpinBox()
        spin.setRange(1024, 131072)
        spin.setSingleStep(1024)
        spin.setValue(default_value)
        spin.setFixedWidth(140)
        return spin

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
            "Configure Vault directories, local GGUF or remote server inference, context windows, and prompt delimiters."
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
            "I. Reliquary Vault & Model Sanctum",
            "External storage directories for your plaintext entries, SQLite vector database, and GGUF weights.",
        )
        storage_form = QFormLayout()
        storage_form.setVerticalSpacing(12)
        storage_form.setHorizontalSpacing(20)

        self.vault_dir_input = QLineEdit()
        self.vault_dir_input.setText(config.get_vault_dir())
        self.vault_dir_input.setPlaceholderText(config.DEFAULT_VAULT_DIR)
        storage_form.addRow(
            "Vault Location (entries/, .db, config.json):",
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
            "II. Intelligence & Inference Engine",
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
        # CARD 3: CONTEXT LENGTH SETTINGS
        # ==========================================
        ctx_card, ctx_layout = self._create_section_card(
            "III. Temporal Horizon Context Budgets",
            "Maximum token context windows (prompt + response) allocated per divination horizon and chat.",
        )
        ctx_form = QFormLayout()
        ctx_form.setVerticalSpacing(12)
        ctx_form.setHorizontalSpacing(20)

        self.entry_ctx_spin = self._create_context_spinbox(
            config.settings.get("ENTRY_MAX_CONTEXT", 4096)
        )
        ctx_form.addRow("Entry Insight Max Context (Tokens):", self.entry_ctx_spin)

        self.weekly_ctx_spin = self._create_context_spinbox(
            config.settings.get("WEEKLY_MAX_CONTEXT", 16384)
        )
        ctx_form.addRow("Weekly Insight Max Context (Tokens):", self.weekly_ctx_spin)

        self.monthly_ctx_spin = self._create_context_spinbox(
            config.settings.get("MONTHLY_MAX_CONTEXT", 32768)
        )
        ctx_form.addRow("Monthly Insight Max Context (Tokens):", self.monthly_ctx_spin)

        self.chat_ctx_spin = self._create_context_spinbox(
            config.settings.get("CHAT_MAX_CONTEXT", 8192)
        )
        ctx_form.addRow("Chat Max Context (Tokens):", self.chat_ctx_spin)

        ctx_layout.addLayout(ctx_form)
        layout.addWidget(ctx_card)

        # ==========================================
        # CARD 4: MODEL PROMPT & TURN FORMATTING
        # ==========================================
        prompt_card, prompt_layout = self._create_section_card(
            "IV. Liturgical Prompt Formatting & Control Tokens",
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
        # CARD 5: OUTPUT SANITIZATION REGEXES
        # ==========================================
        regex_card, regex_layout = self._create_section_card(
            "V. Thought Purification & Output Sanitization",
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
        layout.addStretch()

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
        self.save_settings_btn = QPushButton("  Save && Apply Configuration")
        self.save_settings_btn.setObjectName("GoldButton")
        self.save_settings_btn.setIcon(icons.get_icon("seal", theme.BG_ABYSS, 15))
        self.save_settings_btn.setIconSize(QSize(15, 15))
        self.save_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_settings_btn.clicked.connect(self.save_settings)

        footer_layout.addWidget(footer_hint)
        footer_layout.addStretch()
        footer_layout.addWidget(self.save_settings_btn)

        page_layout.addWidget(footer_bar)

        # Populate model dropdowns and apply initial enable/disable states
        self.refresh_models()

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
        self.entry_ctx_spin.setValue(active_cfg.get("ENTRY_MAX_CONTEXT", 4096))
        self.weekly_ctx_spin.setValue(active_cfg.get("WEEKLY_MAX_CONTEXT", 16384))
        self.monthly_ctx_spin.setValue(active_cfg.get("MONTHLY_MAX_CONTEXT", 32768))
        self.chat_ctx_spin.setValue(active_cfg.get("CHAT_MAX_CONTEXT", 8192))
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
        self.refresh_models(preferred_cfg=active_cfg)

    def _browse_vault_dir(self):
        """
        Lets the user pick a folder for entries, DB, and config.json.
        Previews settings from the chosen folder without mutating global config until Save is clicked.
        """
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select Vault Location (entries/, relaiquary.db, config.json)",
            self.vault_dir_input.text(),
        )
        if chosen:
            old_vault = self.vault_dir_input.text().strip()
            self.vault_dir_input.setText(chosen)

            existing_cfg = os.path.join(chosen, "config.json")
            if os.path.isfile(existing_cfg):
                preview_cfg = config.load_config(chosen)
                self.sync_ui_from_config(cfg_dict=preview_cfg, vault_dir=chosen)
            elif self.models_dir_input.text().strip() == os.path.join(old_vault, "models"):
                # Keep default models path relative to the new Vault unless customized
                self.models_dir_input.setText(os.path.join(chosen, "models"))
                self.refresh_models()

    def _browse_models_dir(self):
        """Lets the user pick any folder for .gguf models and refreshes the dropdowns."""
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Models Folder (.gguf)", self.models_dir_input.text()
        )
        if chosen:
            self.models_dir_input.setText(chosen)
            self.refresh_models()

    def _on_preset_selected(self, preset_name: str):
        """Applies pre-defined formatting tokens when a preset is chosen."""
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

    def save_settings(self):
        """Collects form values and emits `settings_saved` so the main window can apply them safely."""
        chosen_vault = self.vault_dir_input.text().strip() or config.DEFAULT_VAULT_DIR

        embed_to_save = self.embed_combo.currentText() if self._models_found else ""
        chat_to_save = self.chat_combo.currentText() if self._models_found else ""

        # Parse stop tokens from comma-separated string
        stop_tokens_list = [
            t.strip() for t in self.stop_tokens_input.text().split(",") if t.strip()
        ]

        # Parse cleaning regexes line-by-line
        cleaning_regexes = [
            line.strip() for line in self.regex_edit.toPlainText().splitlines() if line.strip()
        ]

        new_config = {
            "MODELS_DIR": (
                self.models_dir_input.text().strip()
                or config.get_default_models_dir(chosen_vault)
            ),
            "DB_QUERY_LIMIT": self.query_limit_spin.value(),
            "EMBED_MODEL_NAME": embed_to_save,
            "CHAT_MODEL_NAME": chat_to_save,
            "CHAT_TEMPERATURE": self.chat_temp_spin.value(),
            "INSIGHT_TEMPERATURE": self.insight_temp_spin.value(),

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

        self.settings_saved.emit(chosen_vault, new_config)

        QMessageBox.information(
            self,
            "Sanctum Configuration Saved",
            f"Settings saved to:\n{config.get_config_file()}\n\nThe Vault and AI Engine have been updated.",
        )