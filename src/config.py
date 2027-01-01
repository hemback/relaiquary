# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import sys
import json
import threading
from pathlib import Path

# Dynamically find the root of the project (used ONLY for static repo assets like the logo)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
LOGO_PATH = os.path.join(ASSETS_DIR, "relaiquary_icon.svg")
NOTICES_PATH = os.path.join(ASSETS_DIR, "notices.md")

# Default external Vault location: ~/Documents/relaiquary
DEFAULT_VAULT_DIR = os.path.join(Path.home(), "Documents", "relaiquary")

# Mapping of divination scopes to their enable flags and context budget keys
INSIGHT_ENABLE_KEYS = {
    "entry": "ENABLE_ENTRY_INSIGHT",
    "weekly": "ENABLE_WEEKLY_INSIGHT",
    "monthly": "ENABLE_MONTHLY_INSIGHT",
}

INSIGHT_CONTEXT_KEYS = {
    "entry": ("ENTRY_MAX_CONTEXT", 8192),
    "weekly": ("WEEKLY_MAX_CONTEXT", 16384),
    "monthly": ("MONTHLY_MAX_CONTEXT", 32768),
}

_CONFIG_IO_LOCK = threading.RLock()


def get_os_config_dir() -> str:
    """
    Returns the OS-level configuration directory for machine-local app state
    (such as vault_location.json and startup notice preferences).
    Personal vault settings remain inside <VAULT_DIR>/config.json.
    """
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "Relaiquary"
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Relaiquary"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "relaiquary"
    return str(base)


BOOTSTRAP_FILE = os.path.join(get_os_config_dir(), "vault_location.json")
APP_STATE_FILE = os.path.join(get_os_config_dir(), "app_state.json")


def get_vault_dir() -> str:
    """Returns the active root Vault directory (contains config.json, relaiquary.db, entries/, prompts/)."""
    if os.path.exists(BOOTSTRAP_FILE):
        try:
            with open(BOOTSTRAP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                vault_dir = data.get("VAULT_DIR", "").strip()
                if vault_dir:
                    return os.path.abspath(os.path.expanduser(vault_dir))
        except Exception:
            pass
    return DEFAULT_VAULT_DIR


def set_vault_dir(new_vault_dir: str):
    """Updates the bootstrap pointer so the app remembers the chosen Vault folder across restarts."""
    clean_path = (
        os.path.abspath(os.path.expanduser(new_vault_dir.strip()))
        if new_vault_dir.strip()
        else DEFAULT_VAULT_DIR
    )
    os.makedirs(os.path.dirname(BOOTSTRAP_FILE), exist_ok=True)
    with open(BOOTSTRAP_FILE, "w", encoding="utf-8") as f:
        json.dump({"VAULT_DIR": clean_path}, f, indent=4)


def get_config_file(vault_dir: str = None) -> str:
    """Returns the path to config.json inside the specified or active Vault directory."""
    target_vault = os.path.abspath(os.path.expanduser(vault_dir)) if vault_dir else get_vault_dir()
    return os.path.join(target_vault, "config.json")


def get_db_path() -> str:
    """Returns the path to relaiquary.db inside the active Vault directory."""
    return os.path.join(get_vault_dir(), "relaiquary.db")


def get_entries_dir() -> str:
    """Returns the path to the entries/ folder inside the active Vault directory."""
    return os.path.join(get_vault_dir(), "entries")


def get_prompts_dir(vault_dir: str = None) -> str:
    """Returns the path to the prompts/ folder inside the specified or active Vault directory."""
    target_vault = os.path.abspath(os.path.expanduser(vault_dir)) if vault_dir else get_vault_dir()
    return os.path.join(target_vault, "prompts")


def get_default_models_dir(vault_dir: str = None) -> str:
    """Returns the default models/ folder inside the specified or active Vault directory."""
    target_vault = os.path.abspath(os.path.expanduser(vault_dir)) if vault_dir else get_vault_dir()
    return os.path.join(target_vault, "models")


# Default regex patterns used to sanitize AI reasoning tags, control tokens, and headers
DEFAULT_CLEANING_REGEXES = [
    # Strip <think>...</think> and <thought>...</thought> (including unclosed blocks during live streaming)
    r"(?s)<(think|thought)>.*?(</(think|thought)>|$)",
    # Strip Gemma control tokens
    r"<start_of_turn>|<end_of_turn>|<eos>",
    # Strip ChatML / Qwen control tokens
    r"<\|im_start\|>|<\|im_end\|>|<\|endoftext\|>",
    # Strip Llama 3 control tokens
    r"<\|begin_of_text\|>|<\|start_header_id\|>|<\|end_header_id\|>|<\|eot_id\|>|<\|end_of_text\|>",
    # Strip legacy channel tokens
    r"<\|channel.*?>|<channel\|>",
    # Strip hallucinated thought/insight prefixes
    r"(?i)^\s*\*?\*?(Thinking Process|Insight|Thought)s?:\*?\*?\s*",
    # Strip bare word 'thought' on line 1
    r"(?i)^\s*thought\s*\n+",
]

# Default UI window and splitter layout proportions
DEFAULT_UI_LAYOUT = {
    "window_size": [1220, 840],
    "window_maximized": False,
    "insights_main_splitter": [380, 340],
    "insights_horizons_splitter": [330, 330, 330],
    "insights_horizon_mode": "all",
    "archive_main_splitter": [270, 450],
    "archive_vault_splitter": [340, 620],
}

# Default configuration settings (stored in <VAULT_DIR>/config.json)
DEFAULT_CONFIG = {
    "MODELS_DIR": "",  # Empty string means default to <VAULT_DIR>/models
    "DB_QUERY_LIMIT": 10,
    "EMBED_MODEL_NAME": "nomic-embed-text-v1.5.Q8_0.gguf",
    "CHAT_MODEL_NAME": "chat_model.gguf",
    "CHAT_TEMPERATURE": 0.6,
    "INSIGHT_TEMPERATURE": 0.7,

    # Active prompt preset ID (corresponds to <VAULT_DIR>/prompts/<id>.md)
    "PROMPT_PRESET": "empathetic",

    # Enabled Divination horizons
    "ENABLE_ENTRY_INSIGHT": True,
    "ENABLE_WEEKLY_INSIGHT": True,
    "ENABLE_MONTHLY_INSIGHT": True,

    # Per-task maximum context lengths (prompt + response tokens)
    "ENTRY_MAX_CONTEXT": 8192,
    "WEEKLY_MAX_CONTEXT": 16384,
    "MONTHLY_MAX_CONTEXT": 32768,
    "CHAT_MAX_CONTEXT": 8192,

    # Prompt Formatting & Delimiters
    "USER_TURN_PREFIX": "<start_of_turn>user\n",
    "USER_TURN_SUFFIX": "<end_of_turn>",
    "MODEL_TURN_PREFIX": "<start_of_turn>model\n",
    "STOP_TOKENS": [
        "<start_of_turn>",
        "<end_of_turn>",
        "<eos>",
        "<|im_end|>",
        "<|endoftext|>",
        "<|eot_id|>",
    ],

    # Output sanitization regex list
    "CLEANING_REGEXES": DEFAULT_CLEANING_REGEXES,

    "CHAT_BACKEND": "local",  # "local" or "server"
    "SERVER_URL": "",
    "SERVER_LAUNCH_CMD": "",

    # Saved window & splitter geometry
    "UI_LAYOUT": DEFAULT_UI_LAYOUT,
}


def _build_default_config() -> dict:
    """Returns a fresh copy of DEFAULT_CONFIG with cloned mutable fields."""
    cfg = DEFAULT_CONFIG.copy()
    cfg["STOP_TOKENS"] = list(DEFAULT_CONFIG["STOP_TOKENS"])
    cfg["CLEANING_REGEXES"] = list(DEFAULT_CONFIG["CLEANING_REGEXES"])
    cfg["UI_LAYOUT"] = DEFAULT_UI_LAYOUT.copy()
    return cfg


def load_config(vault_dir: str = None) -> dict:
    """Loads settings from <vault_dir>/config.json, falling back to DEFAULT_CONFIG."""
    cfg = _build_default_config()
    cfg_file = get_config_file(vault_dir)
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                loaded_layout = loaded.get("UI_LAYOUT")
                cfg.update(loaded)
                merged_layout = DEFAULT_UI_LAYOUT.copy()
                if isinstance(loaded_layout, dict):
                    merged_layout.update(loaded_layout)
                cfg["UI_LAYOUT"] = merged_layout
        except Exception as e:
            print(f"⚠️ Warning: Could not read {cfg_file}: {e}")
    return cfg


def _sync_live_settings(new_settings: dict):
    """
    Updates in-memory `settings` in place without clearing first so concurrent
    worker-thread reads never observe an empty dict or raise KeyError.
    """
    settings.update(new_settings)
    for stale_key in list(settings.keys()):
        if stale_key not in new_settings:
            settings.pop(stale_key, None)


def reload_from_vault():
    """Reloads in-memory settings from the active Vault's config.json."""
    with _CONFIG_IO_LOCK:
        _sync_live_settings(load_config())


def is_vault_ready() -> bool:
    """
    Checks whether the configured Vault is mounted and initialized.
    Prevents silently creating unencrypted files if an encrypted vault is currently locked.
    """
    return (
        os.path.isdir(get_entries_dir())
        or os.path.isfile(get_db_path())
        or os.path.isfile(get_config_file())
    )


def get_models_dir() -> str:
    """Returns the configured .gguf models folder, defaulting to <VAULT_DIR>/models."""
    custom_models = settings.get("MODELS_DIR", "").strip()
    if custom_models:
        return os.path.abspath(os.path.expanduser(custom_models))
    return get_default_models_dir()


def initialize_vault_directories():
    """Explicitly creates the Vault, entries/, prompts/, and models/ directories when authorized."""
    os.makedirs(get_vault_dir(), exist_ok=True)
    os.makedirs(get_entries_dir(), exist_ok=True)
    os.makedirs(get_prompts_dir(), exist_ok=True)
    os.makedirs(get_models_dir(), exist_ok=True)


def save_config(new_settings: dict):
    """Atomically persists settings to <VAULT_DIR>/config.json and updates live in-memory settings."""
    with _CONFIG_IO_LOCK:
        os.makedirs(get_vault_dir(), exist_ok=True)
        cfg_file = get_config_file()
        temp_file = cfg_file + ".tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(new_settings, f, indent=4)
        os.replace(temp_file, cfg_file)
        _sync_live_settings(new_settings)


def update_config(updates: dict):
    """Merges partial updates into the active Vault's config.json without clobbering other keys."""
    with _CONFIG_IO_LOCK:
        merged = load_config()
        if "UI_LAYOUT" in updates and isinstance(updates["UI_LAYOUT"], dict):
            merged_layout = {
                **merged.get("UI_LAYOUT", DEFAULT_UI_LAYOUT.copy()),
                **updates["UI_LAYOUT"],
            }
            merged.update(updates)
            merged["UI_LAYOUT"] = merged_layout
        else:
            merged.update(updates)
        save_config(merged)


def save_ui_layout(layout: dict):
    """
    Persists window and splitter layout state to the active Vault's config.json.
    Safely no-ops if the Vault is unmounted or not yet initialized.
    """
    if not is_vault_ready() or not isinstance(layout, dict):
        return
    try:
        update_config({"UI_LAYOUT": layout})
    except Exception as e:
        print(f"⚠️ Warning: Could not save UI layout: {e}")


def get_embed_model_path() -> str:
    """Returns the full path to the configured embedding GGUF model."""
    return os.path.join(get_models_dir(), settings["EMBED_MODEL_NAME"])


def get_chat_model_path() -> str:
    """Returns the full path to the configured chat GGUF model."""
    return os.path.join(get_models_dir(), settings["CHAT_MODEL_NAME"])


def is_insight_enabled(scope: str, cfg: dict = None) -> bool:
    """Returns True if the given divination scope ('entry', 'weekly', 'monthly') is enabled."""
    active_cfg = cfg if cfg is not None else settings
    key = INSIGHT_ENABLE_KEYS.get(scope)
    if not key:
        return True
    return bool(active_cfg.get(key, True))


def get_enabled_insight_scopes(cfg: dict = None) -> list[str]:
    """Returns the ordered list of currently enabled divination scopes."""
    return [scope for scope in INSIGHT_ENABLE_KEYS if is_insight_enabled(scope, cfg)]


def get_max_context_length(cfg: dict = None) -> int:
    """
    Returns the largest configured context length across Chat and all ENABLED
    divination horizons so the local Llama model allocates only the KV cache needed in VRAM.
    """
    active_cfg = cfg if cfg is not None else settings
    candidates = [active_cfg.get("CHAT_MAX_CONTEXT", 8192)]
    for scope, (ctx_key, default_val) in INSIGHT_CONTEXT_KEYS.items():
        if is_insight_enabled(scope, active_cfg):
            candidates.append(active_cfg.get(ctx_key, default_val))
    return max(candidates)


def get_available_models(custom_dir: str = None) -> list[str]:
    """Scans the models directory and returns a sorted list of available .gguf files."""
    target_dir = os.path.expanduser(custom_dir) if custom_dir else get_models_dir()
    if not os.path.isdir(target_dir):
        return []
    try:
        return sorted(
            f
            for f in os.listdir(target_dir)
            if f.lower().endswith(".gguf") and os.path.isfile(os.path.join(target_dir, f))
        )
    except OSError:
        return []


# Load settings into memory on import (without touching/creating folders prematurely)
settings = load_config()