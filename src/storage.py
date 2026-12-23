# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import re
import config

# Strict regex matching YAML frontmatter at the very start of a file
FRONTMATTER_REGEX = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.DOTALL)

# Legacy filename format: YYYY-MM-DD_HHMMSS[_Title].md
LEGACY_FILENAME_REGEX = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{6})(?:_(.+))?\.md$")


def sanitize_title(title: str) -> str:
    """Converts non-alphanumeric characters in a title to underscores for safe filenames."""
    return "".join(c if c.isalnum() else "_" for c in title).strip("_")


def parse_frontmatter(file_content: str) -> tuple[dict, str]:
    """
    Separates YAML frontmatter metadata from the markdown body.
    Returns (metadata_dict, clean_body).
    """
    match = FRONTMATTER_REGEX.match(file_content)
    if not match:
        return {}, file_content

    raw_yaml = match.group(1).strip()
    body = match.group(2)

    metadata = {}
    current_list_key = None

    for line in raw_yaml.splitlines():
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Parse list items (e.g., timestamps under 'edits')
        if line_stripped.startswith("- ") and current_list_key:
            item_val = line_stripped[2:].strip().strip('"\'')
            metadata[current_list_key].append(item_val)
            continue

        # Parse key-value pairs
        if ":" in line_stripped:
            key, val = line_stripped.split(":", 1)
            key = key.strip()
            val_stripped = val.strip()
            if val_stripped == "[]":
                metadata[key] = []
                current_list_key = key
            elif val_stripped == "" and key == "edits":
                metadata[key] = []
                current_list_key = key
            else:
                metadata[key] = val_stripped.strip('"\'')
                current_list_key = None

    return metadata, body


def inject_frontmatter(body: str, metadata: dict) -> str:
    """
    Prepends standardized YAML frontmatter metadata to the top of a markdown entry.
    """
    lines = ["---"]
    for key, value in metadata.items():
        if isinstance(value, list):
            if not value:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                for item in value:
                    lines.append(f"  - {item}")
        else:
            lines.append(f"{key}: {value}")
    lines.append("---")
    lines.append("")
    return "\n".join(lines) + body.strip() + "\n"


def parse_filename(filename: str) -> tuple[str, str, int, str]:
    """
    Parses an entry filename and returns (date_str, title, index, legacy_time_str).
    Supports both new (YYYY-MM-DD[_Title][_N].md) and legacy formats.
    """
    # 1. Check legacy format: YYYY-MM-DD_HHMMSS[_Title].md
    legacy_match = LEGACY_FILENAME_REGEX.match(filename)
    if legacy_match:
        date_str = legacy_match.group(1)
        time_str = legacy_match.group(2)
        raw_title = legacy_match.group(3) or ""
        return date_str, raw_title.replace("_", " "), 1, time_str

    # 2. Check new format without title: YYYY-MM-DD.md
    m = re.match(r"^(\d{4}-\d{2}-\d{2})\.md$", filename)
    if m:
        return m.group(1), "", 1, None

    # 3. Check new format without title but with duplicate index: YYYY-MM-DD_(\d+)\.md
    m = re.match(r"^(\d{4}-\d{2}-\d{2})_(\d+)\.md$", filename)
    if m:
        return m.group(1), "", int(m.group(2)), None

    # 4. Check new format with title and optional duplicate index: YYYY-MM-DD_(.+)\.md
    m = re.match(r"^(\d{4}-\d{2}-\d{2})_(.+)\.md$", filename)
    if m:
        date_str = m.group(1)
        rest = m.group(2)
        idx_match = re.search(r"^(.*)_(\d+)$", rest)
        if idx_match and int(idx_match.group(2)) >= 2:
            raw_title = idx_match.group(1)
            index = int(idx_match.group(2))
        else:
            raw_title = rest
            index = 1
        return date_str, raw_title.replace("_", " "), index, None

    return None, "", 1, None


def build_indexed_filename(date_str: str, title: str = "", index: int = 1) -> str:
    """
    Constructs a filename from a locked date, optional title, and duplicate index:
    'YYYY-MM-DD.md', 'YYYY-MM-DD_2.md', 'YYYY-MM-DD_Title.md', or 'YYYY-MM-DD_Title_2.md'.
    """
    safe_title = sanitize_title(title)
    idx_suffix = f"_{index}" if index > 1 else ""

    if safe_title:
        return f"{date_str}_{safe_title}{idx_suffix}.md"
    return f"{date_str}{idx_suffix}.md"


def get_unique_filename(date_str: str, title: str = "", current_filename: str = None) -> str:
    """
    Calculates a unique filename for a given date, resolving same-day collisions
    by appending an incremental counter (_2, _3, etc.).
    """
    entries_dir = config.get_entries_dir()
    index = 1
    while True:
        candidate = build_indexed_filename(date_str, title, index)
        if candidate == current_filename:
            return candidate
        if not os.path.exists(os.path.join(entries_dir, candidate)):
            return candidate
        index += 1


def format_archive_label(entry: dict) -> str:
    """
    Formats an entry into an archive list label:
    'YYYY-MM-DD', 'YYYY-MM-DD #2', 'YYYY-MM-DD | Title', or 'YYYY-MM-DD #2 | Title'.
    Preserves the exact database title (including punctuation) when available.
    """
    filename = entry.get("filename", "")
    date_str, parsed_title, index, _ = parse_filename(filename)

    if not date_str:
        date_str = entry.get("date_created", "Unknown Date")

    db_title = entry.get("title")
    title = db_title if db_title is not None else parsed_title

    idx_part = f" #{index}" if index > 1 else ""
    title_part = f" | {title}" if title else ""
    base_label = f"{date_str}{idx_part}{title_part}"

    tags = entry.get("tags", "")
    if tags:
        return f"{base_label}\n{tags}"
    return base_label


def read_markdown(filename: str) -> str:
    """
    Reads markdown content from disk and strips frontmatter metadata,
    returning clean body prose for the editor, preview, and AI engine.
    """
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        with open(full_path, "r", encoding="utf-8") as f:
            _, body = parse_frontmatter(f.read())
            return body
    return None


def read_markdown_with_metadata(filename: str) -> tuple[dict, str]:
    """Reads both metadata and clean body prose from a markdown file."""
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        with open(full_path, "r", encoding="utf-8") as f:
            return parse_frontmatter(f.read())
    return {}, None


def write_markdown_atomic(target_filename: str, content: str, old_filename: str = None):
    """
    Atomically writes markdown content to disk using a temporary file swap.
    Removes the old file only after the new file is safely committed.
    """
    entries_dir = config.get_entries_dir()
    new_full_path = os.path.join(entries_dir, target_filename)
    temp_full_path = new_full_path + ".tmp"

    with open(temp_full_path, "w", encoding="utf-8") as f:
        f.write(content)

    os.replace(temp_full_path, new_full_path)

    if old_filename and old_filename != target_filename:
        old_full_path = os.path.join(entries_dir, old_filename)
        if os.path.exists(old_full_path):
            os.remove(old_full_path)


def delete_markdown(filename: str):
    """Deletes a markdown file from disk if it exists."""
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        os.remove(full_path)


def list_markdown_files() -> list[str]:
    """Returns a chronologically sorted list of all .md files in the data directory."""
    entries_dir = config.get_entries_dir()
    if not os.path.exists(entries_dir):
        return []
    return sorted([f for f in os.listdir(entries_dir) if f.endswith(".md")])