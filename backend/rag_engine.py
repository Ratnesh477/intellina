"""
Step 4: Separate Retrieval and Generation (the core RAG architecture).

Stage A (retrieve_topic_context) is deterministic vector search — no LLM
involved. Stage B (any of the build_*_prompt functions) passes ONLY those
retrieved chunks into the LLM, with an explicit instruction not to use
outside knowledge and to cite filename+page. Every feature that touches the
student's material (quiz generation, tutor chat) must go through both
stages in order.
"""
import re
from typing import List, Dict

from ingestion import get_user_collection

GROUNDING_RULE = (
    "Use ONLY the provided context. If the answer is not in the context, state "
    "that the material does not cover it. Cite the exact filename and page "
    "number given in the metadata for every claim."
)


def _tokenize(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower())}


# ---------------------------------------------------------------------------
# Stage A: Retrieval (deterministic hybrid search, no LLM)
# ---------------------------------------------------------------------------

def retrieve_topic_context(
    user_id: int, topic_name: str, top_k: int = 4, query_hint: str = ""
) -> List[Dict]:
    """
    Hybrid retrieval over the student's 'notes' material: combines ChromaDB
    vector search with keyword-overlap scoring so both semantic matches and
    exact terminology hits are surfaced.
    """
    collection = get_user_collection(user_id)
    search_query = f"{topic_name} {query_hint}".strip()

    vector_blocks: List[Dict] = []
    try:
        results = collection.query(
            query_texts=[search_query],
            n_results=top_k,
            where={"doc_type": "notes"},
        )
        for doc, meta in zip(results.get("documents", [[]])[0], results.get("metadatas", [[]])[0]):
            vector_blocks.append({
                "content": doc,
                "citation": f"{meta['filename']}, Page {meta['page']}",
                "filename": meta["filename"],
                "page": meta["page"],
            })
    except Exception:
        pass

    # Keyword overlap pass over notes chunks for hybrid recall
    keyword_scored = []
    query_tokens = _tokenize(search_query)
    phrase = topic_name.strip().lower()
    if query_tokens:
        all_notes = collection.get(where={"doc_type": "notes"})
        for doc, meta in zip(all_notes.get("documents", []), all_notes.get("metadatas", [])):
            lower_doc = doc.lower()
            doc_tokens = _tokenize(lower_doc)
            overlap = len(query_tokens & doc_tokens)
            if phrase and phrase in lower_doc:
                overlap += 3
            if overlap > 0:
                keyword_scored.append((overlap, doc, meta))
        keyword_scored.sort(key=lambda item: item[0], reverse=True)

    merged: List[Dict] = []
    seen = set()
    for block in vector_blocks:
        key = (block["citation"], block["content"][:80])
        if key not in seen:
            seen.add(key)
            merged.append(block)
    for _, doc, meta in keyword_scored:
        if len(merged) >= top_k:
            break
        citation = f"{meta['filename']}, Page {meta['page']}"
        key = (citation, doc[:80])
        if key not in seen:
            seen.add(key)
            merged.append({
                "content": doc,
                "citation": citation,
                "filename": meta["filename"],
                "page": meta["page"],
            })

    return merged[:top_k]


def lookup_citation_snippets(user_id: int, citation: str) -> List[Dict]:
    """Resolves a 'filename, Page N' citation back to the stored ChromaDB chunks."""
    match = re.match(r"^\s*(.+?),\s*Page\s+(\d+)\s*$", citation or "", re.IGNORECASE)
    collection = get_user_collection(user_id)
    if match:
        filename = match.group(1).strip()
        page = int(match.group(2))
        res = collection.get(where={"$and": [{"filename": filename}, {"page": page}]})
    else:
        res = collection.get(where={"filename": (citation or "").strip()})

    snippets = []
    for doc, meta in zip(res.get("documents", []), res.get("metadatas", [])):
        snippets.append({
            "content": doc,
            "citation": f"{meta['filename']}, Page {meta['page']}",
            "doc_type": meta.get("doc_type", "notes"),
        })
    return snippets[:4]


def _context_block(retrieved_blocks: List[Dict]) -> str:
    return "\n\n".join(
        f"[Source: {b['citation']}]\n{b['content']}" for b in retrieved_blocks
    )


# ---------------------------------------------------------------------------
# Stage B: Constrained generation prompts (LLM sees ONLY Stage A's output)
# ---------------------------------------------------------------------------

def build_quiz_prompt(
    topic_name: str,
    retrieved_blocks: List[Dict],
    num_questions: int = 3,
    difficulty: str = "medium",
    question_type: str = "mcq",
) -> str:
    context_str = _context_block(retrieved_blocks)
    difficulty_guide = {
        "easy": "Focus on foundational definitions and direct recall from the notes.",
        "medium": "Test conceptual understanding and straightforward application.",
        "exam": "Create challenging, exam-level synthesis or edge-case questions.",
    }.get(difficulty, "Test conceptual understanding and straightforward application.")

    if question_type == "short_answer":
        format_rule = (
            'Set "options" to null for every question and write a concise 1-2 sentence '
            'expected answer in "correct_answer".'
        )
    elif question_type == "mixed":
        format_rule = (
            'Include a mix of multiple-choice questions (with 4 strings in "options") '
            'and short-answer questions (with "options": null).'
        )
    else:
        format_rule = 'Provide 4 multiple-choice options in "options" for every question.'

    return f"""
You are a diagnostic exam generator. Create {num_questions} question(s) on "{topic_name}".

STRICT RULES:
1. {GROUNDING_RULE}
2. Difficulty level ({difficulty}): {difficulty_guide}
3. Question format ({question_type}): {format_rule}
4. Include the exact citation for every question.
5. Return valid JSON matching this schema:
   {{"questions": [{{"question": "...", "options": ["A", "B", "C", "D"] or null,
     "correct_answer": "...", "explanation": "...", "citation": "filename, Page N"}}]}}

Context:
{context_str}
"""


def build_explain_prompt(topic_name: str, student_question: str, retrieved_blocks: List[Dict]) -> str:
    context_str = _context_block(retrieved_blocks)
    return f"""
You are a grounded tutor helping a student understand "{topic_name}".
The student asked: "{student_question}"

STRICT RULES:
1. {GROUNDING_RULE}
2. Keep the explanation clear and exam-focused.
3. Return valid JSON matching this schema:
   {{"answer": "...", "citations": ["filename, Page N", "..."]}}

Context:
{context_str}
"""


def build_evaluation_prompt(question: str, retrieved_blocks: List[Dict], student_answer: str, correct_answer: str) -> str:
    context_str = _context_block(retrieved_blocks)
    return f"""
You are grading a student's answer using only the source material below.

Question: {question}
Correct answer: {correct_answer}
Student's answer: {student_answer}

STRICT RULES:
1. {GROUNDING_RULE}
2. Judge whether the student's answer is substantively correct (not just an
   exact string match) and explain why it is right or wrong, referencing the
   source material.
3. Return valid JSON matching this schema:
   {{"is_correct": true/false, "explanation": "..."}}

Context:
{context_str}
"""
