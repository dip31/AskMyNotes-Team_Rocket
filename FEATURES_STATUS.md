# AskMyNotes — Feature Status

This document tracks all requested features, identifying which are fully integrated and which remain to be implemented.

## ✅ Fully Integrated Features

### Core Backend & RAG
- **Python RAG Service**: FastAPI application running on port 8000.
- **Node.js API Layer**: Express controller running on port 3000.
- **Document Ingestion**: Parsing of PDF and TXT files using PyMuPDF, chunking via LlamaIndex, and embedding via `all-MiniLM-L6-v2`.
- **Subject Isolation (Hard Constraint)**: Exactly 3 allowed subjects. Each subject gets a physically separate FAISS index stored on disk to guarantee zero cross-contamination.
- **Subject-Scoped Q&A**: Users can only query one subject at a time, and conversation memory resets on subject switch.
- **Grounded Responses**: Every AI answer includes specific page/chunk citations, verbatim evidence snippets, a "retrieval match" score, and a grounding percentage.
- **Strict "Not Found" Dual-Gate Refusal**: 
  - *Gate 1 (Pre-LLM)*: If the top FAISS similarity score is < 0.45, it immediately refuses without querying the LLM. 
  - *Gate 2 (Post-LLM)*: The LLM outputs an `answer_found` boolean. If false, it refuses.
- **Simplify / Explain in Easier Language**: A dedicated endpoint that re-prompts the LLM to simplify the text while preserving citations. Uses `textstat` to verify the reading level actually decreased.
- **Multi-Turn Conversation Memory**: Retains the last 4 conversation turns (8 messages) per subject.

### Study & Interactive Modes
- **Study Mode**: Auto-generates 5 Multiple Choice Questions (with correct answers marked) and 3 Short Answer Questions based solely on the ingested notes. All questions are fully cited.
- **Voice I/O Phase 2**: 
  - Voice Input via Web Speech API with pulsing mic animation.
  - Voice Output (Teacher persona) via Web Speech Synthesis API.
  - "Simplify that" voice trigger.

### UI, Gamification & Planning (Frontend-First via LocalStorage)
- **Premium UI**: Dark mode, glassmorphism, animated ingestion pipeline (Parse → Chunk → Embed → Ready).
- **XP, Levels & Streaks**: Auto-calculates XP for uploads, quizzes, and answers. Tracks daily streaks and levels (Freshman → Scholar → Topper → Legend).
- **Badges & Achievements**: Visual badges for First Upload, 7-Day Streak, Perfect Quiz, Night Owl, Note Master, etc.
- **Study Calendar**: GitHub-style activity grid showing recent study frequency.
- **Pomodoro Timer**: Functional 25-minute timer with browser notifications.
- **Analytics Dashboard**: Tracks subject chunk progress, recent quiz performance trends, and estimates a heuristic "Knowledge Retention" percentage based on streak data.

---

## ⏳ Remaining / Partial Features

While the core functionality is complete, the following "Phase 6/7" AI enhancements and global features are either placeholders or not yet implemented:

1. **Global Leaderboard**
   - *Current State*: The UI has a leaderboard modal, but scoring is completely local (`localStorage`).
   - *Required*: A centralized backend database (e.g., PostgreSQL or MongoDB) to aggregate users' XP and rank them globally.

2. **Concept-Level Weakness Heatmap**
   - *Current State*: The UI displays a placeholder suggesting the user review missed questions, but it does not map errors to specific semantic "concepts."
   - *Required*: An AI pass that tags missed quiz questions with specific topics to generate a real heatmap.

3. **Adaptive Quiz Difficulty**
   - *Current State*: Quizzes are generated using a standard prompt over a broad set of chunks without considering past user performance.
   - *Required*: Tracking user accuracy per chunk/topic and injecting difficulty modifiers into the LLM study prompt.

4. **"Teach Me" (Feynman Technique)**
   - *Current State*: Not implemented.
   - *Required*: A new conversational mode where the user speaks/types an explanation, and the LLM compares it against the FAISS chunks to highlight gaps or inaccuracies.

5. **Concept Dependency Graph**
   - *Current State*: Not implemented.
   - *Required*: A background job that runs across all ingested chunks to extract nodes and edges for visualizing how concepts in the notes relate.

6. **Spaced Repetition Scheduling**
   - *Current State*: Not implemented.
   - *Required*: Storing individual flashcards/questions in a database with SuperMemo-2 (SM-2) or similar intervals.
