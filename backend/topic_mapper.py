"""
Step 3: Generate the Syllabus Topic Map & Exam Weightage.

Pulls every chunk tagged 'syllabus' and asks the LLM for a structured
Topic/Subtopic tree. Then pulls 'past_paper' chunks, asks the LLM to extract
individual questions from them, and matches each question to its closest
syllabus topic via vector similarity search against the notes/topic text.
Frequency of matches becomes `past_paper_frequency`, which later drives the
revision-plan priority formula.
"""
from typing import List, Dict
from sqlalchemy.orm import Session

import models
from ingestion import get_user_collection
from llm_provider import generate_json, LLMConfigError

TOPIC_MAP_SYSTEM = (
    "You are an expert curriculum analyst. Given raw syllabus text, extract a "
    "clean hierarchical list of topics and subtopics. Return ONLY valid JSON "
    'matching this schema: {"topics": [{"name": "...", "subtopics": ["...", "..."]}]}. '
    "Do not invent topics that aren't supported by the text."
)

QUESTION_EXTRACTION_SYSTEM = (
    "You extract individual exam questions from raw past-paper text. Return ONLY "
    'valid JSON matching this schema: {"questions": ["question text 1", "question text 2"]}. '
    "Split compound questions into separate entries where sensible. If the text "
    "contains no real questions, return an empty list."
)


def _sample_text(docs: List[str], max_chars: int = 12000) -> str:
    """Joins docs up to max_chars, sampling evenly across chunks if the corpus is large."""
    full = "\n\n".join(docs)
    if len(full) <= max_chars or not docs:
        return full[:max_chars]
    step = max(1, len(docs) // 20)
    sampled = []
    total = 0
    for doc in docs[::step]:
        if total + len(doc) + 2 > max_chars:
            break
        sampled.append(doc)
        total += len(doc) + 2
    return "\n\n".join(sampled) if sampled else full[:max_chars]


def build_syllabus_topic_map(user_id: int) -> Dict:
    collection = get_user_collection(user_id)
    results = collection.get(where={"doc_type": "syllabus"})
    docs = [d for d in results.get("documents", []) if d and d.strip()]
    source_label = "Syllabus"
    if not docs:
        # Fall back to study notes when no separate syllabus document is uploaded
        notes_results = collection.get(where={"doc_type": "notes"})
        docs = [d for d in notes_results.get("documents", []) if d and d.strip()]
        source_label = "Study notes"
    if not docs:
        return {"topics": []}

    text_excerpt = _sample_text(docs, max_chars=12000)
    prompt = f"{TOPIC_MAP_SYSTEM}\n\n{source_label} text:\n{text_excerpt}"
    return generate_json(prompt, system_instruction=TOPIC_MAP_SYSTEM)


def extract_past_paper_questions(user_id: int) -> List[Dict]:
    collection = get_user_collection(user_id)
    results = collection.get(where={"doc_type": "past_paper"})
    all_questions: List[Dict] = []
    docs = results.get("documents", [])
    metas = results.get("metadatas", [])
    for chunk, meta in zip(docs, metas):
        prompt = f"{QUESTION_EXTRACTION_SYSTEM}\n\nPast paper excerpt:\n{chunk}"
        try:
            parsed = generate_json(prompt, system_instruction=QUESTION_EXTRACTION_SYSTEM)
            for q in parsed.get("questions", []):
                if isinstance(q, str) and q.strip():
                    all_questions.append({
                        "question_text": q.strip(),
                        "filename": meta.get("filename", "past_paper"),
                        "page": int(meta.get("page", 1)),
                    })
        except LLMConfigError:
            raise
        except Exception:
            continue
    return all_questions


def save_topic_map(db: Session, user_id: int, topic_map: Dict) -> List[models.Topic]:
    """Persists the LLM's topic tree as Topic rows (parent topics + subtopics)."""
    saved: List[models.Topic] = []
    for node in topic_map.get("topics", []):
        parent = models.Topic(user_id=user_id, name=node["name"], past_paper_frequency=0)
        db.add(parent)
        db.flush()  # get parent.id without committing yet
        saved.append(parent)
        for sub_name in node.get("subtopics", []):
            child = models.Topic(
                user_id=user_id, name=sub_name, parent_id=parent.id, past_paper_frequency=0
            )
            db.add(child)
            saved.append(child)
    db.commit()
    return saved


def compute_exam_weightage(db: Session, user_id: int) -> None:
    """
    For each extracted past-paper question, find the topic whose name is the
    closest match and bump that topic's past_paper_frequency while persisting
    the matched past-paper questions for the topic viewer.
    """
    db.query(models.PastPaperQuestion).filter(models.PastPaperQuestion.user_id == user_id).delete()
    topics = db.query(models.Topic).filter(models.Topic.user_id == user_id).all()
    if not topics:
        db.commit()
        return

    questions = extract_past_paper_questions(user_id)
    if not questions:
        for t in topics:
            t.past_paper_frequency = 0
        db.commit()
        return

    temp_collection_name = f"student_{user_id}_topic_index"
    import chromadb
    from ingestion import CHROMA_DIR, get_embedding_function
    client = chromadb.PersistentClient(
        path=CHROMA_DIR,
        settings=chromadb.config.Settings(anonymized_telemetry=False),
    )
    if temp_collection_name in [c.name for c in client.list_collections()]:
        client.delete_collection(temp_collection_name)
    topic_index = client.get_or_create_collection(
        name=temp_collection_name, embedding_function=get_embedding_function()
    )
    try:
        topic_index.add(
            ids=[str(t.id) for t in topics],
            documents=[t.name for t in topics],
            metadatas=[{"topic_id": t.id} for t in topics],
        )

        counts = {t.id: 0 for t in topics}
        for q in questions:
            result = topic_index.query(query_texts=[q["question_text"]], n_results=1)
            metadatas = result.get("metadatas", [[]])[0]
            if metadatas:
                tid = metadatas[0]["topic_id"]
                counts[tid] += 1
                db.add(models.PastPaperQuestion(
                    user_id=user_id,
                    topic_id=tid,
                    filename=q["filename"],
                    page=q["page"],
                    question_text=q["question_text"],
                ))

        for t in topics:
            t.past_paper_frequency = counts.get(t.id, 0)
        db.commit()
    finally:
        if temp_collection_name in [c.name for c in client.list_collections()]:
            client.delete_collection(temp_collection_name)
