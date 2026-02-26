/**
 * AskMyNotes — Node.js API Controller Layer
 *
 * Responsibilities:
 * - Enforce exactly 3 subjects
 * - Handle file uploads (Multer) and forward to Python
 * - Route queries, study, simplify to Python RAG service
 * - Maintain session + conversation memory
 * - Serve static frontend
 */

const express = require("express");
const multer = require("multer");
const axios = require("axios");
const { v4: uuidv4 } = require("uuid");
const cors = require("cors");
const path = require("path");
const fs = require("fs");
const FormData = require("form-data");

const app = express();
const PORT = 3000;
const PYTHON_SERVICE = "http://localhost:8000";
const MAX_SUBJECTS = 3;

// ── Middleware ────────────────────────────────────────────────────────
app.use(cors());
app.use(express.json());
app.use(express.static(path.join(__dirname, "public")));

// ── Multer — temp file storage ───────────────────────────────────────
const upload = multer({
  dest: path.join(__dirname, "uploads"),
  limits: { fileSize: 50 * 1024 * 1024 }, // 50MB
  fileFilter: (req, file, cb) => {
    const ext = path.extname(file.originalname).toLowerCase();
    // Accept documents (PDF/TXT) and audio (for voice STT)
    if ([".pdf", ".txt", ".text", ".webm", ".wav", ".mp3", ".ogg", ".m4a"].includes(ext)) {
      cb(null, true);
    } else {
      cb(new Error("Unsupported file type"));
    }
  },
});

// ── In-memory state ──────────────────────────────────────────────────
const subjects = [];          // { id, name, color, createdAt }
// Structured conversation state per subject — mirrors Python-side schema
// Each turn: { user_query, resolved_concept, retrieved_chunk_ids, answer_summary }
const conversationMemory = {};

const COLORS = ["#6C5CE7", "#00B894", "#E17055"];

// ── Subject Endpoints ────────────────────────────────────────────────

// Create subject
app.post("/api/subjects/create", (req, res) => {
  const { name } = req.body;
  if (!name || !name.trim()) {
    return res.status(400).json({ error: "Subject name is required" });
  }
  if (subjects.length >= MAX_SUBJECTS) {
    return res.status(400).json({
      error: `Maximum ${MAX_SUBJECTS} subjects allowed`,
    });
  }
  const subject = {
    id: uuidv4(),
    name: name.trim(),
    color: COLORS[subjects.length],
    createdAt: new Date().toISOString(),
  };
  subjects.push(subject);
  conversationMemory[subject.id] = [];   // empty structured turn list
  res.json(subject);
});

// List subjects
app.get("/api/subjects", (req, res) => {
  res.json(subjects);
});

// Delete subject
app.delete("/api/subjects/:id", async (req, res) => {
  const idx = subjects.findIndex((s) => s.id === req.params.id);
  if (idx === -1) {
    return res.status(404).json({ error: "Subject not found" });
  }
  const removed = subjects.splice(idx, 1)[0];
  delete conversationMemory[removed.id];

  // Tell Python to delete FAISS data
  try {
    await axios.delete(`${PYTHON_SERVICE}/py/subject/${removed.id}`);
  } catch (e) {
    // Non-fatal — Python may not have data yet
  }

  res.json({ status: "deleted", subject: removed });
});

// ── File Upload ──────────────────────────────────────────────────────

app.post("/api/upload/:subjectId", upload.single("file"), async (req, res) => {
  const subject = subjects.find((s) => s.id === req.params.subjectId);
  if (!subject) {
    return res.status(404).json({ error: "Subject not found" });
  }
  if (!req.file) {
    return res.status(400).json({ error: "No file uploaded" });
  }

  try {
    // Forward to Python /py/ingest
    const form = new FormData();
    form.append("file", fs.createReadStream(req.file.path), {
      filename: req.file.originalname,
      contentType: req.file.mimetype,
    });
    form.append("subject_id", subject.id);

    const pyRes = await axios.post(`${PYTHON_SERVICE}/py/ingest`, form, {
      headers: form.getHeaders(),
      maxContentLength: Infinity,
      maxBodyLength: Infinity,
    });

    res.json(pyRes.data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  } finally {
    // Clean up temp file
    fs.unlink(req.file.path, () => { });
  }
});

// ── Query ────────────────────────────────────────────────────────────

app.post("/api/query", async (req, res) => {
  const { subject_id, query } = req.body;
  const subject = subjects.find((s) => s.id === subject_id);
  if (!subject) {
    return res.status(404).json({ error: "Subject not found" });
  }
  if (!query || !query.trim()) {
    return res.status(400).json({ error: "Query is required" });
  }

  const history = conversationMemory[subject_id] || [];

  try {
    const pyRes = await axios.post(`${PYTHON_SERVICE}/py/query`, {
      subject_id: subject.id,
      subject_name: subject.name,
      query: query.trim(),
      // Pass last 4 structured turns for context window
      conversation_history: (conversationMemory[subject_id] || []).slice(-4),
    });

    // Persist the structured turn returned by Python
    if (!conversationMemory[subject_id]) conversationMemory[subject_id] = [];
    const data = pyRes.data;
    if (data.answer_found) {
      conversationMemory[subject_id].push({
        user_query: query.trim(),
        resolved_concept: data.resolved_concept || "",
        retrieved_chunk_ids: (data.citations || []).map((c) => c.chunk_index),
        answer_summary: (data.answer || "").slice(0, 200),
      });
    }
    // Keep only last 4 turns
    if (conversationMemory[subject_id].length > 4) {
      conversationMemory[subject_id] = conversationMemory[subject_id].slice(-4);
    }

    res.json(data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  }
});

// ── Study ────────────────────────────────────────────────────────────

app.post("/api/study/:subjectId", async (req, res) => {
  const subject = subjects.find((s) => s.id === req.params.subjectId);
  if (!subject) {
    return res.status(404).json({ error: "Subject not found" });
  }

  try {
    const pyRes = await axios.post(`${PYTHON_SERVICE}/py/study`, {
      subject_id: subject.id,
      subject_name: subject.name,
    });
    res.json(pyRes.data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  }
});

// ── Simplify ─────────────────────────────────────────────────────────

app.post("/api/simplify", async (req, res) => {
  const { original_answer, evidence_snippets, citations, subject_name } = req.body;
  if (!original_answer) {
    return res.status(400).json({ error: "original_answer is required" });
  }

  try {
    const pyRes = await axios.post(`${PYTHON_SERVICE}/py/simplify`, {
      original_answer,
      evidence_snippets: evidence_snippets || [],
      citations: citations || [],
      subject_name: subject_name || "Unknown",
    });
    res.json(pyRes.data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  }
});

// ── Clear Conversation Memory (on subject switch) ────────────────────

app.post("/api/memory/clear/:subjectId", async (req, res) => {
  const subjectId = req.params.subjectId;
  conversationMemory[subjectId] = [];

  // Also clear Python-side conversation state to keep both in sync
  try {
    await axios.delete(`${PYTHON_SERVICE}/py/conversation/${subjectId}`);
  } catch (e) {
    // Non-fatal if Python service is down
  }

  res.json({ status: "cleared" });
});

// ── Subject Stats ───────────────────────────────────────────────────

app.get("/api/stats/:subjectId", async (req, res) => {
  try {
    const pyRes = await axios.get(
      `${PYTHON_SERVICE}/py/stats/${req.params.subjectId}`
    );
    res.json(pyRes.data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  }
});

// ── Voice STT (Whisper via Python) ──────────────────────────────────

app.post("/api/voice/stt", upload.single("audio"), async (req, res) => {
  if (!req.file) {
    return res.status(400).json({ error: "No audio file provided" });
  }

  try {
    const formData = new FormData();
    formData.append("file", fs.createReadStream(req.file.path), {
      filename: req.file.originalname || "recording.webm",
      contentType: req.file.mimetype || "audio/webm",
    });

    const pyRes = await axios.post(`${PYTHON_SERVICE}/py/voice/stt`, formData, {
      headers: formData.getHeaders(),
      timeout: 30000,
    });

    res.json(pyRes.data);
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg, success: false, transcript: "" });
  } finally {
    fs.unlink(req.file.path, () => { });
  }
});

// ── Voice TTS (ElevenLabs via Python) ───────────────────────────────

app.post("/api/voice/tts", async (req, res) => {
  const { text } = req.body;
  if (!text || !text.trim()) {
    return res.status(400).json({ error: "text is required" });
  }

  try {
    const pyRes = await axios.post(
      `${PYTHON_SERVICE}/py/voice/tts`,
      { text: text.trim() },
      { responseType: "arraybuffer", timeout: 30000 }
    );

    res.set("Content-Type", "audio/mpeg");
    res.set("Content-Disposition", "inline; filename=speech.mp3");
    res.send(Buffer.from(pyRes.data));
  } catch (e) {
    const msg = e.response?.data?.detail || e.message;
    res.status(500).json({ error: msg });
  }
});

// ── SPA fallback ─────────────────────────────────────────────────────

app.get("*", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "index.html"));
});

// ── Start ────────────────────────────────────────────────────────────

const server = app.listen(PORT, () => {
  console.log(`[AskMyNotes API] Running on http://localhost:${PORT}`);
  console.log(`[AskMyNotes API] Python service expected at ${PYTHON_SERVICE}`);
});

server.on("error", (err) => {
  if (err.code === "EADDRINUSE") {
    console.error(
      `[AskMyNotes API] ERROR: Port ${PORT} is already in use.\n` +
      `  Stop the existing process (find it with: netstat -ano | findstr :${PORT})\n` +
      `  or set a different port: set PORT=3001 && node server.js`
    );
  } else {
    console.error("[AskMyNotes API] Server error:", err.message);
  }
  process.exit(1);
});
