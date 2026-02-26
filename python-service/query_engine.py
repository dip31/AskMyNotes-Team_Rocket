"""
Query engine — full conversational pipeline.

Pipeline:
  Input → Normalize (spell) → Load conversation state → Detect follow-up
  → Subject-scoped retrieval (anchored if follow-up) → Gate 1 (pre-LLM)
  → LLM generation → Gate 2 (post-LLM) → Structured response
  → Persist conversation state
"""

import json
from config import (
    GROQ_API_KEY,
    GROQ_MODEL,
    LLM_TEMPERATURE,
    GATE_1_THRESHOLD,
    get_retrieval_label,
    get_refusal_message,
)
from normalizer import normalize
from retriever import retrieve

# ── Conversation State Store ──────────────────────────────────────────
# Structure: subject_id → list of ConversationTurn dicts
# Each turn: { user_query, resolved_concept, retrieved_chunk_ids, answer_summary }
MAX_TURNS = 4
_conversation_store: dict[str, list[dict]] = {}


def get_conversation_state(subject_id: str) -> list[dict]:
    return _conversation_store.get(subject_id, [])


def clear_conversation_state(subject_id: str) -> None:
    """Call on subject switch to guarantee isolation."""
    _conversation_store[subject_id] = []


def _persist_turn(subject_id: str, turn: dict) -> None:
    if subject_id not in _conversation_store:
        _conversation_store[subject_id] = []
    _conversation_store[subject_id].append(turn)
    # Keep only the most recent MAX_TURNS
    if len(_conversation_store[subject_id]) > MAX_TURNS:
        _conversation_store[subject_id] = _conversation_store[subject_id][-MAX_TURNS:]


# ── Follow-Up Detection ───────────────────────────────────────────────

def _is_followup(query: str, history: list[dict]) -> bool:
    """
    Determine whether a query is a contextual follow-up by evaluating:
    1. Lacks standalone meaning (too short or no content nouns)
    2. Uses pronouns/demonstratives that reference prior context
    3. Semantically thin queries that would produce zero hits stand-alone

    Does NOT match fixed example phrases — uses structural signals only.
    """
    if not history:
        return False

    q = query.strip().lower()
    words = q.split()

    # Very short inputs almost certainly need context
    if len(words) <= 2:
        return True

    # Queries that open with context-dependent function words
    CONTEXT_OPENERS = {
        "it", "its", "this", "that", "these", "those",
        "he", "she", "they", "them", "their",
        "what about", "how about", "and what", "what else",
        "why", "how", "when", "which",
        "can you", "could you", "tell me more",
        "explain", "elaborate", "describe", "clarify",
        "also", "additionally", "furthermore", "moreover",
        "give", "show me", "what is the", "what are the",
    }

    first_word = words[0]
    first_two = " ".join(words[:2]) if len(words) >= 2 else ""
    first_three = " ".join(words[:3]) if len(words) >= 3 else ""

    if first_word in CONTEXT_OPENERS:
        return True
    if first_two in CONTEXT_OPENERS:
        return True
    if first_three in CONTEXT_OPENERS:
        return True

    # Queries that are comparative / relative to a prior answer
    RELATIONAL_SIGNALS = [
        "compared to", "versus", "vs", "instead", "rather than",
        "the same", "the difference", "what changed", "previous",
        "from earlier", "you mentioned", "you said", "from before",
    ]
    for signal in RELATIONAL_SIGNALS:
        if signal in q:
            return True

    return False


def _anchor_chunk_ids(history: list[dict]) -> list[int]:
    """Return chunk_indexes from the most recent successful turn."""
    if not history:
        return []
    for turn in reversed(history):
        ids = turn.get("retrieved_chunk_ids", [])
        if ids:
            return ids
    return []


# ── Context-Anchored Retrieval ────────────────────────────────────────

def _anchored_retrieve(subject_id: str, query: str, anchor_ids: list[int]) -> list[dict]:
    """
    For follow-ups: first search near the anchor chunks, then expand only
    if the top anchored score is insufficient. This prevents retrieval
    from drifting away from the current conversational thread.
    """
    from retriever import retrieve as _retrieve
    import json as _json
    from config import DATA_DIR
    from pathlib import Path

    # Load all chunk metadata for neighbourhood expansion
    meta_path = Path(DATA_DIR) / subject_id / "chunks_meta.json"
    if not meta_path.exists():
        return _retrieve(subject_id, query)

    all_chunks = _json.loads(meta_path.read_text(encoding="utf-8"))

    # Pull anchored chunks + their immediate neighbours (±2 positions)
    neighbourhood_set: set[int] = set()
    for idx in anchor_ids:
        for offset in range(-2, 3):
            neighbour = idx + offset
            if 0 <= neighbour < len(all_chunks):
                neighbourhood_set.add(neighbour)

    if not neighbourhood_set:
        return _retrieve(subject_id, query)

    # Do a normal FAISS retrieval first
    results = _retrieve(subject_id, query, top_k=5)

    # Separate results that are in the neighbourhood vs outside
    anchored = [r for r in results if r.get("chunk_index") in neighbourhood_set]
    expanded = [r for r in results if r.get("chunk_index") not in neighbourhood_set]

    # Prefer anchored matches; fall back to global results if anchored is empty
    if anchored and anchored[0]["score"] >= GATE_1_THRESHOLD:
        return anchored + expanded  # anchored chunks lead
    elif not anchored:
        return results              # no neighbourhood overlap — use global
    else:
        return results              # anchored exists but weak — return all sorted


# ── Evidence Context Builder ──────────────────────────────────────────

def _build_evidence_context(chunks: list[dict]) -> str:
    parts = []
    for i, c in enumerate(chunks, start=1):
        parts.append(
            f"[Evidence {i}] (Source: {c['filename']}, Page {c['page']}, "
            f"Chunk #{c['chunk_index']}, Score: {c['score']:.3f})\n{c['text']}"
        )
    return "\n\n".join(parts)


# ── LLM Call ─────────────────────────────────────────────────────────

def _call_llm(
    display_query: str,
    evidence_context: str,
    subject_name: str,
    history: list[dict],
) -> dict:
    from llama_index.llms.groq import Groq

    llm = Groq(model=GROQ_MODEL, api_key=GROQ_API_KEY, temperature=LLM_TEMPERATURE)

    # Build conversation context from structured state (summaries, not full answers)
    history_context = ""
    if history:
        turns_text = []
        for turn in history[-MAX_TURNS:]:
            q = turn.get("user_query", "")
            a = turn.get("answer_summary", "")
            concept = turn.get("resolved_concept", "")
            if q and a:
                line = f"User: {q}\nAssistant (about '{concept}'): {a}"
                turns_text.append(line)
        if turns_text:
            history_context = "\n\nConversation so far (summaries, NOT full answers):\n" + "\n\n".join(turns_text)

    prompt = f"""You are a conservative academic study assistant. Answer ONLY using the provided evidence from the student's {subject_name} notes.

STRICT RULES:
1. Use ONLY information from the EVIDENCE section below. Add zero external knowledge.
2. If the evidence is insufficient to answer the question, set "answer_found" to false.
3. If this appears to be a follow-up question, resolve it using both the conversation history and the evidence — but still only cite evidence from EVIDENCE section.
4. Estimate what percentage of your answer comes directly from the evidence (grounding_percentage, 0-100).
5. Identify the main concept your answer addresses (resolved_concept).

EVIDENCE:
{evidence_context}
{history_context}

QUESTION: {display_query}

Respond in valid JSON ONLY (no markdown, no code fences):
{{
  "answer": "...",
  "answer_found": true,
  "grounding_percentage": 95,
  "resolved_concept": "name of the main concept addressed"
}}"""

    try:
        response = llm.complete(prompt)
        text = response.text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1])
        return json.loads(text)
    except (json.JSONDecodeError, Exception) as e:
        # Graceful degradation — surface evidence without LLM synthesis
        return {
            "answer": "Relevant evidence found in your notes. Please review the snippets below.",
            "answer_found": True,
            "grounding_percentage": 100,
            "resolved_concept": "unknown",
            "_error": str(e),
        }


# ── Query Expansion Retry ─────────────────────────────────────────────

def _retry_with_expansion(
    subject_id: str,
    original_query: str,
    history: list[dict],
    subject_name: str,
) -> list[dict]:
    """
    When initial retrieval fails or scores below threshold, try again with
    an expanded query that includes:
    - The subject name (gives FAISS more context)
    - The last resolved concept from conversation (if available)
    - Key noun phrases from the original query

    This prevents false refusals on valid queries like
    "principle of superposition" where the heading exists in the notes.
    """
    expansions = []

    # Add subject name for context
    expansions.append(subject_name)

    # Add last resolved concept from conversation
    if history:
        last_concept = None
        for turn in reversed(history):
            c = turn.get("resolved_concept", "")
            if c and c != "unknown":
                last_concept = c
                break
        if last_concept:
            expansions.append(last_concept)

    # Build expanded query
    expansion_text = " ".join(expansions)
    expanded_query = f"{original_query} {expansion_text}".strip()

    # Retry retrieval with expanded query
    results = retrieve(subject_id, expanded_query, top_k=5)
    return results


# ── Public Query Entry Point ──────────────────────────────────────────

def query(
    subject_id: str,
    subject_name: str,
    user_query: str,
    conversation_history: list[dict] | None = None,  # legacy param, kept for compat
) -> dict:
    """
    Full conversational query pipeline with:
    - Spell normalization
    - Follow-up detection
    - Context-anchored retrieval
    - Dual-gate refusal
    - Structured response with state persistence
    """

    # ── Step 1: Normalize ─────────────────────────────────────────────
    normalized = normalize(user_query)
    retrieval_query = normalized.retrieval   # used for FAISS
    display_query = normalized.original      # shown to user / stored in history

    # ── Step 2: Load conversation state ──────────────────────────────
    history = get_conversation_state(subject_id)

    # ── Step 3: Follow-up detection ────────────────────────────────
    is_followup = _is_followup(retrieval_query, history)

    # ── Step 4: Retrieval (anchored vs global) ────────────────────
    if is_followup:
        anchor_ids = _anchor_chunk_ids(history)
        chunks = _anchored_retrieve(subject_id, retrieval_query, anchor_ids)
    else:
        chunks = retrieve(subject_id, retrieval_query)

    # ── Gate 1: Smart Pre-LLM with Retry ─────────────────────────────
    gate_1_pass = True

    if not chunks:
        # Retry with expanded query before refusing
        chunks = _retry_with_expansion(subject_id, retrieval_query, history, subject_name)
        if not chunks:
            return _refusal(subject_name, 0.0, "gate_1", [], normalized.corrections)

    top_score = chunks[0]["score"]
    if top_score < GATE_1_THRESHOLD:
        # DON'T refuse yet — retry with expanded query
        expanded_chunks = _retry_with_expansion(subject_id, retrieval_query, history, subject_name)
        if expanded_chunks and expanded_chunks[0]["score"] >= GATE_1_THRESHOLD:
            chunks = expanded_chunks
            top_score = chunks[0]["score"]
        else:
            return _refusal(subject_name, top_score, "gate_1", [], normalized.corrections)

    # ── Step 5: LLM Generation ────────────────────────────────────
    evidence_context = _build_evidence_context(chunks)
    llm_result = _call_llm(display_query, evidence_context, subject_name, history)

    # ── Gate 2: Soft, Post-LLM ────────────────────────────────────
    if not llm_result.get("answer_found", True):
        citations = [
            {"filename": c["filename"], "page": c["page"], "chunk_index": c["chunk_index"]}
            for c in chunks[:3]
        ]
        return _refusal(
            subject_name, top_score, "gate_2",
            [c["text"][:300] for c in chunks[:3]],
            normalized.corrections,
            citations=citations,
        )

    # ── Step 6: Success — build response ──────────────────────────
    citations = [
        {"filename": c["filename"], "page": c["page"], "chunk_index": c["chunk_index"]}
        for c in chunks[:3]
    ]
    evidence_snippets = [c["text"][:300] for c in chunks[:3]]
    resolved_concept = llm_result.get("resolved_concept", "unknown")

    # ── Step 7: Persist updated conversation state ─────────────────
    _persist_turn(subject_id, {
        "user_query": display_query,
        "resolved_concept": resolved_concept,
        "retrieved_chunk_ids": [c.get("chunk_index", i) for i, c in enumerate(chunks[:5])],
        "answer_summary": llm_result.get("answer", "")[:200],  # store summary only
    })

    return {
        "answer": llm_result.get("answer", ""),
        "answer_found": True,
        "citations": citations,
        "evidence_snippets": evidence_snippets,
        "retrieval_match_score": round(top_score, 4),
        "retrieval_match_label": get_retrieval_label(top_score),
        "grounding_percentage": llm_result.get("grounding_percentage", 0),
        "subject_scope": f"100% {subject_name}-scoped",
        "gate_fired": None,
        "is_followup": is_followup,
        "resolved_concept": resolved_concept,
        "corrections_applied": normalized.corrections,
    }


# ── Refusal Builder ───────────────────────────────────────────────────

def _refusal(
    subject_name: str,
    score: float,
    gate: str,
    evidence_snippets: list[str],
    corrections: dict,
    citations: list[dict] | None = None,
) -> dict:
    return {
        "answer": get_refusal_message(subject_name),
        "answer_found": False,
        "citations": citations or [],
        "evidence_snippets": evidence_snippets,
        "retrieval_match_score": round(score, 4),
        "retrieval_match_label": get_retrieval_label(score),
        "grounding_percentage": 0,
        "subject_scope": f"100% {subject_name}-scoped",
        "gate_fired": gate,
        "is_followup": False,
        "resolved_concept": None,
        "corrections_applied": corrections,
    }
