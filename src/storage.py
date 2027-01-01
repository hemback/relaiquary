# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import json
import os
import re
from datetime import datetime

import config

# Strict regex matching YAML frontmatter at the very start of a file
FRONTMATTER_REGEX = re.compile(r"^---\r?\n(.*?)\r?\n---(?:\r?\n(.*))?$", re.DOTALL)


def normalize_iso_date(value: str | None) -> str | None:
    """Validates and returns a strict 'YYYY-MM-DD' date string, or None if invalid."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if len(cleaned) != 10:
        return None
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
        return cleaned
    except ValueError:
        return None


def sanitize_title(title: str, max_length: int = 80) -> str:
    """Converts non-alphanumeric characters to underscores and caps length for safe filenames."""
    cleaned = re.sub(r"_+", "_", "".join(c if c.isalnum() else "_" for c in title)).strip("_")
    return cleaned[:max_length].rstrip("_")


def _quote_yaml(value) -> str:
    """Double-quotes YAML scalars when needed (e.g. '#journal' or titles with ': ')."""
    text = str(value)
    if text and (
        text[0] in "#-?:,[]{}&*!|>'\"%@`"
        or ": " in text
        or " #" in text
        or '"' in text
        or "\\" in text
    ):
        return json.dumps(text, ensure_ascii=False)
    return text


def _unquote_yaml(val: str) -> str:
    """Unquotes a YAML scalar string."""
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            pass
    return val.strip('"\'')


def parse_frontmatter(file_content: str) -> tuple[dict, str]:
    """
    Separates YAML frontmatter metadata from the markdown body.
    Returns (metadata_dict, clean_body).
    """
    text = file_content.lstrip("\ufeff")
    match = FRONTMATTER_REGEX.match(text)
    if not match:
        return {}, text

    raw_yaml = match.group(1).strip()
    body = (match.group(2) or "").lstrip("\r\n")

    metadata = {}
    current_list_key = None

    for line in raw_yaml.splitlines():
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Parse list items (e.g., timestamps under 'edits')
        if line_stripped.startswith("- ") and current_list_key:
            metadata[current_list_key].append(_unquote_yaml(line_stripped[2:].strip()))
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
                metadata[key] = _unquote_yaml(val_stripped)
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
                    lines.append(f"  - {_quote_yaml(item)}")
        elif value == "":
            lines.append(f"{key}:")
        else:
            lines.append(f"{key}: {_quote_yaml(value)}")
    lines.append("---")
    lines.append("")

    clean_body = body.lstrip("\r\n").rstrip()
    if clean_body:
        return "\n".join(lines) + "\n" + clean_body + "\n"
    return "\n".join(lines)


def build_indexed_filename(date_str: str, title: str = "", index: int = 1) -> str:
    """
    Constructs a human-readable filename from a date, optional title, and duplicate index:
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


def format_archive_label(entry: dict, same_day_index: int = 1) -> str:
    """
    Formats an entry into an archive list label strictly from metadata:
    'YYYY-MM-DD', 'YYYY-MM-DD #2', 'YYYY-MM-DD | Title', or 'YYYY-MM-DD #2 | Title'.
    """
    date_str = entry.get("entry_date") or "Unknown Date"
    title = (entry.get("title") or "").strip()

    idx_part = f" #{same_day_index}" if same_day_index > 1 else ""
    title_part = f" | {title}" if title else ""
    base_label = f"{date_str}{idx_part}{title_part}"

    tags = (entry.get("tags") or "").strip()
    if tags:
        return f"{base_label}\n{tags}"
    return base_label


def get_file_mtime_iso(filename: str) -> tuple[str, str]:
    """
    Returns (YYYY-MM-DD, YYYY-MM-DD HH:MM:SS) from a file's last-modified time,
    falling back to the current clock if the file does not exist.
    """
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        dt = datetime.fromtimestamp(os.path.getmtime(full_path))
    else:
        dt = datetime.now()
    return dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m-%d %H:%M:%S")


def read_markdown(filename: str) -> str | None:
    """
    Reads markdown content from disk and strips frontmatter metadata,
    returning clean body prose for the editor, preview, and AI engine.
    """
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        with open(full_path, "r", encoding="utf-8-sig") as f:
            _, body = parse_frontmatter(f.read())
            return body.rstrip("\r\n")
    return None


def read_markdown_with_metadata(filename: str) -> tuple[dict, str | None]:
    """Reads both metadata and clean body prose from a markdown file."""
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        with open(full_path, "r", encoding="utf-8-sig") as f:
            meta, body = parse_frontmatter(f.read())
            return meta, body.rstrip("\r\n")
    return {}, None


def write_markdown_atomic(target_filename: str, content: str, old_filename: str = None):
    """
    Atomically writes markdown content to disk using a temporary file swap.
    Removes the old file only after the new file is safely committed.
    """
    entries_dir = config.get_entries_dir()
    new_full_path = os.path.join(entries_dir, target_filename)
    temp_full_path = new_full_path + ".tmp"

    with open(temp_full_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    os.replace(temp_full_path, new_full_path)

    if old_filename and old_filename != target_filename:
        old_full_path = os.path.join(entries_dir, old_filename)
        if os.path.exists(old_full_path) and not os.path.samefile(old_full_path, new_full_path):
            os.remove(old_full_path)


def delete_markdown(filename: str):
    """Deletes a markdown file from disk if it exists."""
    full_path = os.path.join(config.get_entries_dir(), filename)
    if os.path.exists(full_path):
        os.remove(full_path)


def list_markdown_files() -> list[str]:
    """Returns a sorted list of all .md files in the entries directory."""
    entries_dir = config.get_entries_dir()
    if not os.path.isdir(entries_dir):
        return []
    return sorted(
        f
        for f in os.listdir(entries_dir)
        if f.lower().endswith(".md") and os.path.isfile(os.path.join(entries_dir, f))
    )