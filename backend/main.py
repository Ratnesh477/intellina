"""FastAPI entry point and route definitions for GapFinder AI."""
import copy
import os
import shutil
import tempfile
from datetime import datetime
from typing import List, Optional

from dotenv import load_dotenv, set_key

load_dotenv(override=True)

from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from database import get_db, init_db
import models
from auth import (
    verify_password, create_access_token, get_current_user, hash_password,
)
from ingestion import (
    ingest_document, page_count, delete_document_chunks,
    get_embedding_provider, get_user_collection,
)
from topic_mapper import build_syllabus_topic_map, save_topic_map, compute_exam_weightage
from diagnostic import (
    generate_quiz_for_topic, generate_mock_exam, grade_answer,
    build_gap_report, build_revision_plan, rebalance_revision_plan,
    render_revision_plan_ics, render_revision_plan_markdown,
    generate_flashcards, review_flashcard_sm2, export_flashcards_csv,
)
from rag_engine import retrieve_topic_context, build_explain_prompt, lookup_citation_snippets
from llm_provider import generate_json, LLMConfigError, LLMRateLimitError, LLMNetworkError

app = FastAPI(title="GapFinder AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # demo app; tighten before any real deployment
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db()
    from seed_demo import seed
    seed()


@app.exception_handler(LLMConfigError)
async def llm_config_error_handler(request, exc: LLMConfigError):
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=503,
        content={"detail": f"LLM provider not configured: {exc}"},
    )


@app.exception_handler(LLMRateLimitError)
async def llm_rate_limit_error_handler(request, exc: LLMRateLimitError):
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=429,
        content={"detail": "Gemini API quota exceeded for today. Please wait or switch API key / provider."},
    )


@app.exception_handler(LLMNetworkError)
async def llm_network_error_handler(request, exc: LLMNetworkError):
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=503,
        content={"detail": "Could not reach Gemini API. Check your internet connection and try again."},
    )


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.post("/auth/login", response_model=models.TokenResponse)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    token = create_access_token(user.id)
    return models.TokenResponse(access_token=token, user_id=user.id, name=user.name)


@app.post("/auth/signup", response_model=models.TokenResponse)
def signup(req: models.LoginRequest, db: Session = Depends(get_db)):
    existing = db.query(models.User).filter(models.User.email == req.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = models.User(email=req.email, hashed_password=hash_password(req.password), name=req.email.split("@")[0])
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id)
    return models.TokenResponse(access_token=token, user_id=user.id, name=user.name)


# ---------------------------------------------------------------------------
# Document upload & ingestion (Step 2)
# ---------------------------------------------------------------------------

@app.post("/documents/upload")
def upload_document(
    doc_type: str = Form(...),  # "syllabus" | "notes" | "past_paper"
    file: UploadFile = File(...),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if doc_type not in ("syllabus", "notes", "past_paper"):
        raise HTTPException(status_code=400, detail="doc_type must be syllabus, notes, or past_paper")

    with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(file.filename)[1]) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        chunks_written = ingest_document(current_user.id, tmp_path, file.filename, doc_type)
        pages = page_count(tmp_path)
    finally:
        os.unlink(tmp_path)

    doc = models.Document(
        user_id=current_user.id, filename=file.filename, doc_type=doc_type, page_count=pages
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "doc_type": doc.doc_type,
        "pages": pages,
        "chunks_indexed": chunks_written,
    }


@app.get("/documents")
def list_documents(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.query(models.Document).filter(models.Document.user_id == current_user.id).all()
    return [{"id": d.id, "filename": d.filename, "doc_type": d.doc_type, "pages": d.page_count} for d in docs]


@app.delete("/documents/{doc_id}")
def delete_document(
    doc_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(models.Document).filter(
        models.Document.id == doc_id, models.Document.user_id == current_user.id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    filename, doc_type = doc.filename, doc.doc_type
    db.delete(doc)
    db.commit()

    # Only delete Chroma chunks if no other duplicate Document row remains for the same file
    remaining = db.query(models.Document).filter(
        models.Document.user_id == current_user.id,
        models.Document.filename == filename,
        models.Document.doc_type == doc_type,
    ).count()
    chunks_deleted = 0
    if remaining == 0:
        chunks_deleted = delete_document_chunks(current_user.id, filename, doc_type)
        if doc_type == "past_paper":
            db.query(models.PastPaperQuestion).filter(
                models.PastPaperQuestion.user_id == current_user.id,
                models.PastPaperQuestion.filename == filename,
            ).delete()
            db.commit()

    return {"deleted_id": doc_id, "filename": filename, "chunks_deleted": chunks_deleted}


@app.get("/settings/retrieval")
def get_retrieval_settings(current_user: models.User = Depends(get_current_user)):
    return {"embedding_provider": get_embedding_provider()}


@app.post("/settings/retrieval")
def update_retrieval_settings(
    payload: dict,
    current_user: models.User = Depends(get_current_user),
):
    provider = str(payload.get("embedding_provider", "local")).strip().lower()
    if provider not in ("local", "gemini", "openai"):
        raise HTTPException(status_code=400, detail="embedding_provider must be local, gemini, or openai")

    old_provider = get_embedding_provider()
    os.environ["EMBEDDING_PROVIDER"] = provider
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(env_path):
        set_key(env_path, "EMBEDDING_PROVIDER", provider)

    # Copy existing indexed chunks from the active/local collection into the new provider collection
    migrated = 0
    if provider != old_provider:
        src_col = get_user_collection(current_user.id, old_provider)
        if src_col.count() == 0 and old_provider != "local":
            src_col = get_user_collection(current_user.id, "local")
        data = src_col.get()
        ids = data.get("ids", [])
        docs = data.get("documents", [])
        metas = data.get("metadatas", [])
        if ids and docs:
            try:
                dst_col = get_user_collection(current_user.id, provider)
                for start in range(0, len(ids), 64):
                    dst_col.upsert(
                        ids=ids[start:start + 64],
                        documents=docs[start:start + 64],
                        metadatas=metas[start:start + 64],
                    )
                migrated = len(ids)
            except Exception as exc:
                os.environ["EMBEDDING_PROVIDER"] = old_provider
                if os.path.exists(env_path):
                    set_key(env_path, "EMBEDDING_PROVIDER", old_provider)
                raise HTTPException(status_code=400, detail=f"Failed to re-index with {provider}: {exc}")

    return {"embedding_provider": provider, "chunks_reindexed": migrated}


# ---------------------------------------------------------------------------
# Topic map & exam weightage (Step 3)
# ---------------------------------------------------------------------------

@app.post("/topics/build-map")
def build_topic_map(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        topic_map = build_syllabus_topic_map(current_user.id)
    except (LLMConfigError, LLMRateLimitError, LLMNetworkError):
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Topic extraction failed: {exc}")

    if not topic_map.get("topics"):
        raise HTTPException(
            status_code=400,
            detail="No topics could be extracted — upload a syllabus or study notes first.",
        )

    db.query(models.QuizAttempt).filter(models.QuizAttempt.user_id == current_user.id).delete()
    db.query(models.PastPaperQuestion).filter(models.PastPaperQuestion.user_id == current_user.id).delete()
    db.query(models.Flashcard).filter(models.Flashcard.user_id == current_user.id).update(
        {models.Flashcard.topic_id: None}
    )
    db.query(models.Topic).filter(models.Topic.user_id == current_user.id).update(
        {models.Topic.parent_id: None}
    )
    db.query(models.Topic).filter(models.Topic.user_id == current_user.id).delete()
    db.commit()

    save_topic_map(db, current_user.id, topic_map)
    compute_exam_weightage(db, current_user.id)

    topics = db.query(models.Topic).filter(models.Topic.user_id == current_user.id).all()
    return [
        {
            "id": t.id, "name": t.name, "parent_id": t.parent_id,
            "past_paper_frequency": t.past_paper_frequency,
        }
        for t in topics
    ]


@app.get("/topics")
def list_topics(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    topics = db.query(models.Topic).filter(models.Topic.user_id == current_user.id).all()
    return [
        {"id": t.id, "name": t.name, "parent_id": t.parent_id, "past_paper_frequency": t.past_paper_frequency}
        for t in topics
    ]


@app.post("/topics")
def create_topic(
    req: models.TopicCreateRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Topic name cannot be empty")
    if req.parent_id is not None:
        parent = db.query(models.Topic).filter(
            models.Topic.id == req.parent_id, models.Topic.user_id == current_user.id
        ).first()
        if not parent:
            raise HTTPException(status_code=404, detail="Parent topic not found")

    topic = models.Topic(user_id=current_user.id, name=name, parent_id=req.parent_id, past_paper_frequency=0)
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return {
        "id": topic.id,
        "name": topic.name,
        "parent_id": topic.parent_id,
        "past_paper_frequency": topic.past_paper_frequency,
    }


@app.patch("/topics/{topic_id}")
def update_topic(
    topic_id: int,
    req: models.TopicUpdateRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    topic = db.query(models.Topic).filter(
        models.Topic.id == topic_id, models.Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Topic name cannot be empty")
    topic.name = name
    db.commit()
    db.refresh(topic)
    return {
        "id": topic.id,
        "name": topic.name,
        "parent_id": topic.parent_id,
        "past_paper_frequency": topic.past_paper_frequency,
    }


@app.delete("/topics/{topic_id}")
def delete_topic(
    topic_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    topic = db.query(models.Topic).filter(
        models.Topic.id == topic_id, models.Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    child_ids = [
        c.id for c in db.query(models.Topic).filter(
            models.Topic.parent_id == topic_id, models.Topic.user_id == current_user.id
        ).all()
    ]
    ids_to_remove = [topic_id] + child_ids

    db.query(models.QuizAttempt).filter(
        models.QuizAttempt.user_id == current_user.id,
        models.QuizAttempt.topic_id.in_(ids_to_remove),
    ).delete(synchronize_session=False)
    db.query(models.PastPaperQuestion).filter(
        models.PastPaperQuestion.user_id == current_user.id,
        models.PastPaperQuestion.topic_id.in_(ids_to_remove),
    ).delete(synchronize_session=False)
    db.query(models.Flashcard).filter(
        models.Flashcard.user_id == current_user.id,
        models.Flashcard.topic_id.in_(ids_to_remove),
    ).update({models.Flashcard.topic_id: None}, synchronize_session=False)
    db.query(models.Topic).filter(
        models.Topic.id.in_(ids_to_remove), models.Topic.user_id == current_user.id
    ).update({models.Topic.parent_id: None}, synchronize_session=False)
    db.query(models.Topic).filter(
        models.Topic.id.in_(ids_to_remove), models.Topic.user_id == current_user.id
    ).delete(synchronize_session=False)
    db.commit()
    return {"deleted_ids": ids_to_remove}


@app.get("/topics/{topic_id}/past-questions")
def list_topic_past_questions(
    topic_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    topic = db.query(models.Topic).filter(
        models.Topic.id == topic_id, models.Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")
    child_ids = [
        c.id for c in db.query(models.Topic).filter(
            models.Topic.parent_id == topic_id, models.Topic.user_id == current_user.id
        ).all()
    ]
    rows = db.query(models.PastPaperQuestion).filter(
        models.PastPaperQuestion.user_id == current_user.id,
        models.PastPaperQuestion.topic_id.in_([topic_id] + child_ids),
    ).all()
    return [
        {"id": r.id, "filename": r.filename, "page": r.page, "question_text": r.question_text}
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Diagnostic quiz (Step 5)
# ---------------------------------------------------------------------------

@app.post("/quiz/mock/generate")
def generate_mock_quiz(
    req: models.MockQuizRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    num_q = max(1, min(20, req.num_questions))
    questions = generate_mock_exam(
        db,
        current_user.id,
        num_questions=num_q,
        difficulty=req.difficulty,
        question_type=req.question_type,
    )
    if not questions:
        raise HTTPException(
            status_code=400,
            detail="No topics or notes available yet — upload material and build your topic map first.",
        )
    return questions


@app.post("/quiz/{topic_id}/generate")
def generate_quiz(
    topic_id: int,
    num_questions: int = Query(3, ge=1, le=20),
    difficulty: str = Query("medium"),
    question_type: str = Query("mcq"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    topic = db.query(models.Topic).filter(
        models.Topic.id == topic_id, models.Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    prior = db.query(models.QuizAttempt).filter(
        models.QuizAttempt.topic_id == topic_id, models.QuizAttempt.user_id == current_user.id
    ).all()
    attempt_group = (max((a.attempt_group for a in prior), default=0)) + 1

    attempts = generate_quiz_for_topic(
        db,
        current_user.id,
        topic,
        num_questions=num_questions,
        attempt_group=attempt_group,
        difficulty=difficulty,
        question_type=question_type,
    )
    if not attempts:
        raise HTTPException(
            status_code=400,
            detail="No notes material found for this topic yet — upload study notes first.",
        )

    return [
        {
            "attempt_id": a.id,
            "topic_id": topic.id,
            "topic_name": topic.name,
            "question": a.question,
            "options": a.options,
            "citation": a.citation,
            "source_excerpt": a.source_excerpt or "",
        }
        for a in attempts
    ]


@app.get("/citations/excerpt")
def get_citation_excerpt(
    citation: str = Query(...),
    current_user: models.User = Depends(get_current_user),
):
    return {"citation": citation, "snippets": lookup_citation_snippets(current_user.id, citation)}


@app.post("/quiz/answer")
def submit_answer(
    submission: models.AnswerSubmission,
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
):
    attempt = db.query(models.QuizAttempt).filter(
        models.QuizAttempt.id == submission.attempt_id, models.QuizAttempt.user_id == current_user.id
    ).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found")

    graded = grade_answer(db, attempt, submission.student_answer)
    return {
        "attempt_id": graded.id,
        "is_correct": graded.is_correct,
        "explanation": graded.explanation,
        "citation": graded.citation,
        "correct_answer": graded.correct_answer,
    }


# ---------------------------------------------------------------------------
# Gap report (Step 6) & revision plan (Step 7)
# ---------------------------------------------------------------------------

@app.get("/gap-report")
def gap_report(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_gap_report(db, current_user.id)


@app.post("/revision-plan")
def revision_plan(
    req: models.RevisionPlanRequest,
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
):
    plan = build_revision_plan(db, current_user.id, req.days_left, req.hours_per_day)
    record = models.RevisionPlan(
        user_id=current_user.id, exam_date=req.exam_date,
        hours_per_day=req.hours_per_day, days_left=req.days_left, plan_json=plan,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "plan_id": record.id,
        "days_left": record.days_left,
        "hours_per_day": record.hours_per_day,
        "exam_date": record.exam_date,
        **plan,
    }


@app.get("/revision-plan/latest")
def latest_revision_plan(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = (
        db.query(models.RevisionPlan)
        .filter(models.RevisionPlan.user_id == current_user.id)
        .order_by(models.RevisionPlan.created_at.desc())
        .first()
    )
    if not plan:
        return {"days": [], "note": "No plan generated yet."}
    return {
        "plan_id": plan.id,
        "days_left": plan.days_left,
        "hours_per_day": plan.hours_per_day,
        "exam_date": plan.exam_date,
        **plan.plan_json,
    }


@app.patch("/revision-plan/{plan_id}/blocks/toggle")
def toggle_revision_block(
    plan_id: int,
    req: models.BlockToggleRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(models.RevisionPlan).filter(
        models.RevisionPlan.id == plan_id, models.RevisionPlan.user_id == current_user.id
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found")

    updated = copy.deepcopy(plan.plan_json or {"days": []})
    found = False
    for day in updated.get("days", []):
        for idx, b in enumerate(day.get("blocks", [])):
            bid = b.get("id") or f"d{day['day']}_b{idx}"
            b["id"] = bid
            if bid == req.block_id:
                b["completed"] = (not bool(b.get("completed"))) if req.completed is None else bool(req.completed)
                found = True
    if not found:
        raise HTTPException(status_code=404, detail="Study block not found")

    plan.plan_json = updated
    db.commit()
    db.refresh(plan)
    return {
        "plan_id": plan.id,
        "days_left": plan.days_left,
        "hours_per_day": plan.hours_per_day,
        "exam_date": plan.exam_date,
        **plan.plan_json,
    }


@app.post("/revision-plan/{plan_id}/rebalance")
def rebalance_plan(
    plan_id: int,
    req: models.RebalancePlanRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(models.RevisionPlan).filter(
        models.RevisionPlan.id == plan_id, models.RevisionPlan.user_id == current_user.id
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found")

    new_plan = rebalance_revision_plan(
        db, current_user.id, plan, days_left=req.days_left, hours_per_day=req.hours_per_day
    )
    if req.days_left and req.days_left > 0:
        plan.days_left = req.days_left
    if req.hours_per_day and req.hours_per_day > 0:
        plan.hours_per_day = req.hours_per_day
    plan.plan_json = copy.deepcopy(new_plan)
    db.commit()
    db.refresh(plan)
    return {
        "plan_id": plan.id,
        "days_left": plan.days_left,
        "hours_per_day": plan.hours_per_day,
        "exam_date": plan.exam_date,
        **plan.plan_json,
    }


@app.get("/revision-plan/{plan_id}/export")
def export_revision_plan(
    plan_id: int,
    format: str = Query("md"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = db.query(models.RevisionPlan).filter(
        models.RevisionPlan.id == plan_id, models.RevisionPlan.user_id == current_user.id
    ).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found")

    if format.lower() == "ics":
        content = render_revision_plan_ics(plan)
        return Response(
            content=content,
            media_type="text/calendar",
            headers={"Content-Disposition": 'attachment; filename="revision-plan.ics"'},
        )
    content = render_revision_plan_markdown(plan)
    return PlainTextResponse(
        content=content,
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="revision-plan.md"'},
    )


# ---------------------------------------------------------------------------
# Grounded tutor chat (Step 7 continued) — persisted per topic
# ---------------------------------------------------------------------------

@app.get("/chat/history")
def get_chat_history(
    topic_name: str = Query(...),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.ChatMessageRecord)
        .filter(
            models.ChatMessageRecord.user_id == current_user.id,
            models.ChatMessageRecord.topic_name == topic_name,
        )
        .order_by(models.ChatMessageRecord.id.asc())
        .all()
    )
    return [
        {"id": r.id, "role": r.role, "text": r.text, "citations": r.citations or []}
        for r in rows
    ]


@app.delete("/chat/history")
def clear_chat_history(
    topic_name: str = Query(...),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(models.ChatMessageRecord)
        .filter(
            models.ChatMessageRecord.user_id == current_user.id,
            models.ChatMessageRecord.topic_name == topic_name,
        )
        .delete()
    )
    db.commit()
    return {"deleted": deleted}


@app.post("/chat/explain")
def explain_topic(
    chat: models.ChatMessage,
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
):
    student_msg = models.ChatMessageRecord(
        user_id=current_user.id, topic_name=chat.topic_name, role="student", text=chat.message, citations=[]
    )
    db.add(student_msg)
    db.commit()

    retrieved = retrieve_topic_context(current_user.id, chat.topic_name, query_hint=chat.message)
    if not retrieved:
        answer = "I don't have any notes on that topic yet — upload study material first."
        tutor_msg = models.ChatMessageRecord(
            user_id=current_user.id, topic_name=chat.topic_name, role="tutor", text=answer, citations=[]
        )
        db.add(tutor_msg)
        db.commit()
        return {"answer": answer, "citations": []}

    prompt = build_explain_prompt(chat.topic_name, chat.message, retrieved)
    result = generate_json(prompt)
    answer = result.get("answer", "")
    citations = result.get("citations", [])

    tutor_msg = models.ChatMessageRecord(
        user_id=current_user.id, topic_name=chat.topic_name, role="tutor", text=answer, citations=citations
    )
    db.add(tutor_msg)
    db.commit()
    return {"answer": answer, "citations": citations}


# ---------------------------------------------------------------------------
# Flashcards & Spaced Repetition
# ---------------------------------------------------------------------------

def _serialize_flashcard(card: models.Flashcard) -> dict:
    now = datetime.utcnow()
    return {
        "id": card.id,
        "topic_id": card.topic_id,
        "topic_name": card.topic.name if card.topic else "General",
        "front": card.front,
        "back": card.back,
        "citation": card.citation or "",
        "interval_days": card.interval_days,
        "ease_factor": card.ease_factor,
        "repetitions": card.repetitions,
        "next_review_at": card.next_review_at.isoformat() if card.next_review_at else None,
        "is_due": (card.next_review_at is None or card.next_review_at <= now),
    }


@app.get("/flashcards")
def list_flashcards(
    due_only: bool = Query(False),
    topic_id: Optional[int] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(models.Flashcard).filter(models.Flashcard.user_id == current_user.id)
    if topic_id is not None:
        q = q.filter(models.Flashcard.topic_id == topic_id)
    cards = q.order_by(models.Flashcard.next_review_at.asc(), models.Flashcard.id.desc()).all()
    serialized = [_serialize_flashcard(c) for c in cards]
    if due_only:
        serialized = [c for c in serialized if c["is_due"]]
    return serialized


@app.post("/flashcards/generate")
def create_flashcards(
    req: models.FlashcardGenerateRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cards = generate_flashcards(db, current_user.id, topic_id=req.topic_id, max_cards=req.max_cards)
    return [_serialize_flashcard(c) for c in cards]


@app.post("/flashcards/{card_id}/review")
def review_flashcard(
    card_id: int,
    req: models.FlashcardReviewRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(models.Flashcard).filter(
        models.Flashcard.id == card_id, models.Flashcard.user_id == current_user.id
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Flashcard not found")
    updated = review_flashcard_sm2(db, card, req.quality)
    return _serialize_flashcard(updated)


@app.delete("/flashcards/{card_id}")
def delete_flashcard(
    card_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    card = db.query(models.Flashcard).filter(
        models.Flashcard.id == card_id, models.Flashcard.user_id == current_user.id
    ).first()
    if not card:
        raise HTTPException(status_code=404, detail="Flashcard not found")
    db.delete(card)
    db.commit()
    return {"deleted_id": card_id}


@app.get("/flashcards/export")
def export_flashcards(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cards = db.query(models.Flashcard).filter(models.Flashcard.user_id == current_user.id).all()
    csv_text = export_flashcards_csv(cards)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="gapfinder-flashcards.csv"'},
    )


# ---------------------------------------------------------------------------
# Progress dashboard
# ---------------------------------------------------------------------------

@app.get("/progress")
def progress(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Returns per-topic accuracy history across attempt groups, for the
    'Attempt 1: 40%, Attempt 3: 75%' style progress chart."""
    topics = db.query(models.Topic).filter(models.Topic.user_id == current_user.id).all()
    history = []
    for topic in topics:
        attempts = (
            db.query(models.QuizAttempt)
            .filter(
                models.QuizAttempt.topic_id == topic.id,
                models.QuizAttempt.user_id == current_user.id,
                models.QuizAttempt.answered_at.isnot(None),
            )
            .all()
        )
        if not attempts:
            continue
        groups = sorted(set(a.attempt_group for a in attempts))
        series = []
        for g in groups:
            group_attempts = [a for a in attempts if a.attempt_group == g]
            correct = sum(1 for a in group_attempts if a.is_correct)
            series.append({
                "attempt": g,
                "accuracy_pct": round(100 * correct / len(group_attempts), 1),
            })
        history.append({"topic_id": topic.id, "topic_name": topic.name, "series": series})
    return history


@app.get("/health")
def health():
    return {"status": "ok"}
