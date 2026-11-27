"""SQLAlchemy ORM models + Pydantic schemas for structured JSON outputs."""
from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, JSON
)
from sqlalchemy.orm import relationship
from pydantic import BaseModel

from database import Base


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    name = Column(String, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    documents = relationship("Document", back_populates="owner", cascade="all, delete-orphan")
    topics = relationship("Topic", back_populates="owner", cascade="all, delete-orphan")
    quiz_attempts = relationship("QuizAttempt", back_populates="owner", cascade="all, delete-orphan")
    revision_plans = relationship("RevisionPlan", back_populates="owner", cascade="all, delete-orphan")
    past_paper_questions = relationship("PastPaperQuestion", back_populates="owner", cascade="all, delete-orphan")
    chat_messages = relationship("ChatMessageRecord", back_populates="owner", cascade="all, delete-orphan")
    flashcards = relationship("Flashcard", back_populates="owner", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    filename = Column(String, nullable=False)
    doc_type = Column(String, nullable=False)  # "syllabus" | "notes" | "past_paper"
    page_count = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="documents")


class Topic(Base):
    __tablename__ = "topics"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    parent_id = Column(Integer, ForeignKey("topics.id"), nullable=True)
    past_paper_frequency = Column(Integer, default=0)
    cached_reason = Column(Text, nullable=True)
    cached_reason_group = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="topics")
    children = relationship("Topic", backref="parent", remote_side=[id])


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    attempt_group = Column(Integer, default=1)  # which "retake" this belongs to
    question = Column(Text, nullable=False)
    options = Column(JSON, nullable=True)  # list[str] for MCQ, null for short answer
    correct_answer = Column(Text, nullable=False)
    student_answer = Column(Text, nullable=True)
    is_correct = Column(Boolean, nullable=True)
    explanation = Column(Text, nullable=True)
    citation = Column(String, nullable=True)
    source_excerpt = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    answered_at = Column(DateTime, nullable=True)

    owner = relationship("User", back_populates="quiz_attempts")
    topic = relationship("Topic")


class RevisionPlan(Base):
    __tablename__ = "revision_plans"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    exam_date = Column(String, nullable=True)
    hours_per_day = Column(Float, default=2.0)
    days_left = Column(Integer, default=5)
    plan_json = Column(JSON, nullable=False)  # day-by-day schedule
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="revision_plans")


class PastPaperQuestion(Base):
    __tablename__ = "past_paper_questions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    filename = Column(String, nullable=False)
    page = Column(Integer, default=1)
    question_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="past_paper_questions")
    topic = relationship("Topic")


class ChatMessageRecord(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    topic_name = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)  # "student" | "tutor"
    text = Column(Text, nullable=False)
    citations = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="chat_messages")


class Flashcard(Base):
    __tablename__ = "flashcards"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=True)
    source_attempt_id = Column(Integer, nullable=True)
    front = Column(Text, nullable=False)
    back = Column(Text, nullable=False)
    citation = Column(String, nullable=True)
    interval_days = Column(Integer, default=0)
    ease_factor = Column(Float, default=2.5)
    repetitions = Column(Integer, default=0)
    next_review_at = Column(DateTime, default=datetime.utcnow)
    last_reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User", back_populates="flashcards")
    topic = relationship("Topic")


# ---------------------------------------------------------------------------
# Pydantic schemas (request/response + structured LLM outputs)
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    name: str


class TopicNode(BaseModel):
    name: str
    subtopics: List[str] = []


class SyllabusTopicMap(BaseModel):
    topics: List[TopicNode]


class QuizQuestion(BaseModel):
    question: str
    options: Optional[List[str]] = None
    correct_answer: str
    explanation: str
    citation: str


class QuizQuestionSet(BaseModel):
    questions: List[QuizQuestion]


class AnswerSubmission(BaseModel):
    attempt_id: int
    student_answer: str


class EvaluationResult(BaseModel):
    is_correct: bool
    explanation: str


class RevisionPlanRequest(BaseModel):
    days_left: int
    hours_per_day: float
    exam_date: Optional[str] = None


class ChatMessage(BaseModel):
    topic_name: str
    message: str


class TopicCreateRequest(BaseModel):
    name: str
    parent_id: Optional[int] = None


class TopicUpdateRequest(BaseModel):
    name: str


class MockQuizRequest(BaseModel):
    num_questions: int = 6
    difficulty: str = "exam"
    question_type: str = "mixed"


class BlockToggleRequest(BaseModel):
    block_id: str
    completed: Optional[bool] = None


class RebalancePlanRequest(BaseModel):
    days_left: Optional[int] = None
    hours_per_day: Optional[float] = None


class FlashcardGenerateRequest(BaseModel):
    topic_id: Optional[int] = None
    max_cards: int = 8


class FlashcardReviewRequest(BaseModel):
    quality: int  # 0=Again, 3=Hard, 4=Good, 5=Easy
