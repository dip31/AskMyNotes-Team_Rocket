# AskMyNotes — Feature Status Tracker

## 🟢 Fully Implemented (Production-Ready locally)

### 1. Document Ingestion & RAG Infrastructure
- **PDF & TXT Parsing**: Uses PyMuPDF (`fitz`) to accurately extract text and page numbers from uploaded documents.
- **Subject Isolation**: Strictly limits workspaces to 3 subjects, with completely isolated FAISS local indexes and metadata per subject.
- **Heading-Aware Chunking**: Intelligently detects headings (e.g., "Principle of Superposition", "1.2 Topic") and merges them with their ensuing paragraph before LlamaIndex `SentenceSplitter` processes them. This prevents headings from being severed from their definitions and causing false retrieval failures.
- **Local Vector DB**: Uses completely local, zero-cost `FAISS` and `SentenceTransformers` (`all-MiniLM-L6-v2`) to embed chunks and perform fast asynchronous inner-product searches.

### 2. Conversational Pipeline & Query Engine
- **Spell Correction & Normalization**: Uses `pyspellchecker` to silently fix misspelled words in queries *before* embedding, drastically improving accuracy. Ignores technical terms, proper nouns, and acronyms to prevent mangling valid jargon.
- **Multi-Turn Conversation (Context Resolution)**: Persists up to 4 turns of memory. Uses structural rules (pronouns, length) to detect follow-ups, and expands queries with the previously "resolved concept" to simulate ChatGPT-like continuity without losing retrieval fidelity.
- **Context-Anchored Retrieval**: When a follow-up is detected, FAISS search targets a ±2 chunk radius of the *previously retrieved* evidence before scanning the entire document.
- **Dual-Gate Refusal System**:
  - *Gate-1 (Pre-LLM)*: Strict cosine similarity threshold (0.45). If initial retrieval fails, performs a smart retry with an expanded query before definitively refusing.
  - *Gate-2 (Post-LLM)*: LLM-enforced verification that the generated answer does not hallucinate beyond the provided evidence chunks.

### 3. Voice I/O (Teacher Conversation Mode)
- **Continuous Listening**: Uses Web Speech API with `continuous = true` and a 1.5s silence debounce to capture full utterances without prematurely cutting off mid-sentence.
- **Auto-Speak (TTS)**: Every system response is spoken aloud with teacher-style framing ("Based on your Physics notes..."). Seamlessly handles graceful refusals and cited explanations.
- **Voice Commands**: Integrated intent detection for actions like "simplify this", "simplify that", and "stop speaking".

### 4. Learner & Gamification Experience
- **Study Mode**: Dynamically generates targeted MCQs and Short Answer questions by taking a broad sample of the active FAISS index. Grades answers instantly upon submission.
- **Simplify Engine**: Leverages `textstat` to measure reading levels, instructing the LLM to rewrite complex answers to a lower grade level on demand, whilst measuring and reporting the readability improvement.
- **Analytics & Gamification**: LocalStorage-backed tracking of XP, levels (Freshman -> Legend), 7-day streaks, total upload chunks, and dynamic badge unlocks. Includes a weakness heatmap and 28-day study calendar.
- **Pomodoro Timer**: Embedded 25-minute focus timer.

---

## 🟡 Partially Implemented (Functional but localized)

- **Scalable Data Persistence**: Gamification, analytics, and subject state currently live in the browser's `localStorage` and local in-memory Node/Python variables. This is perfect for a local assistant but needs a real DB (PostgreSQL / MongoDB) for true multi-device cloud scaling.
- **Error Handling on Port Conflicts**: Node gracefully catches `EADDRINUSE` but on Windows, strict terminal locking can sometimes generate unhandled exit codes (like `58`) if the user attempts to run a second instance.

---

## 🔴 Remaining to Integrate (Future Scope / Phase 2)

- **Authentication & Multi-Tenant Architecture**: Login system (JWT / OAuth). Currently, the system assumes a single local user. Setting up isolated storage per `user_id` is required for production SaaS.
- **Streaming Responses**: Due to the strict multi-step gating and citation requirements in Phase 1, answers are returned synchronously. Streaming tokens directly to the frontend (SSE) while preserving citations would heavily improve perceived speed.
- **Cloud Vector DB**: Migrating `FAISS` to a managed database like Pinecone or Weaviate for massive horizontal scale.
- **Image/Diagram Extraction**: Currently, PyMuPDF only parses text. Integrating a multimodal vision layer (like `llama-3.2-11b-vision` or OCR) to parse formulas and charts from PDFs.
- **Cloud TTS/STT APIs**: Replacing browser Web Speech APIs with Whisper (listening) and ElevenLabs (speaking) for broadcast-quality AI voices across all devices, bypassing browser inconsistencies.
