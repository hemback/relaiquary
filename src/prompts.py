# Copyright (c) 2026 Hemback (hemback.com)
# SPDX-License-Identifier: Apache-2.0

import re
import config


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
    """Constructs the insight prompt using configured model turn delimiters."""
    instructions = {
        "entry": (
            "Analyze this single journal entry. Provide thoughtful, empathetic psychological "
            f'insight about the core emotion, subtext, or conflict within it.\nEntry: "{text_payload}"'
        ),
        "weekly": (
            "You are analyzing a collection of journal entries written over the PAST WEEK. "
            "Synthesize the emotional arc, recurring thoughts, behavioral habits, and notable shifts across these days:\n\n"
            f"{text_payload}\n\n"
            "Provide a structured, insightful weekly synthesis speaking directly to the author."
        ),
        "monthly": (
            "You are analyzing a collection of journal entries written over the PAST MONTH. "
            "Identify macroscopic themes, persistent dilemmas, emotional evolutions, and overarching personal growth:\n\n"
            f"{text_payload}\n\n"
            "Provide a deep, overarching monthly thematic synthesis speaking directly to the author."
        )
    }
    user_instruction = instructions.get(scope, instructions["entry"])
    return format_turn(user_instruction, partial_text=partial_text)


def build_chat_prompt(context_block: str, user_query: str) -> str:
    """Constructs the RAG prompt for conversing with the vault using configured model turn delimiters."""
    user_content = f"""You are Relaiquary, the user's personal "psychic map" and empathetic memory vault. 
Your goal is to provide insightful, psychological, and thematic analysis based on their past journal entries.

CRITICAL INSTRUCTIONS:
1. Do NOT just copy and paste the text. Synthesize the emotions and underlying themes.
2. Speak directly to the user (e.g., "You mentioned feeling...", "It seems like...").
3. Answer their question thoughtfully based on the context. 
4. If the context hints at an answer but doesn't state it outright, draw a logical, empathetic conclusion.
5. If the entries are completely unrelated to the question, gently say that you don't have enough context in the vault yet.

Past Journal Entries (Your Context):
{context_block}

User Question: {user_query}"""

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