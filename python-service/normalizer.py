"""
Query normalization layer — spell correction before embedding.

Rules:
- Normalize casing for lookup only (original preserved for display)
- Use pyspellchecker for dictionary-based correction
- Do NOT correct: short tokens (<3 chars), technical terms, proper nouns, or
  any token where correction confidence is low
- Return the corrected text for retrieval, but the original for display
"""

import re
from typing import NamedTuple

# Technical terms that must never be corrected
TECHNICAL_STOP = frozenset([
    # Common academic / STEM terms that spell-checkers mangle
    "faiss", "llm", "rag", "api", "url", "http", "sql", "json", "csv",
    "dna", "rna", "atp", "cpu", "gpu", "ram", "rom", "ide", "oop",
    "tcp", "ip", "os", "ai", "ml", "dl", "nlp", "ocr",
])

def _get_spellchecker():
    """Lazy-load SpellChecker to avoid startup cost."""
    try:
        from spellchecker import SpellChecker
        return SpellChecker()
    except ImportError:
        return None


class NormalizedQuery(NamedTuple):
    original: str          # Shown to the user / stored in history
    retrieval: str         # Used for FAISS embedding
    corrections: dict      # {original_token: corrected_token}


def normalize(query: str) -> NormalizedQuery:
    """
    Normalize a user query for retrieval.
    Returns both the original (for display) and corrected (for retrieval).
    """
    if not query or not query.strip():
        return NormalizedQuery(original=query, retrieval=query, corrections={})

    spell = _get_spellchecker()
    if spell is None:
        # pyspellchecker not installed — pass through unchanged
        return NormalizedQuery(original=query, retrieval=query, corrections={})

    tokens = query.split()
    corrections = {}
    corrected_tokens = []

    for token in tokens:
        # Strip punctuation for lookup only
        clean = re.sub(r"[^\w]", "", token).lower()

        skip = (
            len(clean) < 3                      # too short to correct safely
            or clean in TECHNICAL_STOP           # known technical term
            or clean[0].isupper()               # likely proper noun
            or any(c.isdigit() for c in clean)  # contains numbers
        )

        if skip:
            corrected_tokens.append(token)
            continue

        # Get the best candidate from pyspellchecker
        candidates = spell.candidates(clean)
        if not candidates:
            corrected_tokens.append(token)
            continue

        best = spell.correction(clean)

        # Only apply if the correction is meaningfully different and
        # the original word is actually flagged as misspelled
        if best and best != clean and clean in spell.unknown([clean]):
            # Preserve original capitalisation pattern
            if token.isupper():
                corrected = best.upper()
            elif token[0].isupper():
                corrected = best.capitalize()
            else:
                corrected = best
            corrections[token] = corrected
            corrected_tokens.append(corrected)
        else:
            corrected_tokens.append(token)

    retrieval_text = " ".join(corrected_tokens)
    return NormalizedQuery(
        original=query,
        retrieval=retrieval_text,
        corrections=corrections,
    )
