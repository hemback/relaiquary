<!--
Copyright (c) 2026 Hemback (hemback.com)
SPDX-License-Identifier: Apache-2.0
-->
# Relaiquary

<p>
  <img src="assets/relaiquary_icon.svg" alt="Relaiquary Logo" width="110" height="110">
</p>

Relaiquary is a local, privacy-first AI journaling application. It combines plaintext Markdown journaling with local vector search, automatic psychological syntheses, and a 2D map of your thoughts—all running on your own hardware or private server with no cloud dependencies.


## Overview

- **Plaintext Markdown Entries**
  Entries are saved as standard `.md` files with YAML frontmatter for the entry date, title, creation timestamp, edit history, and tags. This keeps every relic self-contained and decoupled from its filename.

- **Multi-Horizon Divination (Configurable)**
  In the background, Relaiquary generates and caches reflections across three timeframes: your latest single entry, the past week (7 days), and the past month (30 days). Each horizon can be individually toggled on or off in **Settings**. Disabling larger horizons also reduces local VRAM KV cache usage.

- **Customizable Markdown Prompt Presets**
  Switch between five built-in analytical voices (`Empathetic`, `Analytical`, `Socratic`, `Actionable`, and `Philosophical`) loaded dynamically from Markdown files in `<your_vault>/prompts/`. Edit existing presets or drop in new `.md` files to create and share your own custom personas.

- **Vault Chat (Local RAG)**
  Ask questions about your past entries. Your entries are split into paragraphs and indexed in a local `sqlite-vec` database so the AI can retrieve relevant memories to answer you. Sending a chat message automatically pauses any running background insight and resumes it afterward.

- **2D Psychic Map**
  Projects your entry paragraphs into an interactive 2D scatter plot using UMAP (requires at least 3 indexed paragraphs). You can see clusters of related thoughts and click any point to view the text and jump to that entry.

- **External Vault Storage**
  No personal data is stored inside the application folder. Your entries, database, and configuration live in an external Vault directory (defaulting to `~/Documents/relaiquary/`, or any custom path such as a mounted encrypted container). Only two small non-personal state files (`vault_location.json` and `app_state.json` for startup notice preferences) are stored in your OS config folder. If your vault folder is unmounted or locked when you start the app, Relaiquary halts startup so it never writes unencrypted files to disk by accident.

- **Local or Remote LLM Support**
  Run `.gguf` models directly in VRAM using `llama-cpp-python`, or connect to an external `llama.cpp` `llama-server` instance via its native `/health` and `/completion` endpoints (with optional automatic wake-up via a launch command).

- **In-App Diagnostic Console**
  View live background AI engine, indexing, and system logs directly inside the **Console** tab for easier troubleshooting.


## Requirements

Relaiquary uses [Pixi](https://pixi.sh) to manage dependencies and build `llama-cpp-python` across Linux, Windows, and macOS.

- **Linux (`linux-64`):**
  - Default (`pixi run start`): NVIDIA GPU with proprietary drivers supporting CUDA 12.4+.
  - CPU / Remote Server (`pixi run -e cpu start`): No GPU or CUDA toolkit required.
- **Windows (`win-64`):**
  - [Visual Studio C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) ("Desktop development with C++").
  - Default (`pixi run start`): NVIDIA GPU with up-to-date drivers (CUDA 12.4+).
  - CPU / Remote Server (`pixi run -e cpu start`): No CUDA toolkit required.
- **macOS (`osx-arm64`):**
  - Apple Silicon Mac (M1 or newer) with Xcode Command Line Tools installed. Metal acceleration is enabled automatically on `pixi run start`.


## Installation and Setup

### 1. Install Pixi

Linux / macOS:
```bash
curl -fsSL https://pixi.sh/install.sh | bash
```

Windows (PowerShell):
```powershell
powershell -ExecutionPolicy ByPass -c "irm -useb https://pixi.sh/install.ps1 | iex"
```

### 2. Run the Application

```bash
git clone https://github.com/hemback/relaiquary.git
cd relaiquary

# NVIDIA GPU (Linux / Windows) or Apple Silicon Metal (macOS):
pixi run start

# CPU-only or Remote Server setups (Linux / Windows without CUDA):
pixi run -e cpu start
```

> **Note:** The first run builds `llama-cpp-python` from source (and downloads `cuda-toolkit` in the default GPU environment), which can take several minutes. Subsequent launches start immediately.

On first launch, you will be asked to either initialize a new Vault at `~/Documents/relaiquary/` or choose an existing folder.

### 3. Add Models

Because `.gguf` model files are not included in the repository, you will see an initialization alert the first time you open the app. You need two models:

1. **Embedding Model (Required):**
   Download [`nomic-embed-text-v1.5.Q8_0.gguf`](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF).
   Relaiquary's vector database is configured specifically for 768-dimensional embeddings from `nomic-embed-text-v1.5`.

2. **Chat Model (Local or Remote Server):**
   Download any instruction-tuned `.gguf` model that fits your GPU's VRAM (for example, Gemma, Llama 3, or Qwen), or switch **Chat Backend** to `server` and enter an external `llama.cpp` `llama-server` URL in **Settings** (uses native `/health` and `/completion` endpoints, not OpenAI `/v1/chat/completions`).

Place `.gguf` files in `<your_vault>/models/` (or select a different models folder in **Settings**), select your models, choose your **Active Prompt Preset** (analytical voice) and the matching **Model Turn Formatting** preset (e.g. Gemma, Qwen / ChatML, or Llama 3), and click **Save & Apply**.


## Vault Folder Structure

Your external Vault folder is self-contained and holds all of your personal data:

```text
your_vault_folder/
├── config.json       # Application, model, and prompt settings
├── relaiquary.db     # SQLite database (metadata, text chunks, vectors, and cached insights)
├── entries/          # Markdown journal files (*.md)
├── prompts/          # Editable Markdown prompt presets (*.md)
└── models/           # Default folder for .gguf models
```

To back up your journal, copy your Vault folder. If you ever edit or add `.md` files in `entries/` outside the app, click **Reindex** in the **Sanctum** tab to rebuild the database index from disk.


## License

Relaiquary is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for third-party attributions (including inline UI icons adapted from [Feather Icons](https://feathericons.com), MIT).

Relaiquary dynamically imports only LGPLv3-licensed modules of [PySide6](https://doc.qt.io/qtforpython-6/) (`QtCore`, `QtGui`, `QtWidgets`, `QtSvg`) at runtime for its native desktop GUI, alongside permissively licensed libraries including `pyqtgraph` (MIT), `markdown-it-py` (MIT), `numpy` (BSD-3-Clause), `llama-cpp-python` (MIT), `sqlite-vec` (MIT / Apache-2.0), and `umap-learn` (BSD-3-Clause).

On Linux and Windows, the optional GPU environment (`pixi run start`) installs NVIDIA's `cuda-toolkit` via `conda-forge` under the NVIDIA CUDA EULA; the CPU / remote-server environment (`pixi run -e cpu start`) has no CUDA dependency.