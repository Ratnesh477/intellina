import { useEffect, useState } from "react";
import api from "../api";
import CitationBadge from "../components/CitationBadge";

const REVIEW_RATINGS = [
  { quality: 0, label: "Again", style: "bg-red-100 text-red-700 hover:bg-red-200" },
  { quality: 3, label: "Hard", style: "bg-amber-100 text-amber-800 hover:bg-amber-200" },
  { quality: 4, label: "Good", style: "bg-indigo-100 text-indigo-700 hover:bg-indigo-200" },
  { quality: 5, label: "Easy", style: "bg-green-100 text-green-700 hover:bg-green-200" },
];

export default function Flashcards() {
  const [topics, setTopics] = useState([]);
  const [topicFilter, setTopicFilter] = useState("");
  const [dueOnly, setDueOnly] = useState(false);
  const [cards, setCards] = useState([]);
  const [activeIdx, setActiveIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadCards = async (due = dueOnly, topic = topicFilter) => {
    const params = { due_only: due };
    if (topic) params.topic_id = topic;
    const res = await api.get("/flashcards", { params });
    setCards(res.data);
    setActiveIdx(0);
    setFlipped(false);
  };

  useEffect(() => {
    api.get("/topics").then((res) => setTopics(res.data));
  }, []);

  useEffect(() => {
    loadCards(dueOnly, topicFilter);
  }, [dueOnly, topicFilter]);

  const handleGenerate = async () => {
    setGenerating(true);
    setError("");
    setMessage("");
    try {
      const res = await api.post("/flashcards/generate", {
        topic_id: topicFilter ? Number(topicFilter) : null,
        max_cards: 8,
      });
      await loadCards(dueOnly, topicFilter);
      setMessage(
        res.data.length > 0
          ? `Generated ${res.data.length} new flashcard(s).`
          : "No new missed questions or notes available to turn into flashcards."
      );
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't generate flashcards.");
    } finally {
      setGenerating(false);
    }
  };

  const handleReview = async (cardId, quality) => {
    try {
      await api.post(`/flashcards/${cardId}/review`, { quality });
      await loadCards(dueOnly, topicFilter);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't record review.");
    }
  };

  const handleDelete = async (cardId) => {
    try {
      await api.delete(`/flashcards/${cardId}`);
      await loadCards(dueOnly, topicFilter);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't delete flashcard.");
    }
  };

  const handleExportCsv = async () => {
    try {
      const res = await api.get("/flashcards/export", { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", "gapfinder-flashcards.csv");
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.response?.data?.detail || "Export failed.");
    }
  };

  const activeCard = cards[activeIdx] || null;
  const dueCount = cards.filter((c) => c.is_due).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">Spaced-repetition flashcards</h2>
          <p className="text-xs text-slate-500">
            Generated from missed quiz questions or notes • {dueCount} due in current view
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleGenerate}
            disabled={generating}
            className="text-sm rounded-lg bg-indigo-600 text-white font-medium px-3 py-1.5 hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
          >
            {generating ? "Generating…" : "Generate from missed questions"}
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={cards.length === 0}
            className="text-sm rounded-lg border border-slate-300 bg-white text-slate-700 px-3 py-1.5 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            Export CSV (Anki)
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-4 bg-white border border-slate-200 rounded-xl p-4">
        <div className="flex items-center gap-2">
          <label className="text-xs font-medium text-slate-600">Topic:</label>
          <select
            value={topicFilter}
            onChange={(e) => setTopicFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
          >
            <option value="">All topics</option>
            {topics.map((t) => (
              <option key={t.id} value={t.id}>{t.name}</option>
            ))}
          </select>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
          <input
            type="checkbox"
            checked={dueOnly}
            onChange={(e) => setDueOnly(e.target.checked)}
          />
          Due for review only
        </label>
      </div>

      {message && <p className="text-sm text-green-700">{message}</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}

      {activeCard ? (
        <div className="bg-white border border-slate-200 rounded-xl p-6 max-w-2xl mx-auto">
          <div className="flex items-center justify-between text-xs text-slate-500 mb-3">
            <span>
              Card {activeIdx + 1} of {cards.length} • {activeCard.topic_name}
            </span>
            <div className="flex items-center gap-2">
              <CitationBadge citation={activeCard.citation} />
              <span>Interval: {activeCard.interval_days}d</span>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setFlipped((f) => !f)}
            className="w-full min-h-40 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100/80 p-6 text-center flex flex-col items-center justify-center transition cursor-pointer"
          >
            <span className="text-xs uppercase tracking-wide text-slate-400 mb-2">
              {flipped ? "Answer" : "Prompt (click to flip)"}
            </span>
            <p className="text-base font-medium text-slate-900 whitespace-pre-wrap">
              {flipped ? activeCard.back : activeCard.front}
            </p>
          </button>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex gap-2">
              <button
                type="button"
                disabled={activeIdx === 0}
                onClick={() => {
                  setActiveIdx((i) => Math.max(0, i - 1));
                  setFlipped(false);
                }}
                className="text-xs rounded border border-slate-200 px-2.5 py-1.5 disabled:opacity-40 cursor-pointer"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={activeIdx >= cards.length - 1}
                onClick={() => {
                  setActiveIdx((i) => Math.min(cards.length - 1, i + 1));
                  setFlipped(false);
                }}
                className="text-xs rounded border border-slate-200 px-2.5 py-1.5 disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>

            {flipped && (
              <div className="flex flex-wrap gap-2">
                {REVIEW_RATINGS.map((r) => (
                  <button
                    key={r.quality}
                    type="button"
                    onClick={() => handleReview(activeCard.id, r.quality)}
                    className={`text-xs font-medium rounded-lg px-3 py-1.5 transition cursor-pointer ${r.style}`}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            )}

            <button
              type="button"
              onClick={() => handleDelete(activeCard.id)}
              className="text-xs text-red-500 hover:text-red-700 cursor-pointer"
            >
              Delete card
            </button>
          </div>
        </div>
      ) : (
        <p className="text-sm text-slate-400">
          No flashcards in this view yet. Take a quiz (or select a topic) and click{" "}
          <strong>Generate from missed questions</strong>.
        </p>
      )}
    </div>
  );
}
