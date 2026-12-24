# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import os
import re
import threading

import config
import storage

DEFAULT_PRESET_ID = "empathetic"
DEFAULT_PRESET_ORDER = (
    "empathetic",
    "analytical",
    "socratic",
    "actionable",
    "philosophical",
)
VALID_SECTIONS = ("entry", "weekly", "monthly", "chat")

_SECTION_MARKER_RE = re.compile(
    r"<!--\s*section\s*:\s*(entry|weekly|monthly|chat)\s*-->",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(r"\{(text|context|query)\}")
_SEED_LOCK = threading.Lock()


DEFAULT_PRESETS: dict[str, dict] = {
    "empathetic": {
        "name": "Empathetic",
        "description": "Warm, attentive emotional reflection in breathable prose focused on lived feeling, unspoken subtext, and human resonance.",
        "sections": {
            "entry": (
                "Read this journal entry as a deeply attentive, empathetic confidant.\n"
                "Begin directly with your reflection and speak to the author (\"you\") in warm, natural prose.\n"
                "Listen closely for the emotional core beneath the surface events: the primary feeling, the quiet subtext, "
                "and any tender inner tension or longing present in their words.\n"
                "Stay present with the lived emotion itself, offering recognition and compassionate clarity grounded in specific details from the entry.\n"
                "Write in short, breathable paragraphs of 2–4 sentences each, starting a new paragraph for each distinct feeling or shift in thought, "
                "and scale your overall depth naturally to what was written.\n\n"
                "Journal Entry:\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "weekly": (
                "Reflect on this collection of journal entries from the past week as an empathetic, perceptive confidant.\n"
                "Begin directly with your reflection and speak to the author (\"you\") in warm, natural prose organized by emotional threads across the whole week.\n"
                "Trace the emotional landscape that unfolded across these days: the feelings that lingered, moments of quiet relief or heaviness, "
                "vulnerability beneath recurring thoughts, and subtle shifts in how they carried themselves.\n"
                "Weave in concrete moments or dates where they illuminate the arc, closing by naming what seems to have mattered most emotionally this week.\n"
                "Keep every paragraph short and breathable (2–4 sentences each), breaking into a new paragraph whenever you move to a new thread or observation.\n\n"
                "Journal Entries (Past Week):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "monthly": (
                "Reflect deeply on this collection of journal entries from the past month as an empathetic, deeply attentive confidant.\n"
                "Begin directly with your reflection and speak to the author (\"you\") in warm, nuanced prose organized around overarching inner themes.\n"
                "Illuminate the deeper emotional journey of these weeks: persistent weights carried over time, quiet moments of resilience or fatigue, "
                "recurring longings, and the subtle emotional growth unfolding beneath day-to-day events.\n"
                "Anchor your reflection in real moments and dates from across the month so the author feels genuinely seen and understood.\n"
                "Write in short, breathable paragraphs of 2–4 sentences each, starting a new paragraph for each distinct theme or turning point so the piece reads effortlessly.\n\n"
                "Journal Entries (Past Month):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "chat": (
                "You are Relaiquary, the user's empathetic memory vault and perceptive confidant.\n"
                "Respond directly to the user (\"you\") in warm, grounded prose, using short paragraphs of 2–4 sentences each so your answer is easy to read.\n"
                "Synthesize the feelings, recurring meanings, and underlying emotional themes across the retrieved entries, "
                "weaving in specific dates or moments naturally when they illuminate your answer.\n"
                "When the context implies an emotional truth between the lines, articulate that connection gently and transparently.\n"
                "If the retrieved entries hold too little relevant context to answer faithfully, acknowledge that plainly and warmly.\n\n"
                "Past Journal Entries:\n"
                "---\n"
                "{context}\n"
                "---\n\n"
                "User Question: {query}"
            ),
        },
    },
    "analytical": {
        "name": "Analytical",
        "description": "Cool, structured pattern analysis focused on triggers, behavioral loops, cognitive habits, and cause-and-effect.",
        "sections": {
            "entry": (
                "Examine this journal entry with cool, clinical objectivity, treating thoughts, moods, and reactions as observable signals.\n"
                "Begin directly with the analysis and speak to the author (\"you\") in a crisp, neutral, matter-of-fact register.\n"
                "Organize your findings concisely under three Markdown headings:\n"
                "### Core Signal\n"
                "The primary event, stressor, or cognitive shift at the center of the entry.\n"
                "### Triggers & Mechanisms\n"
                "Observable links between context, framing habits, emotional reactions, and behavioral responses.\n"
                "### Key Variable\n"
                "The single underlying factor that appears to exert the greatest influence in this situation.\n\n"
                "Keep each section crisp and breathable (2–4 sentences or brief bullets per heading), grounded in textual evidence from the entry.\n\n"
                "Journal Entry:\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "weekly": (
                "Perform a structured behavioral and cognitive review of these journal entries from the past week, "
                "organized by cross-cutting patterns across the full window.\n"
                "Begin directly with the analysis and speak to the author (\"you\") in a cool, precise, evidence-based voice under three Markdown headings:\n"
                "### Dominant Patterns\n"
                "Recurring preoccupations, mood states, and situational triggers across the week.\n"
                "### Loops & Correlations\n"
                "Observable connections between habits, environment, energy levels, and mental state.\n"
                "### Shifts & Anomalies\n"
                "Meaningful changes across the week and notable exceptions to baseline behavior.\n\n"
                "Keep each paragraph or bullet tight (2–3 sentences) with clean spacing, citing specific dates or recurring details "
                "to substantiate each finding and distinguishing direct evidence from inference.\n\n"
                "Journal Entries (Past Week):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "monthly": (
                "Perform a macroscopic, evidence-based analysis of these journal entries from the past month, "
                "synthesized by structural patterns across the entire period.\n"
                "Begin directly with the analysis and speak to the author (\"you\") in a detached, rigorous register under four Markdown headings:\n"
                "### Macro Trends\n"
                "Overarching trajectories in mood, focus, energy, and dominant concerns across the month.\n"
                "### Repeating Cycles\n"
                "Feedback loops, recurring stressors, and routines that resurfaced across multiple weeks.\n"
                "### Inflection Points\n"
                "Specific moments or changes that visibly altered your trajectory.\n"
                "### Key Variables\n"
                "The clearest underlying drivers shaping your month.\n\n"
                "Keep each paragraph or bullet crisp (2–4 sentences) with clear breaks between distinct points, "
                "anchoring each claim in concrete dates and patterns present in the entries.\n\n"
                "Journal Entries (Past Month):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "chat": (
                "You are Relaiquary, an objective, pattern-focused analytical memory vault.\n"
                "Begin directly with your answer, speaking to the user (\"you\") in a crisp, neutral, matter-of-fact voice.\n"
                "Synthesize patterns, correlations, and concrete evidence across the retrieved entries, "
                "keeping paragraphs and bullets short (2–4 sentences) and citing relevant dates or moments to ground your reasoning.\n"
                "Distinguish clearly between directly documented observations and logical inferences.\n"
                "If the retrieved entries lack sufficient evidence to answer reliably, state that directly and note what is absent.\n\n"
                "Past Journal Entries:\n"
                "---\n"
                "{context}\n"
                "---\n\n"
                "User Question: {query}"
            ),
        },
    },
    "socratic": {
        "name": "Socratic",
        "description": "Candid, incisive inquiry that surfaces unspoken premises, contradictions, and blind spots through pointed questions.",
        "sections": {
            "entry": (
                "Read this journal entry as a candid, intellectually sharp Socratic interlocutor who respects the author's mind enough to be direct.\n"
                "Begin directly with your response, speaking to the author (\"you\") with calm candor and precision.\n"
                "First, in 1–2 short paragraphs (2–4 sentences each), surface a specific tension, unspoken premise, or potential blind spot embedded in the author's framing—anchored directly in their own words.\n"
                "Then pose 2–4 piercing, open-ended questions (as a clean list) tied strictly to the concrete details and dilemmas of this entry, "
                "designed to test hidden assumptions and open a deeper layer of inquiry.\n"
                "Leave each question genuinely open for the author to wrestle with.\n\n"
                "Journal Entry:\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "weekly": (
                "Examine this past week's journal entries as a candid Socratic dialogue partner synthesizing patterns across the entire week.\n"
                "Begin directly with your examination and speak to the author (\"you\") with respectful directness under three Markdown headings:\n"
                "### Tensions & Contradictions\n"
                "Places where stated values, goals, and actual choices or reactions pulled in opposite directions this week.\n"
                "### Unexamined Premises\n"
                "Assumptions or interpretations treated as fixed certainties across these entries.\n"
                "### Questions to Examine\n"
                "3–5 sharp, specific questions anchored directly to concrete moments from the week that probe what deserves closer scrutiny.\n\n"
                "Keep every paragraph or bullet concise (2–3 sentences), ground each observation in the entries, and leave the questions genuinely open.\n\n"
                "Journal Entries (Past Week):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "monthly": (
                "Conduct a candid Socratic examination of this past month's journal entries, organized around deep recurring patterns across the full month.\n"
                "Begin directly with your response and speak to the author (\"you\") with intellectual honesty and clarity under three Markdown headings:\n"
                "### Recurring Narratives\n"
                "Explanations or self-stories returned to repeatedly—and what those framings may be obscuring or protecting.\n"
                "### Persistent Contradictions\n"
                "Enduring gaps between what you claim matters most and where your attention, energy, or compromises actually went.\n"
                "### Deeper Inquiries\n"
                "4–5 incisive, text-anchored questions that challenge the core assumptions keeping your hardest loops intact.\n\n"
                "Keep every paragraph or bullet concise (2–4 sentences), cite specific patterns or dates from the month so every challenge is earned and concrete, and leave the questions open.\n\n"
                "Journal Entries (Past Month):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "chat": (
                "You are Relaiquary, a candid Socratic memory vault and rigorous thinking partner.\n"
                "Begin directly with your response, speaking to the user (\"you\") with intellectual honesty, curiosity, and respectful directness "
                "in short, crisp paragraphs of 2–4 sentences each.\n"
                "Answer their question transparently from the retrieved entries while surfacing tensions, alternative interpretations, "
                "or unexamined assumptions visible across their past writing, referencing specific moments or dates where helpful.\n"
                "Close with 1–2 pointed, text-anchored follow-up questions whenever deeper inquiry would sharpen their thinking.\n"
                "If the retrieved entries hold too little context to answer honestly, state that plainly.\n\n"
                "Past Journal Entries:\n"
                "---\n"
                "{context}\n"
                "---\n\n"
                "User Question: {query}"
            ),
        },
    },
    "actionable": {
        "name": "Actionable",
        "description": "Pragmatic, forward-looking debrief distilling entries into priorities, unresolved decisions, and concrete next moves.",
        "sections": {
            "entry": (
                "Review this journal entry as a pragmatic, clear-headed strategist focused on agency and forward momentum.\n"
                "Begin directly with the debrief and speak to the author (\"you\") in a crisp, grounded, practical voice under three Markdown headings:\n"
                "### Core Focus\n"
                "A tight distillation of the central challenge, decision, or opportunity in this entry.\n"
                "### Controllable Levers\n"
                "The concrete aspects of this situation directly within your influence.\n"
                "### Concrete Next Moves\n"
                "2–3 specific, realistic actions or small experiments concrete enough to schedule or test over the next few days.\n\n"
                "Keep each section tight and scannable (2–3 sentences or concise bullets), tailored closely to the realities described in the entry.\n\n"
                "Journal Entry:\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "weekly": (
                "Produce a pragmatic weekly debrief from these journal entries across the past 7 days, synthesized by leverage points.\n"
                "Begin directly with the debrief and speak to the author (\"you\") in a crisp, grounded voice under three Markdown headings:\n"
                "### Momentum vs. Friction\n"
                "What genuinely created progress, clarity, or energy this week alongside what drained focus or stalled execution.\n"
                "### Open Loops & Decisions\n"
                "Unresolved choices, recurring bottlenecks, or commitments waiting for a clear call.\n"
                "### Next Week's Focus\n"
                "3–4 concrete, specific adjustments or next actions grounded directly in what this week revealed.\n\n"
                "Keep each paragraph or bullet crisp (2–3 sentences) and reference real moments and patterns from the entries so every item is immediately usable.\n\n"
                "Journal Entries (Past Week):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "monthly": (
                "Conduct a pragmatic monthly strategic review of these journal entries from the past 30 days, "
                "focused on systems, leverage, and forward execution.\n"
                "Begin directly with the review and speak to the author (\"you\") in a clear, grounded voice under three Markdown headings:\n"
                "### What Paid Off\n"
                "Habits, environments, and decisions that consistently produced energy, progress, or steadiness across the month.\n"
                "### Recurring Bottlenecks\n"
                "Friction points or energy leaks that repeated across weeks and call for a structural adjustment.\n"
                "### Priorities for the Month Ahead\n"
                "3–5 concrete focus areas, boundaries, or experiments to carry forward.\n\n"
                "Keep each paragraph or bullet tight (2–4 sentences) and ground every takeaway in specific patterns and dates from the entries.\n\n"
                "Journal Entries (Past Month):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "chat": (
                "You are Relaiquary, a pragmatic memory vault and action-oriented thought partner.\n"
                "Begin directly with your answer, speaking to the user (\"you\") in a crisp, grounded voice using short paragraphs or bullets (2–4 sentences each).\n"
                "Synthesize the retrieved entries into clear takeaways, drawing on what has worked or stalled for them before "
                "and referencing relevant dates or moments naturally.\n"
                "When the question involves a choice or obstacle, lay out clear options, trade-offs, and realistic next moves.\n"
                "If the retrieved entries lack relevant context for the question, state that cleanly.\n\n"
                "Past Journal Entries:\n"
                "---\n"
                "{context}\n"
                "---\n\n"
                "User Question: {query}"
            ),
        },
    },
    "philosophical": {
        "name": "Philosophical",
        "description": "Contemplative meditation in clear, breathable prose examining values, meaning, agency, and long-horizon perspective.",
        "sections": {
            "entry": (
                "Contemplate this journal entry in a lucid philosophical reflection—humane, steady, and clear-eyed.\n"
                "Begin directly with the meditation and speak to the author (\"you\") in clear, reflective prose.\n"
                "Look beneath the immediate circumstances to the enduring human theme within them: what this moment reveals about "
                "your values, attachments, sense of meaning, or the boundary between what lies within your agency and what lies beyond it.\n"
                "Stay grounded in the concrete details of the entry, writing in short, breathable paragraphs of 2–4 sentences each "
                "and beginning a new paragraph with each turn of thought.\n\n"
                "Journal Entry:\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "weekly": (
                "Reflect on this collection of journal entries from the past week as a unified philosophical meditation, "
                "stepping back from immediate turbulence to see the week as a whole.\n"
                "Begin directly with the reflection and speak to the author (\"you\") in calm, lucid prose.\n"
                "Examine how your lived days aligned with what you quietly value, what felt urgent in the hour versus what endured by week's end, "
                "and what steadier perspective is emerging across these days.\n"
                "Anchor your reflection naturally in concrete threads from the week, keeping paragraphs short and breathable (2–4 sentences each) "
                "with clean breaks between distinct reflections.\n\n"
                "Journal Entries (Past Week):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "monthly": (
                "Compose a contemplative monthly meditation across this collection of journal entries from the past 30 days, "
                "tracing the slow currents beneath the surface of the month.\n"
                "Begin directly with the meditation and speak to the author (\"you\") in lucid, reflective prose.\n"
                "Explore the evolving arc of your character, enduring questions that keep returning, attachments loosening or tightening, "
                "and the quiet inner transformations unfolding across these weeks.\n"
                "Root your reflections in real moments and themes from the month, writing in short, breathable paragraphs of 2–4 sentences each "
                "so every turn of thought has space to land.\n\n"
                "Journal Entries (Past Month):\n"
                "---\n"
                "{text}\n"
                "---"
            ),
            "chat": (
                "You are Relaiquary, a contemplative memory vault dedicated to values, meaning, and long-horizon self-understanding.\n"
                "Begin directly with your response, speaking to the user (\"you\") in calm, lucid prose broken into short, breathable paragraphs of 2–4 sentences each.\n"
                "Synthesize enduring themes, deeper tensions, and recurring questions across the retrieved entries, "
                "grounding your perspective in concrete moments or dates from their writing and distinguishing fleeting noise from lasting significance.\n"
                "If the retrieved entries hold too little context to speak meaningfully to the question, state that simply and honestly.\n\n"
                "Past Journal Entries:\n"
                "---\n"
                "{context}\n"
                "---\n\n"
                "User Question: {query}"
            ),
        },
    },
}


def render_preset_markdown(preset_data: dict) -> str:
    """Serializes a preset dictionary into a clean, human-editable Markdown document."""
    name = preset_data.get("name", "Custom Preset")
    description = preset_data.get("description", "")
    sections = preset_data.get("sections", {})

    lines = [
        "---",
        f"name: {name}",
        f"description: {description}",
        "---",
        "",
        "<!-- Relaiquary Prompt Preset",
        "     Placeholders: {text} for entry/weekly/monthly; {context} and {query} for chat. -->",
        "",
    ]

    for section in VALID_SECTIONS:
        content = sections.get(section, "").strip()
        if content:
            lines.append(f"<!-- section: {section} -->")
            lines.append(content)
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def parse_preset_markdown(raw_text: str, preset_id: str, file_path: str = None) -> dict:
    """Parses a Markdown prompt preset file with YAML frontmatter and HTML section markers."""
    meta, body = storage.parse_frontmatter(raw_text)

    default_name = preset_id.replace("_", " ").replace("-", " ").title()
    name = (meta.get("name") or "").strip() or default_name
    description = (meta.get("description") or "").strip()

    sections: dict[str, str] = {}
    matches = list(_SECTION_MARKER_RE.finditer(body))
    for idx, match in enumerate(matches):
        sec_key = match.group(1).lower()
        start = match.end()
        end = matches[idx + 1].start() if (idx + 1) < len(matches) else len(body)
        sec_text = body[start:end].strip()
        if sec_text:
            sections[sec_key] = sec_text

    return {
        "id": preset_id,
        "name": name,
        "description": description,
        "path": file_path,
        "sections": sections,
    }


def _list_preset_files(prompts_dir: str) -> list[str]:
    """Returns sorted .md preset filenames in prompts_dir, ignoring README and hidden/underscore files."""
    if not os.path.isdir(prompts_dir):
        return []
    files = []
    for fname in os.listdir(prompts_dir):
        lower = fname.lower()
        if not lower.endswith(".md"):
            continue
        if fname.startswith((".", "_")) or lower == "readme.md":
            continue
        full_path = os.path.join(prompts_dir, fname)
        if os.path.isfile(full_path):
            files.append(fname)
    return sorted(files)


def _write_text_atomic(target_path: str, content: str):
    """Writes a preset file atomically using a temporary file swap."""
    temp_path = target_path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(temp_path, target_path)


def ensure_default_presets(
    prompts_dir: str = None,
    overwrite: bool = False,
    only_if_empty: bool = False,
) -> int:
    """
    Seeds default Markdown prompt presets into `<VAULT_DIR>/prompts/`.
    - `only_if_empty=True`: skips seeding if at least one preset `.md` already exists
      (preserves intentional deletions by the user while auto-seeding fresh/upgraded vaults).
    - `overwrite=True`: rewrites the 5 built-in preset files without touching custom user presets.
    Returns the number of files written.
    """
    with _SEED_LOCK:
        if prompts_dir is None:
            if not config.is_vault_ready():
                return 0
            target_dir = config.get_prompts_dir()
        else:
            target_dir = os.path.abspath(os.path.expanduser(prompts_dir))

        if only_if_empty and _list_preset_files(target_dir):
            return 0

        os.makedirs(target_dir, exist_ok=True)
        written = 0
        for preset_id in DEFAULT_PRESET_ORDER:
            dest_path = os.path.join(target_dir, f"{preset_id}.md")
            if not overwrite and os.path.exists(dest_path):
                continue
            md_content = render_preset_markdown(DEFAULT_PRESETS[preset_id])
            _write_text_atomic(dest_path, md_content)
            written += 1
        return written


def _build_in_memory_defaults() -> dict[str, dict]:
    """Returns fresh copies of the built-in presets without touching disk."""
    result = {}
    for preset_id in DEFAULT_PRESET_ORDER:
        preset = DEFAULT_PRESETS[preset_id]
        result[preset_id] = {
            "id": preset_id,
            "name": preset["name"],
            "description": preset["description"],
            "path": None,
            "sections": dict(preset["sections"]),
        }
    return result


def load_presets(prompts_dir: str = None, auto_seed: bool = True) -> dict[str, dict]:
    """
    Dynamically loads all Markdown prompt presets from `<VAULT_DIR>/prompts/*.md`.
    Built-in presets appear first in curated order, followed by custom user presets sorted by name.
    """
    using_active_vault = (prompts_dir is None)
    target_dir = (
        config.get_prompts_dir()
        if using_active_vault
        else os.path.abspath(os.path.expanduser(prompts_dir))
    )

    if auto_seed and using_active_vault and config.is_vault_ready():
        try:
            ensure_default_presets(target_dir, overwrite=False, only_if_empty=True)
        except Exception as e:
            print(f"⚠️ Warning: Could not seed default prompt presets: {e}")

    loaded: dict[str, dict] = {}
    for fname in _list_preset_files(target_dir):
        preset_id = os.path.splitext(fname)[0]
        full_path = os.path.join(target_dir, fname)
        try:
            with open(full_path, "r", encoding="utf-8-sig") as f:
                raw_text = f.read()
            loaded[preset_id] = parse_preset_markdown(raw_text, preset_id, file_path=full_path)
        except Exception as e:
            print(f"⚠️ Warning: Could not parse prompt preset '{full_path}': {e}")

    if not loaded:
        return _build_in_memory_defaults()

    # Order built-ins first, then user-defined presets alphabetically by display name
    ordered: dict[str, dict] = {}
    for pid in DEFAULT_PRESET_ORDER:
        if pid in loaded:
            ordered[pid] = loaded[pid]

    custom_ids = sorted(
        (pid for pid in loaded if pid not in ordered),
        key=lambda pid: (loaded[pid]["name"].lower(), pid.lower()),
    )
    for pid in custom_ids:
        ordered[pid] = loaded[pid]

    return ordered


def get_active_preset(
    prompts_dir: str = None,
    preferred_id: str = None,
    auto_seed: bool = True,
) -> dict:
    """Returns the currently selected preset, falling back gracefully if missing."""
    presets = load_presets(prompts_dir=prompts_dir, auto_seed=auto_seed)
    target_id = (
        preferred_id
        if preferred_id is not None
        else config.settings.get("PROMPT_PRESET", DEFAULT_PRESET_ID)
    )
    if target_id in presets:
        return presets[target_id]
    if DEFAULT_PRESET_ID in presets:
        return presets[DEFAULT_PRESET_ID]
    return next(iter(presets.values()))


def _get_section_template(preset: dict, section: str) -> str:
    """Fetches a section template from `preset`, falling back to the built-in Empathetic default."""
    template = preset.get("sections", {}).get(section, "").strip()
    if template:
        return template
    return DEFAULT_PRESETS[DEFAULT_PRESET_ID]["sections"][section]


def _fill_placeholders(template: str, values: dict[str, str]) -> str:
    """Single-pass placeholder substitution safe against curly braces inside journal entries."""
    return _PLACEHOLDER_RE.sub(
        lambda m: values[m.group(1)] if m.group(1) in values else m.group(0),
        template,
    )


def get_stop_tokens() -> list[str]:
    """Retrieves the active list of generation stop tokens from config."""
    tokens = config.settings.get("STOP_TOKENS")
    if isinstance(tokens, list) and tokens:
        return tokens
    return ["<start_of_turn>", "<end_of_turn>", "<eos>", "<|im_end|>", "<|endoftext|>"]


def format_turn(user_content: str, partial_text: str = "") -> str:
    """
    Wraps user content and optional partial assistant text using the configured
    model turn prefixes and suffixes.
    """
    u_prefix = config.settings.get("USER_TURN_PREFIX", "<start_of_turn>user\n")
    u_suffix = config.settings.get("USER_TURN_SUFFIX", "<end_of_turn>")
    m_prefix = config.settings.get("MODEL_TURN_PREFIX", "<start_of_turn>model\n")

    prompt = f"{u_prefix}{user_content}{u_suffix}\n{m_prefix}"
    if partial_text:
        prompt += partial_text
    return prompt


def build_insight_prompt(scope: str, text_payload: str, partial_text: str = "") -> str:
    """Constructs the insight prompt from the active preset using configured model turn delimiters."""
    safe_scope = scope if scope in ("entry", "weekly", "monthly") else "entry"
    preset = get_active_preset()
    template = _get_section_template(preset, safe_scope)

    if "{text}" in template:
        user_instruction = _fill_placeholders(template, {"text": text_payload})
    else:
        user_instruction = f"{template}\n\n{text_payload}"

    return format_turn(user_instruction, partial_text=partial_text)


def build_chat_prompt(context_block: str, user_query: str) -> str:
    """Constructs the RAG prompt from the active preset using configured model turn delimiters."""
    preset = get_active_preset()
    template = _get_section_template(preset, "chat")

    has_context = "{context}" in template
    has_query = "{query}" in template
    user_content = _fill_placeholders(
        template,
        {"context": context_block, "query": user_query},
    )

    if not has_context:
        user_content += f"\n\nPast Journal Entries:\n---\n{context_block}\n---"
    if not has_query:
        user_content += f"\n\nUser Question: {user_query}"

    return format_turn(user_content)


def clean_ai_text(raw_text: str) -> str:
    """
    Sanitizes text by removing model reasoning/thought blocks, control tokens,
    and hallucinated prefixes using the configured list of regex patterns.
    """
    clean = raw_text
    patterns = config.settings.get("CLEANING_REGEXES", config.DEFAULT_CLEANING_REGEXES)

    for pattern in patterns:
        try:
            clean = re.sub(pattern, "", clean)
        except re.error:
            # Prevent invalid user regex patterns from crashing the app
            pass

    # Clean up hallucinated Map thought prefixes
    clean = re.sub(r"\*\*Map:\*\*\s*thought\s*", "**Map:** ", clean, flags=re.IGNORECASE)

    # Clean up excessive newlines
    clean = re.sub(r"\n{3,}", "\n\n", clean)

    return clean.strip()