"""
Intent-Aware Teacher Framing Layer.

Detects HOW the user is asking (simplify, compare, re-explain, define, general)
and generates a short 1-sentence teacher-style acknowledgement.

This layer affects TONE only, never FACTS.
Zero LLM calls — pure keyword matching for zero latency cost.
"""

import re

# ── Intent patterns ─────────────────────────────────────────────────

_INTENT_PATTERNS = {
    "simplify": {
        "patterns": [
            r"\bsimpl",       # simplify, simple, simply
            r"\beasy\b",
            r"\bbasic\b",
            r"\bplain\b",
            r"\blayman",
            r"\bbreak.{0,6}down",
            r"\beli5\b",
            r"\bin simple",
        ],
        "acknowledgements": [
            "Sure, let me break that down for you.",
            "Of course — here's a simpler explanation.",
            "Let me explain that in easier terms.",
        ],
    },
    "compare": {
        "patterns": [
            r"\bcompar",
            r"\bdifferen",
            r"\bvs\.?\b",
            r"\bversus\b",
            r"\bcontrast",
            r"\bhow.{0,10}differ",
        ],
        "acknowledgements": [
            "Good question — let me compare those for you.",
            "Let me highlight the key differences.",
        ],
    },
    "reexplain": {
        "patterns": [
            r"\bagain\b",
            r"\brepeat",
            r"\bone more",
            r"\bre.?explain",
            r"\bdidn.?t.{0,8}understand",
            r"\bconfus",
            r"\bclarif",
            r"\bwhat do you mean",
        ],
        "acknowledgements": [
            "No problem — let me explain that again.",
            "Of course, let me clarify that for you.",
            "Sure, let me rephrase that.",
        ],
    },
    "define": {
        "patterns": [
            r"\bwhat is\b",
            r"\bwhat are\b",
            r"\bdefin",
            r"\bmeaning of\b",
            r"\bwhat does\b",
            r"\bexplain what\b",
        ],
        "acknowledgements": [
            "Let me look that up in your notes.",
            "Here's what your notes say about that.",
        ],
    },
    "why": {
        "patterns": [
            r"^why\b",
            r"\bwhy is\b",
            r"\bwhy does\b",
            r"\breason\b",
            r"\bcause\b",
        ],
        "acknowledgements": [
            "Great question — here's the reasoning from your notes.",
            "Let me explain the reasoning behind that.",
        ],
    },
    "example": {
        "patterns": [
            r"\bexample",
            r"\binstance\b",
            r"\bsuch as\b",
            r"\blike what\b",
            r"\bshow me\b",
            r"\billustrat",
        ],
        "acknowledgements": [
            "Let me find an example from your notes.",
            "Here's an example based on your material.",
        ],
    },
}

# Compiled patterns for speed
_COMPILED = {
    intent: [re.compile(p, re.IGNORECASE) for p in data["patterns"]]
    for intent, data in _INTENT_PATTERNS.items()
}


def detect_intent(query: str) -> dict:
    """
    Detect user's conversational intent and generate a teacher-style
    acknowledgement.

    Returns:
        {
            "intent": "simplify" | "compare" | "reexplain" | "define" | "why" | "example" | "general",
            "acknowledgement": "Sure, let me break that down for you." | ""
        }

    For "general" intent, acknowledgement is empty (no framing needed).
    """
    query_lower = query.lower().strip()

    for intent, patterns in _COMPILED.items():
        for pat in patterns:
            if pat.search(query_lower):
                import random
                acks = _INTENT_PATTERNS[intent]["acknowledgements"]
                return {
                    "intent": intent,
                    "acknowledgement": random.choice(acks),
                }

    # General — no special framing
    return {
        "intent": "general",
        "acknowledgement": "",
    }
