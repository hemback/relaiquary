<!--
Copyright (c) 2026 Hemback (hemback.com)
SPDX-License-Identifier: Apache-2.0

Relaiquary Startup & Update Notices

How to announce a new update:
Append a new block at the bottom of this file with a header line like:
  < !-- notice: id=1.2.0 | title=What's New in v1.2.0 | audience=update -- >
(remove the spaces after '<' and before '>')

Audience options:
  - install : Shown only on a brand-new installation on this machine.
  - update  : Shown only to existing users upgrading from an earlier version (default).
  - all     : Shown to both new and existing users if not yet seen.
-->

<!-- notice: id=1.0.0-welcome | title=Welcome to Relaiquary | audience=install -->
Thank you for installing **Relaiquary**!

### Getting Started
1. **Configure your models:** Open **Settings** and place your embedding model (`nomic-embed-text-v1.5.Q8_0.gguf`) and a local chat model inside your configured Models folder, or point **Chat Backend** to an external `llama.cpp` server.
2. **Choose your analytical voice:** Switch between the five built-in Markdown prompt presets (`Empathetic`, `Analytical`, `Socratic`, `Actionable`, `Philosophical`) or add your own `.md` presets in your Vault's `prompts/` folder.
3. **Plaintext & offline:** Every entry is saved as a standard Markdown file with YAML frontmatter inside your external Vault folder, with zero cloud dependencies.

You can mute future update notices below or manage them anytime in **Settings**.
<!-- notice: id=1.0.1 | title=What's New in v1.0.1 | audience=update -->
### Quality of Life Improvements
- **Unsaved Settings Confirmation:** Navigating away from **Settings** (or closing Relaiquary) with unapplied changes now prompts you to **Save and Continue**, **Continue without Saving**, or **Cancel** so your changes aren't lost accidentally.