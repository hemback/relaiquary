# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import sys
import json
from pathlib import Path

# Dynamically find the root of the project (used ONLY for static repo assets like the logo)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
LOGO_PATH = os.path.join(ASSETS_DIR, "relaiquary_icon.svg")

# Default external Vault location: ~/Documents/relaiquary
DEFAULT_VAULT_DIR = os.path.join(Path.home(), "Documents", "relaiquary")


def _get_bootstrap_file() -> str:
    """
    Returns the path to a tiny OS-level pointer file that only remembers
    which Vault directory the user pointed Relaiquary to.
    The actual config.json lives inside the Vault directory next to relaiquary.db.
    """
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "Relaiquary"
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Relaiquary"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "relaiquary"
    return os.path.join(base, "vault_location.json")


BOOTSTRAP_FILE = _get_bootstrap_file()


def get_vault_dir() -> str:
    """Returns the active root Vault directory (contains config.json, relaiquary.db, and entries/)."""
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
    # Strip legacy channel tokens
    r"<\|channel.*?>|<channel\|>",
    # Strip hallucinated thought/insight prefixes
    r"(?i)^\s*\*?\*?(Thinking Process|Insight|Thought)s?:\*?\*?\s*",
    # Strip bare word 'thought' on line 1
    r"(?i)^\s*thought\s*\n+",
]

# Default configuration settings (stored in <VAULT_DIR>/config.json)
DEFAULT_CONFIG = {
    "MODELS_DIR": "",  # Empty string means default to <VAULT_DIR>/models
    "DB_QUERY_LIMIT": 10,
    "EMBED_MODEL_NAME": "embed_model.gguf",
    "CHAT_MODEL_NAME": "chat_model.gguf",
    "CHAT_TEMPERATURE": 0.6,
    "INSIGHT_TEMPERATURE": 0.7,

    # Per-task maximum context lengths (prompt + response tokens)
    "ENTRY_MAX_CONTEXT": 4096,
    "WEEKLY_MAX_CONTEXT": 16384,
    "MONTHLY_MAX_CONTEXT": 32768,
    "CHAT_MAX_CONTEXT": 8192,

    # Prompt Formatting & Delimiters
    "USER_TURN_PREFIX": "<start_of_turn>user\n",
    "USER_TURN_SUFFIX": "<end_of_turn>",
    "MODEL_TURN_PREFIX": "<start_of_turn>model\n",
    "STOP_TOKENS": ["<start_of_turn>", "<end_of_turn>", "<eos>", "<|im_end|>", "<|endoftext|>"],

    # Output sanitization regex list
    "CLEANING_REGEXES": DEFAULT_CLEANING_REGEXES,

    "CHAT_BACKEND": "local",  # "local" or "server"
    "SERVER_URL": "",
    "SERVER_LAUNCH_CMD": ""
}


def load_config(vault_dir: str = None) -> dict:
    """Loads settings from <vault_dir>/config.json, falling back to DEFAULT_CONFIG."""
    cfg_file = get_config_file(vault_dir)
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
        except Exception as e:
            print(f"⚠️ Warning: Could not read {cfg_file}: {e}")
    return DEFAULT_CONFIG.copy()


def reload_from_vault():
    """Reloads in-memory settings from the active Vault's config.json."""
    settings.clear()
    settings.update(load_config())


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
    """Explicitly creates the Vault, entries/, and models/ directories when authorized."""
    os.makedirs(get_vault_dir(), exist_ok=True)
    os.makedirs(get_entries_dir(), exist_ok=True)
    os.makedirs(get_models_dir(), exist_ok=True)


def save_config(new_settings: dict):
    """Persists settings to <VAULT_DIR>/config.json and updates the live in-memory dictionary."""
    os.makedirs(get_vault_dir(), exist_ok=True)
    cfg_file = get_config_file()
    with open(cfg_file, "w", encoding="utf-8") as f:
        json.dump(new_settings, f, indent=4)
    settings.update(new_settings)


def get_embed_model_path() -> str:
    """Returns the full path to the configured embedding GGUF model."""
    return os.path.join(get_models_dir(), settings["EMBED_MODEL_NAME"])


def get_chat_model_path() -> str:
    """Returns the full path to the configured chat GGUF model."""
    return os.path.join(get_models_dir(), settings["CHAT_MODEL_NAME"])


def get_max_context_length() -> int:
    """
    Returns the largest configured context length across all four tasks
    so the local Llama model allocates sufficient KV cache in VRAM.
    """
    return max(
        settings.get("ENTRY_MAX_CONTEXT", 4096),
        settings.get("WEEKLY_MAX_CONTEXT", 16384),
        settings.get("MONTHLY_MAX_CONTEXT", 32768),
        settings.get("CHAT_MAX_CONTEXT", 8192),
    )


def get_available_models(custom_dir: str = None) -> list[str]:
    """Scans the models directory and returns a sorted list of available .gguf files."""
    target_dir = os.path.expanduser(custom_dir) if custom_dir else get_models_dir()
    if not os.path.exists(target_dir):
        return []
    return sorted([f for f in os.listdir(target_dir) if f.endswith(".gguf")])


# Load settings into memory on import (without touching/creating folders prematurely)
settings = load_config()