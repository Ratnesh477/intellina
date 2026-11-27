import { useEffect, useState } from "react";
import api from "../api";
import CitationBadge from "./CitationBadge";

const QUICK_PROMPTS = [
  { label: "Summarize", prompt: "Summarize the key concepts concisely from my notes." },
  { label: "Exam traps", prompt: "What are common mistakes or exam traps on this topic?" },
  { label: "Give an example", prompt: "Give a concrete worked example based on my notes." },
  { label: "Quiz me", prompt: "Ask me one short practice question and wait for my thoughts." },
];

export default function TopicChat({ topicName }) {
  const [message, setMessage] = useState("");
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!topicName) {
      setHistory([]);
      return;
    }
    api
      .get("/chat/history", { params: { topic_name: topicName } })
      .then((res) => setHistory(res.data || []))
      .catch(() => setHistory([]));
  }, [topicName]);

  const sendQuestion = async (questionText) => {
    if (!questionText.trim() || !topicName || loading) return;
    setHistory((prev) => [...prev, { role: "student", text: questionText }]);
    setMessage("");
    setLoading(true);
    try {
      const res = await api.post("/chat/explain", {
        topic_name: topicName,
        message: questionText,
      });
      setHistory((prev) => [
        ...prev,
        { role: "tutor", text: res.data.answer, citations: res.data.citations },
      ]);
    } catch (err) {
      setHistory((prev) => [
        ...prev,
        { role: "tutor", text: err.response?.data?.detail || "Something went wrong.", citations: [] },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleAsk = async (e) => {
    e.preventDefault();
    await sendQuestion(message);
  };

  const handleClear = async () => {
    if (!topicName) return;
    try {
      await api.delete("/chat/history", { params: { topic_name: topicName } });
      setHistory([]);
    } catch {
      // ignore
    }
  };

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col h-full">
      <div className="flex items-center justify-between gap-2 mb-2">
        <h3 className="text-sm font-semibold text-slate-700 truncate">
          Explain this topic{topicName ? `: ${topicName}` : ""}
        </h3>
        {topicName && history.length > 0 && (
          <button
            type="button"
            onClick={handleClear}
            className="text-xs text-slate-400 hover:text-red-600 cursor-pointer shrink-0"
          >
            Clear
          </button>
        )}
      </div>

      {topicName && (
        <div className="flex flex-wrap gap-1.5 mb-3">
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp.label}
              type="button"
              disabled={loading}
              onClick={() => sendQuestion(qp.prompt)}
              className="text-xs bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded-full px-2.5 py-0.5 transition disabled:opacity-50 cursor-pointer"
            >
              {qp.label}
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 overflow-y-auto space-y-2 mb-3 max-h-80">
        {history.length === 0 && (
          <p className="text-xs text-slate-400">
            Ask a grounded follow-up question — answers come only from your uploaded notes and are saved per topic.
          </p>
        )}
        {history.map((h, i) => (
          <div
            key={i}
            className={`text-sm rounded-lg px-3 py-2 ${
              h.role === "student" ? "bg-indigo-50 text-indigo-900 ml-6" : "bg-slate-100 text-slate-800 mr-6"
            }`}
          >
            <p className="whitespace-pre-wrap">{h.text}</p>
            {h.citations?.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-1">
                {h.citations.map((c, j) => (
                  <CitationBadge key={j} citation={c} />
                ))}
              </div>
            )}
          </div>
        ))}
        {loading && <p className="text-xs text-slate-400">Thinking…</p>}
      </div>

      <form onSubmit={handleAsk} className="flex gap-2">
        <input
          type="text"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder={topicName ? "Ask about this topic…" : "Pick a topic first"}
          disabled={!topicName}
          className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <button
          type="submit"
          disabled={!topicName || loading}
          className="rounded-lg bg-indigo-600 text-white text-sm font-medium px-3 py-2 hover:bg-indigo-700 transition disabled:opacity-50 cursor-pointer"
        >
          Ask
        </button>
      </form>
    </div>
  );
}
