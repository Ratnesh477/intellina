# GapFinder AI

A full-stack, AI-powered diagnostic study assistant. It ingests a student's
syllabus, notes and past exam papers, tests them with grounded quiz
questions, diagnoses exactly which topics are weak, and builds an adaptive,
time-boxed revision plan — all backed by a strict retrieval → generation RAG
pipeline so every AI output cites the student's own material.

## Stack

| Layer | Tech |
| --- | --- |
| Frontend | React + Vite + Tailwind CSS |
| Backend API | FastAPI + Uvicorn |
| Database | SQLite via SQLAlchemy |
| Vector store | ChromaDB (local, persistent) |
| Embeddings | scikit-learn `HashingVectorizer` — fully local, no network/API calls or model download required |
| LLM | Google Gemini or OpenAI (your choice, via `LLM_PROVIDER`) |
| Document parsing | PyMuPDF (PDF) + plain text |

**Why a hashing embedding instead of a hosted embedding model?** It keeps the
app fully runnable offline/air-gapped and removes a slow first-run model
download. Retrieval quality is keyword/overlap-based rather than deep
semantic similarity — good enough for topic-level notes retrieval in a
student's own small document set. To upgrade to a real embedding model
later, replace `LocalHashEmbeddingFunction` in `backend/ingestion.py` with a
class that calls OpenAI's or Gemini's embeddings API and pass it the same
way via `embedding_function=`.

## Project structure

```
gapfinder-ai/
├── backend/
│   ├── main.py            # FastAPI app & routes
│   ├── database.py        # SQLite engine/session
│   ├── models.py          # SQLAlchemy models + Pydantic schemas
│   ├── auth.py             # bcrypt hashing + JWT sessions
│   ├── seed_demo.py        # creates the demo login
│   ├── ingestion.py        # PDF/txt extraction, chunking, Chroma storage
│   ├── topic_mapper.py     # syllabus topic tree + exam weightage (Step 3)
│   ├── rag_engine.py       # retrieval/generation split (Step 4)
│   ├── diagnostic.py       # quiz gen/grading, gap report, revision plan (Steps 5–7)
│   └── llm_provider.py     # Gemini/OpenAI abstraction
├── frontend/
│   └── src/
│       ├── pages/          # Login, Upload, Quiz, GapReport, RevisionPlan, Dashboard
│       └── components/     # Layout, TopicChat, ProgressChart
├── storage/                 # SQLite file + Chroma persistent store (created at runtime)
├── requirements.txt
└── .env.example
```

## Setup

### 1. Backend

```bash
cd gapfinder-ai
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: set LLM_PROVIDER to "gemini" or "openai" and paste your API key

cd backend
python seed_demo.py              # creates student@demo.com / demo123
uvicorn main:app --reload --port 8000
```

The API is now at `http://localhost:8000` (interactive docs at `/docs`).

### 2. Frontend

```bash
cd gapfinder-ai/frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The dev server proxies `/api/*` to the backend
on port 8000 (see `vite.config.js`), so no CORS configuration is needed in
development.

### 3. Log in

Use the seeded demo account:

- **Email:** `student@demo.com`
- **Password:** `demo123`

## Using the app

1. **Upload** — add a syllabus (`.pdf`/`.txt`), study notes, and past papers.
2. Click **Build / rebuild map** to extract the topic tree and compute
   exam weightage (how often each topic shows up in past papers).
3. Go to **Quiz**, pick a topic, and generate a grounded diagnostic quiz —
   every question cites the exact file/page it came from.
4. Check the **Gap Report** for a Weak/Medium/Strong breakdown with a
   plain-language reason for each weak topic.
5. Generate a **Revision Plan** with your remaining days and hours/day; it
   prioritizes weak, high-weightage topics first. Click a topic block to
   open the grounded "Explain this topic" chat.
6. Retake quizzes as you study — the **Dashboard** charts your accuracy
   improving attempt over attempt, and the revision plan automatically
   drops topics once they're Strong.

## Notes on the RAG architecture

Every AI feature in this app goes through two strictly separated stages
(`backend/rag_engine.py`):

- **Stage A — Retrieval:** a deterministic ChromaDB vector search over the
  student's own `notes` documents, filtered by `user_id`. No LLM call.
- **Stage B — Generation:** the LLM receives *only* the chunks Stage A
  retrieved, with an explicit instruction to answer only from that context
  and to cite the exact filename/page. If the material doesn't cover the
  question, the model is told to say so rather than fall back on its own
  training knowledge.

This is why quiz questions, tutor-chat answers, and gap-report reasons all
carry citations back to the student's own uploaded files.

## Known limitations / next steps

- Embeddings are keyword-overlap based (see above) rather than deep
  semantic similarity — fine for a single student's small document set, but
  swap in a hosted embedding model for larger corpora or paraphrased
  questions.
- No file size/type validation beyond extension sniffing — add limits
  before exposing this publicly.
- `storage/` holds all user data (SQLite + Chroma) in one place; back it up
  or point `STORAGE_DIR` elsewhere for production use.
- CORS is wide open (`allow_origins=["*"]`) for easy local development —
  restrict this before deploying anywhere public.
