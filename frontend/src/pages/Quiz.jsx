import { useEffect, useState } from "react";
import api from "../api";
import CitationBadge from "../components/CitationBadge";

function formatTimer(seconds) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export default function Quiz() {
  const [topics, setTopics] = useState([]);
  const [mode, setMode] = useState("topic"); // "topic" | "mock"
  const [topicId, setTopicId] = useState("");
  const [numQuestions, setNumQuestions] = useState(3);
  const [difficulty, setDifficulty] = useState("medium");
  const [questionType, setQuestionType] = useState("mcq");

  const [pastQuestions, setPastQuestions] = useState([]);
  const [showPastQuestions, setShowPastQuestions] = useState(false);

  const [questions, setQuestions] = useState([]);
  const [answers, setAnswers] = useState({});
  const [results, setResults] = useState({});
  const [submittingId, setSubmittingId] = useState(null);
  const [timeLeft, setTimeLeft] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/topics").then((res) => {
      setTopics(res.data);
      if (res.data.length > 0) setTopicId(String(res.data[0].id));
    });
  }, []);

  useEffect(() => {
    if (!topicId || mode !== "topic") {
      setPastQuestions([]);
      return;
    }
    api
      .get(`/topics/${topicId}/past-questions`)
      .then((res) => setPastQuestions(res.data))
      .catch(() => setPastQuestions([]));
  }, [topicId, mode]);

  useEffect(() => {
    if (timeLeft === null || timeLeft <= 0) return;
    const allAnswered = questions.length > 0 && questions.every((q) => results[q.attempt_id]);
    if (allAnswered) return;
    const id = setInterval(() => {
      setTimeLeft((prev) => (prev !== null && prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(id);
  }, [timeLeft, questions, results]);

  const handleGenerate = async () => {
    if (mode === "topic" && !topicId) return;
    setLoading(true);
    setError("");
    setQuestions([]);
    setAnswers({});
    setResults({});
    setTimeLeft(null);
    try {
      let res;
      if (mode === "mock") {
        res = await api.post("/quiz/mock/generate", {
          num_questions: Number(numQuestions),
          difficulty,
          question_type: questionType,
        });
        setTimeLeft(Number(numQuestions) * 90); // 90s per mock-exam question
      } else {
        res = await api.post(`/quiz/${topicId}/generate`, null, {
          params: {
            num_questions: Number(numQuestions),
            difficulty,
            question_type: questionType,
          },
        });
      }
      setQuestions(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't generate a quiz for this selection.");
    } finally {
      setLoading(false);
    }
  };

  const handleAnswerChange = (attemptId, value) => {
    setAnswers((prev) => ({ ...prev, [attemptId]: value }));
  };

  const handleSubmit = async (attemptId) => {
    const studentAnswer = answers[attemptId];
    if (!studentAnswer) return;
    setSubmittingId(attemptId);
    try {
      const res = await api.post("/quiz/answer", {
        attempt_id: attemptId,
        student_answer: studentAnswer,
      });
      setResults((prev) => ({ ...prev, [attemptId]: res.data }));
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't grade that answer.");
    } finally {
      setSubmittingId(null);
    }
  };

  const answeredCount = questions.filter((q) => results[q.attempt_id]).length;
  const correctCount = questions.filter((q) => results[q.attempt_id]?.is_correct).length;

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h2 className="text-xl font-semibold text-slate-900">Diagnostic quiz</h2>
        <div className="inline-flex bg-slate-100 rounded-lg p-1">
          <button
            type="button"
            onClick={() => setMode("topic")}
            className={`text-sm font-medium px-3 py-1 rounded-md transition cursor-pointer ${
              mode === "topic" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
            }`}
          >
            Single topic
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("mock");
              setNumQuestions(6);
              setDifficulty("exam");
              setQuestionType("mixed");
            }}
            className={`text-sm font-medium px-3 py-1 rounded-md transition cursor-pointer ${
              mode === "mock" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
            }`}
          >
            Timed Weak-Topics Mock Exam
          </button>
        </div>
      </div>

      <div className="bg-white border border-slate-200 rounded-xl p-4 mb-5 flex flex-wrap items-end gap-3">
        {mode === "topic" && (
          <div className="flex-1 min-w-52">
            <label className="block text-xs font-medium text-slate-600 mb-1">Topic</label>
            <select
              value={topicId}
              onChange={(e) => setTopicId(e.target.value)}
              disabled={topics.length === 0}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50 disabled:text-slate-400"
            >
              {topics.length === 0 && (
                <option value="">No topics yet — build your topic map on Upload first</option>
              )}
              {topics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.parent_id ? "— " : ""}
                  {t.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Questions</label>
          <select
            value={numQuestions}
            onChange={(e) => setNumQuestions(Number(e.target.value))}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value={3}>3</option>
            <option value={5}>5</option>
            <option value={6}>6</option>
            <option value={10}>10</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Difficulty</label>
          <select
            value={difficulty}
            onChange={(e) => setDifficulty(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="easy">Easy</option>
            <option value="medium">Medium</option>
            <option value="exam">Exam-level</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">Format</label>
          <select
            value={questionType}
            onChange={(e) => setQuestionType(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="mcq">Multiple choice</option>
            <option value="short_answer">Short answer</option>
            <option value="mixed">Mixed</option>
          </select>
        </div>

        <button
          onClick={handleGenerate}
          disabled={loading || topics.length === 0 || (mode === "topic" && !topicId)}
          className="rounded-lg bg-indigo-600 text-white font-medium px-4 py-2 text-sm hover:bg-indigo-700 transition disabled:opacity-50 cursor-pointer"
        >
          {loading ? "Generating…" : mode === "mock" ? "Start mock exam" : "Generate quiz"}
        </button>
      </div>

      {mode === "topic" && pastQuestions.length > 0 && (
        <div className="mb-5 bg-amber-50/70 border border-amber-200 rounded-xl p-4">
          <button
            type="button"
            onClick={() => setShowPastQuestions((v) => !v)}
            className="text-sm font-medium text-amber-900 flex items-center justify-between w-full cursor-pointer"
          >
            <span>Past-paper questions for this topic ({pastQuestions.length})</span>
            <span className="text-xs underline">{showPastQuestions ? "Hide" : "Show"}</span>
          </button>
          {showPastQuestions && (
            <ul className="mt-3 space-y-2">
              {pastQuestions.map((pq) => (
                <li key={pq.id} className="text-sm bg-white border border-amber-200 rounded-lg p-3">
                  <p className="text-slate-800">{pq.question_text}</p>
                  <p className="text-xs text-slate-400 mt-1">
                    {pq.filename}, Page {pq.page}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {(timeLeft !== null || questions.length > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4 text-sm">
          {questions.length > 0 && (
            <span className="text-slate-600">
              Progress: {answeredCount}/{questions.length} answered • Score: {correctCount}/{answeredCount || 0}
            </span>
          )}
          {timeLeft !== null && (
            <span
              className={`font-mono font-semibold px-3 py-1 rounded-full ${
                timeLeft === 0
                  ? "bg-red-100 text-red-700"
                  : timeLeft < 60
                    ? "bg-amber-100 text-amber-800"
                    : "bg-indigo-50 text-indigo-700"
              }`}
            >
              {timeLeft === 0 ? "Time's up!" : `Time left: ${formatTimer(timeLeft)}`}
            </span>
          )}
        </div>
      )}

      {error && <p className="text-sm text-red-600 mb-4">{error}</p>}

      <div className="space-y-4">
        {questions.map((q, idx) => {
          const result = results[q.attempt_id];
          return (
            <div key={q.attempt_id} className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="flex items-start justify-between gap-4">
                <div>
                  {q.topic_name && mode === "mock" && (
                    <span className="inline-block text-xs font-medium bg-indigo-50 text-indigo-700 rounded-full px-2 py-0.5 mb-1.5">
                      {q.topic_name}
                    </span>
                  )}
                  <p className="font-medium text-slate-800">
                    {idx + 1}. {q.question}
                  </p>
                </div>
                <CitationBadge citation={q.citation} excerpt={q.source_excerpt} />
              </div>

              <div className="mt-3 space-y-2">
                {q.options ? (
                  q.options.map((opt) => (
                    <label key={opt} className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                      <input
                        type="radio"
                        name={`q-${q.attempt_id}`}
                        value={opt}
                        disabled={!!result}
                        checked={answers[q.attempt_id] === opt}
                        onChange={() => handleAnswerChange(q.attempt_id, opt)}
                      />
                      {opt}
                    </label>
                  ))
                ) : (
                  <textarea
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    rows={3}
                    disabled={!!result}
                    value={answers[q.attempt_id] || ""}
                    onChange={(e) => handleAnswerChange(q.attempt_id, e.target.value)}
                    placeholder="Type your short answer…"
                  />
                )}
              </div>

              {!result && (
                <button
                  onClick={() => handleSubmit(q.attempt_id)}
                  disabled={!answers[q.attempt_id] || submittingId === q.attempt_id}
                  className="mt-3 text-sm rounded-lg bg-slate-900 text-white px-3 py-1.5 hover:bg-slate-700 transition disabled:opacity-50 cursor-pointer"
                >
                  {submittingId === q.attempt_id ? "Grading…" : "Submit answer"}
                </button>
              )}

              {result && (
                <div
                  className={`mt-3 rounded-lg p-3 text-sm ${
                    result.is_correct ? "bg-green-50 text-green-800" : "bg-red-50 text-red-800"
                  }`}
                >
                  <p className="font-medium">{result.is_correct ? "Correct" : "Not quite"}</p>
                  <p className="mt-1">{result.explanation}</p>
                  {!result.is_correct && (
                    <p className="mt-1 text-xs text-slate-600">
                      Expected: {result.correct_answer}
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
