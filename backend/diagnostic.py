"""
Step 5: Diagnostic Quiz & Answer Evaluator
Step 6: Gap Report (Weak / Medium / Strong classification)
Step 7: Adaptive Revision Plan (priority-ordered, time-boxed schedule)
"""
from datetime import datetime, timedelta
import csv
import io
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

import models
from rag_engine import retrieve_topic_context, build_quiz_prompt, build_evaluation_prompt
from llm_provider import generate_json


def _match_excerpt(citation: str, retrieved: List[Dict]) -> str:
    """Finds the best retrieved snippet matching a question's citation."""
    cit_lower = (citation or "").lower()
    for block in retrieved:
        if block["citation"].lower() == cit_lower or block["citation"].lower() in cit_lower:
            return block["content"]
    return retrieved[0]["content"] if retrieved else ""


# ---------------------------------------------------------------------------
# Step 5: Diagnostic quiz generation + grading
# ---------------------------------------------------------------------------

def generate_quiz_for_topic(
    db: Session,
    user_id: int,
    topic: models.Topic,
    num_questions: int = 3,
    attempt_group: int = 1,
    difficulty: str = "medium",
    question_type: str = "mcq",
) -> List[models.QuizAttempt]:
    retrieved = retrieve_topic_context(user_id, topic.name)
    if not retrieved:
        return []

    prompt = build_quiz_prompt(
        topic.name,
        retrieved,
        num_questions=num_questions,
        difficulty=difficulty,
        question_type=question_type,
    )
    parsed = generate_json(prompt)

    attempts = []
    for q in parsed.get("questions", []):
        options = q.get("options")
        if question_type == "short_answer" or not isinstance(options, list) or len(options) == 0:
            options = None
        citation = q.get("citation", "")
        attempt = models.QuizAttempt(
            user_id=user_id,
            topic_id=topic.id,
            attempt_group=attempt_group,
            question=q["question"],
            options=options,
            correct_answer=q["correct_answer"],
            citation=citation,
            source_excerpt=_match_excerpt(citation, retrieved),
            explanation=q.get("explanation", ""),  # model answer rationale
        )
        db.add(attempt)
        attempts.append(attempt)
    db.commit()
    for a in attempts:
        db.refresh(a)
    return attempts


def generate_mock_exam(
    db: Session,
    user_id: int,
    num_questions: int = 6,
    difficulty: str = "exam",
    question_type: str = "mixed",
) -> List[Dict]:
    """
    Generates a mixed diagnostic mock exam weighted toward the student's Weak
    and high-exam-frequency topics.
    """
    gap_report = build_gap_report(db, user_id)
    if not gap_report:
        return []

    # Prioritize Weak / high-frequency topics, falling back across all topics
    prioritized = sorted(
        gap_report,
        key=lambda r: (r["status"] == "Weak", r["priority_score"], r["exam_frequency"]),
        reverse=True,
    )
    topics_by_id = {
        t.id: t for t in db.query(models.Topic).filter(models.Topic.user_id == user_id).all()
    }
    selected = [topics_by_id[r["topic_id"]] for r in prioritized if r["topic_id"] in topics_by_id]
    selected = selected[: min(num_questions, max(1, len(selected)))]
    if not selected:
        return []

    base_per_topic = max(1, num_questions // len(selected))
    remainder = num_questions - base_per_topic * len(selected)

    output: List[Dict] = []
    for idx, topic in enumerate(selected):
        q_count = base_per_topic + (1 if idx < remainder else 0)
        if q_count <= 0:
            continue
        prior = db.query(models.QuizAttempt).filter(
            models.QuizAttempt.topic_id == topic.id,
            models.QuizAttempt.user_id == user_id,
        ).all()
        attempt_group = max((a.attempt_group for a in prior), default=0) + 1
        attempts = generate_quiz_for_topic(
            db, user_id, topic, num_questions=q_count, attempt_group=attempt_group,
            difficulty=difficulty, question_type=question_type,
        )
        for a in attempts:
            output.append({
                "attempt_id": a.id,
                "topic_id": topic.id,
                "topic_name": topic.name,
                "question": a.question,
                "options": a.options,
                "citation": a.citation,
                "source_excerpt": a.source_excerpt or "",
            })
    return output[:num_questions]


def grade_answer(db: Session, attempt: models.QuizAttempt, student_answer: str) -> models.QuizAttempt:
    topic = attempt.topic
    retrieved = retrieve_topic_context(attempt.user_id, topic.name)
    prompt = build_evaluation_prompt(
        attempt.question, retrieved, student_answer, attempt.correct_answer
    )
    result = generate_json(prompt)

    attempt.student_answer = student_answer
    attempt.is_correct = bool(result.get("is_correct"))
    attempt.explanation = result.get("explanation", attempt.explanation)
    attempt.answered_at = datetime.utcnow()
    # Invalidate cached gap diagnosis when a new answer is recorded
    if topic.cached_reason_group == attempt.attempt_group:
        topic.cached_reason_group = None
    db.commit()
    db.refresh(attempt)
    return attempt


# ---------------------------------------------------------------------------
# Step 6: Gap classification
# ---------------------------------------------------------------------------

def classify_topic_gap(correct: int, total: int, exam_frequency: int) -> Dict:
    accuracy = (correct / total) if total > 0 else 0.0

    if accuracy < 0.50:
        status = "Weak"
        color = "red"
    elif accuracy < 0.80:
        status = "Medium"
        color = "yellow"
    else:
        status = "Strong"
        color = "green"

    # Higher score = higher urgency in the revision plan
    priority_score = round((1.0 - accuracy) * (1 + exam_frequency * 0.2), 2)

    return {
        "accuracy_pct": round(accuracy * 100, 1),
        "status": status,
        "badge_color": color,
        "priority_score": priority_score,
    }


DIAGNOSIS_REASON_SYSTEM = (
    "You are a study diagnostician. Given a topic and the student's wrong "
    "answers, write one concise sentence (max 30 words) explaining exactly what "
    "conceptual gap caused the mistakes. Return ONLY valid JSON: "
    '{"reason": "..."}'
)


def build_gap_report(db: Session, user_id: int) -> List[Dict]:
    """
    Aggregates the *latest attempt_group* of quiz results per topic, classifies
    each topic, and asks the LLM for a one-line diagnostic reason behind any
    wrong answers. Topics never attempted are reported as unattempted/Weak if
    they carry exam weightage, per the spec.
    """
    topics = db.query(models.Topic).filter(models.Topic.user_id == user_id).all()
    report = []
    cache_dirty = False

    for topic in topics:
        attempts = (
            db.query(models.QuizAttempt)
            .filter(
                models.QuizAttempt.user_id == user_id,
                models.QuizAttempt.topic_id == topic.id,
                models.QuizAttempt.answered_at.isnot(None),
            )
            .all()
        )
        if not attempts:
            entry = {
                "topic_id": topic.id,
                "topic_name": topic.name,
                "attempted": False,
                "accuracy_pct": 0.0,
                "status": "Weak" if topic.past_paper_frequency > 0 else "Medium",
                "badge_color": "red" if topic.past_paper_frequency > 0 else "yellow",
                "priority_score": round(1.0 * (1 + topic.past_paper_frequency * 0.2), 2),
                "reason": "Not attempted yet.",
                "exam_frequency": topic.past_paper_frequency,
            }
            report.append(entry)
            continue

        # Use only the most recent attempt_group so retakes supersede old scores
        latest_group = max(a.attempt_group for a in attempts)
        latest_attempts = [a for a in attempts if a.attempt_group == latest_group]
        correct = sum(1 for a in latest_attempts if a.is_correct)
        total = len(latest_attempts)

        classification = classify_topic_gap(correct, total, topic.past_paper_frequency)

        wrong = [a for a in latest_attempts if not a.is_correct]
        reason = "All recent questions answered correctly."
        if wrong:
            if topic.cached_reason and topic.cached_reason_group == latest_group:
                reason = topic.cached_reason
            else:
                wrong_summary = "; ".join(
                    f"Q: {a.question[:120]} | Given: {a.student_answer}" for a in wrong
                )
                try:
                    prompt = f"{DIAGNOSIS_REASON_SYSTEM}\n\nTopic: {topic.name}\nMissed {len(wrong)}/{total} questions.\n{wrong_summary}"
                    parsed = generate_json(prompt, system_instruction=DIAGNOSIS_REASON_SYSTEM)
                    reason = parsed.get("reason", reason)
                    topic.cached_reason = reason
                    topic.cached_reason_group = latest_group
                    cache_dirty = True
                except Exception:
                    reason = f"Missed {len(wrong)}/{total} questions on {topic.name}."

        report.append({
            "topic_id": topic.id,
            "topic_name": topic.name,
            "attempted": True,
            **classification,
            "reason": reason,
            "exam_frequency": topic.past_paper_frequency,
        })

    if cache_dirty:
        db.commit()
    report.sort(key=lambda r: r["priority_score"], reverse=True)
    return report


# ---------------------------------------------------------------------------
# Step 7: Adaptive revision plan, rebalancing & export
# ---------------------------------------------------------------------------

def _pack_schedule(active_topics: List[Dict], days_left: int, hours_per_day: float) -> Dict:
    total_hours = days_left * hours_per_day
    if not active_topics:
        return {"days": [], "note": "All topics are currently Strong — nice work!"}

    total_priority = sum(t["priority_score"] for t in active_topics) or 1.0
    for t in active_topics:
        if "allocated_hours" not in t:
            t["allocated_hours"] = round((t["priority_score"] / total_priority) * total_hours, 1)

    days: List[Dict] = [{"day": i + 1, "blocks": []} for i in range(days_left)]
    day_capacity = [hours_per_day] * days_left

    for t in active_topics:
        remaining = t["allocated_hours"]
        for i in range(days_left):
            if remaining <= 0:
                break
            if day_capacity[i] <= 0:
                continue
            block_hours = round(min(remaining, day_capacity[i], 1.5), 1)
            if block_hours <= 0:
                continue
            block_idx = len(days[i]["blocks"])
            days[i]["blocks"].append({
                "id": f"d{i + 1}_b{block_idx}",
                "topic_name": t["topic_name"],
                "status": t["status"],
                "hours": block_hours,
                "reason": t["reason"],
                "completed": False,
            })
            day_capacity[i] -= block_hours
            remaining -= block_hours

    return {"days": [d for d in days if d["blocks"]], "topics_covered": len(active_topics)}


def build_revision_plan(db: Session, user_id: int, days_left: int, hours_per_day: float) -> Dict:
    gap_report = build_gap_report(db, user_id)
    if not gap_report:
        return {"days": [], "note": "No topics yet — upload material and build your topic map first."}

    active_topics = [t for t in gap_report if t["status"] != "Strong"]
    active_topics.sort(key=lambda t: t["priority_score"], reverse=True)
    return _pack_schedule(active_topics, days_left, hours_per_day)


def rebalance_revision_plan(
    db: Session,
    user_id: int,
    plan: models.RevisionPlan,
    days_left: Optional[int] = None,
    hours_per_day: Optional[float] = None,
) -> Dict:
    """
    Preserves completed study blocks' progress and redistributes remaining hours
    across the remaining days using current topic gap priorities.
    """
    existing_days = (plan.plan_json or {}).get("days", [])
    completed_blocks: List[Dict] = []
    completed_hours_by_topic: Dict[str, float] = {}
    for day in existing_days:
        for block in day.get("blocks", []):
            if block.get("completed"):
                completed_blocks.append(block)
                tname = block.get("topic_name", "")
                completed_hours_by_topic[tname] = completed_hours_by_topic.get(tname, 0.0) + float(block.get("hours", 0))

    target_days = days_left if days_left and days_left > 0 else max(1, plan.days_left)
    target_hours = hours_per_day if hours_per_day and hours_per_day > 0 else plan.hours_per_day

    gap_report = build_gap_report(db, user_id)
    if not gap_report:
        return {"days": [], "note": "No topics yet — upload material and build your topic map first."}

    active_topics = [t for t in gap_report if t["status"] != "Strong"]
    active_topics.sort(key=lambda t: t["priority_score"], reverse=True)
    if not active_topics:
        return {"days": [], "note": "All topics are currently Strong — nice work!"}

    total_budget = target_days * target_hours
    total_priority = sum(t["priority_score"] for t in active_topics) or 1.0
    remaining_topics: List[Dict] = []
    for t in active_topics:
        raw_hours = round((t["priority_score"] / total_priority) * total_budget, 1)
        done = completed_hours_by_topic.get(t["topic_name"], 0.0)
        left = round(max(0.0, raw_hours - done), 1)
        if left > 0:
            t_copy = dict(t)
            t_copy["allocated_hours"] = left
            remaining_topics.append(t_copy)

    if not remaining_topics:
        return {
            "days": [{"day": 1, "blocks": completed_blocks}] if completed_blocks else [],
            "topics_covered": len(active_topics),
            "note": "All scheduled revision blocks are completed!",
        }

    rebalanced = _pack_schedule(remaining_topics, target_days, target_hours)
    if completed_blocks:
        rebalanced["completed_hours"] = round(sum(completed_hours_by_topic.values()), 1)
    return rebalanced


def render_revision_plan_markdown(plan: models.RevisionPlan) -> str:
    lines = ["# GapFinder AI — Revision Plan"]
    if plan.exam_date:
        lines.append(f"- **Exam date:** {plan.exam_date}")
    lines.append(f"- **Schedule:** {plan.days_left} day(s), {plan.hours_per_day}h/day")
    lines.append("")
    for day in (plan.plan_json or {}).get("days", []):
        lines.append(f"## Day {day['day']}")
        for b in day.get("blocks", []):
            check = "x" if b.get("completed") else " "
            lines.append(
                f"- [{check}] **{b['topic_name']}** ({b['status']}, {b['hours']}h) — {b.get('reason', '')}"
            )
        lines.append("")
    return "\n".join(lines)


def render_revision_plan_ics(plan: models.RevisionPlan) -> str:
    base_date = datetime.utcnow().date() + timedelta(days=1)
    if plan.exam_date:
        try:
            exam_dt = datetime.strptime(plan.exam_date, "%Y-%m-%d").date()
            candidate = exam_dt - timedelta(days=max(1, plan.days_left))
            if candidate >= datetime.utcnow().date():
                base_date = candidate
        except ValueError:
            pass

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GapFinder AI//Revision Plan//EN",
    ]
    for day in (plan.plan_json or {}).get("days", []):
        event_date = base_date + timedelta(days=day["day"] - 1)
        hour_cursor = 9.0
        for idx, b in enumerate(day.get("blocks", [])):
            start_h = int(hour_cursor)
            start_m = int(round((hour_cursor - start_h) * 60))
            end_cursor = hour_cursor + float(b.get("hours", 1.0))
            end_h = int(end_cursor)
            end_m = int(round((end_cursor - end_h) * 60))
            hour_cursor = end_cursor + 0.25

            dt_start = f"{event_date.strftime('%Y%m%d')}T{start_h:02d}{start_m:02d}00"
            dt_end = f"{event_date.strftime('%Y%m%d')}T{end_h:02d}{end_m:02d}00"
            summary = f"Study: {b['topic_name']} ({b['status']})"
            desc = (b.get("reason") or "").replace("\n", " ")
            lines.extend([
                "BEGIN:VEVENT",
                f"UID:gapfinder-{plan.id}-d{day['day']}-{idx}@local",
                f"DTSTART:{dt_start}",
                f"DTEND:{dt_end}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{desc}",
                "END:VEVENT",
            ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


# ---------------------------------------------------------------------------
# Flashcards & SM-2 Spaced Repetition
# ---------------------------------------------------------------------------

FLASHCARD_SYSTEM = (
    "You create concise, high-yield study flashcards from missed exam questions "
    "and study notes. Return ONLY valid JSON matching: "
    '{"cards": [{"front": "clear question/prompt", "back": "concise accurate answer", "citation": "filename, Page N"}]}'
)


def generate_flashcards(
    db: Session, user_id: int, topic_id: Optional[int] = None, max_cards: int = 8
) -> List[models.Flashcard]:
    existing_attempt_ids = {
        c.source_attempt_id
        for c in db.query(models.Flashcard)
        .filter(models.Flashcard.user_id == user_id, models.Flashcard.source_attempt_id.isnot(None))
        .all()
    }

    query = db.query(models.QuizAttempt).filter(
        models.QuizAttempt.user_id == user_id,
        models.QuizAttempt.is_correct.is_(False),
    )
    if topic_id is not None:
        query = query.filter(models.QuizAttempt.topic_id == topic_id)
    missed = [a for a in query.order_by(models.QuizAttempt.answered_at.desc()).all() if a.id not in existing_attempt_ids]

    created: List[models.Flashcard] = []
    if missed:
        grouped: Dict[int, List[models.QuizAttempt]] = {}
        for a in missed[:max_cards]:
            grouped.setdefault(a.topic_id, []).append(a)

        for tid, attempts in grouped.items():
            topic = db.query(models.Topic).filter(models.Topic.id == tid).first()
            topic_name = topic.name if topic else "Study Material"
            notes = retrieve_topic_context(user_id, topic_name, top_k=3)
            context_str = "\n".join(f"[{n['citation']}] {n['content']}" for n in notes)
            missed_str = "\n".join(
                f"- Q: {a.question}\n  Expected: {a.correct_answer}\n  Student answered: {a.student_answer}\n  Citation: {a.citation}"
                for a in attempts
            )
            prompt = (
                f"{FLASHCARD_SYSTEM}\n\nTopic: {topic_name}\n"
                f"Generate {len(attempts)} flashcard(s) fixing the misconceptions below.\n\n"
                f"Missed questions:\n{missed_str}\n\nNotes context:\n{context_str}"
            )
            parsed = generate_json(prompt, system_instruction=FLASHCARD_SYSTEM)
            cards_json = parsed.get("cards", [])
            for idx, card_data in enumerate(cards_json):
                src = attempts[idx] if idx < len(attempts) else attempts[0]
                card = models.Flashcard(
                    user_id=user_id,
                    topic_id=tid,
                    source_attempt_id=src.id,
                    front=card_data["front"],
                    back=card_data["back"],
                    citation=card_data.get("citation") or src.citation or "",
                )
                db.add(card)
                created.append(card)
        db.commit()
        for c in created:
            db.refresh(c)
        return created

    # Fallback: generate flashcards from notes for the requested topic (or top priority topic)
    target_topic = None
    if topic_id is not None:
        target_topic = db.query(models.Topic).filter(
            models.Topic.id == topic_id, models.Topic.user_id == user_id
        ).first()
    else:
        target_topic = db.query(models.Topic).filter(models.Topic.user_id == user_id).first()
    if not target_topic:
        return []

    notes = retrieve_topic_context(user_id, target_topic.name, top_k=4)
    if not notes:
        return []
    context_str = "\n".join(f"[{n['citation']}] {n['content']}" for n in notes)
    count = min(max_cards, 5)
    prompt = (
        f"{FLASHCARD_SYSTEM}\n\nTopic: {target_topic.name}\n"
        f"Create {count} high-yield flashcards from these notes ONLY.\n\n{context_str}"
    )
    parsed = generate_json(prompt, system_instruction=FLASHCARD_SYSTEM)
    for card_data in parsed.get("cards", []):
        card = models.Flashcard(
            user_id=user_id,
            topic_id=target_topic.id,
            front=card_data["front"],
            back=card_data["back"],
            citation=card_data.get("citation", ""),
        )
        db.add(card)
        created.append(card)
    db.commit()
    for c in created:
        db.refresh(c)
    return created


def review_flashcard_sm2(db: Session, card: models.Flashcard, quality: int) -> models.Flashcard:
    """Applies SM-2 spaced-repetition scheduling (quality in 0..5)."""
    q = max(0, min(5, int(quality)))
    ef = float(card.ease_factor or 2.5)
    reps = int(card.repetitions or 0)
    interval = int(card.interval_days or 0)

    if q < 3:
        reps = 0
        interval = 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ef))
        reps += 1

    ef = max(1.3, ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
    now = datetime.utcnow()
    card.repetitions = reps
    card.interval_days = interval
    card.ease_factor = round(ef, 2)
    card.last_reviewed_at = now
    card.next_review_at = now + timedelta(days=interval)
    db.commit()
    db.refresh(card)
    return card


def export_flashcards_csv(cards: List[models.Flashcard]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Front", "Back", "Topic", "Citation"])
    for c in cards:
        topic_name = c.topic.name if c.topic else ""
        writer.writerow([c.front, c.back, topic_name, c.citation or ""])
    return buf.getvalue()
