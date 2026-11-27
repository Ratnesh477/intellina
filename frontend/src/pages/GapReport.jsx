import { useEffect, useState } from "react";
import api from "../api";

const COLOR_STYLES = {
  red: "bg-red-50 border-red-200 text-red-700",
  yellow: "bg-amber-50 border-amber-200 text-amber-700",
  green: "bg-green-50 border-green-200 text-green-700",
};

const BADGE_STYLES = {
  red: "bg-red-100 text-red-700",
  yellow: "bg-amber-100 text-amber-700",
  green: "bg-green-100 text-green-700",
};

export default function GapReport() {
  const [report, setReport] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.get("/gap-report");
      setReport(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't load the gap report.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-semibold text-slate-900">Gap report</h2>
        <button
          onClick={load}
          className="text-sm rounded-lg bg-slate-900 text-white px-3 py-1.5 hover:bg-slate-700 transition"
        >
          Refresh
        </button>
      </div>

      {loading && <p className="text-sm text-slate-400">Loading…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}

      {!loading && report.length === 0 && !error && (
        <p className="text-sm text-slate-400">
          No topics yet — build your topic map and take a quiz first.
        </p>
      )}

      <div className="grid md:grid-cols-2 gap-4">
        {report.map((r) => (
          <div
            key={r.topic_id}
            className={`rounded-xl border p-5 ${COLOR_STYLES[r.badge_color] || "border-slate-200"}`}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">{r.topic_name}</h3>
              <span className={`text-xs font-medium rounded-full px-2 py-1 ${BADGE_STYLES[r.badge_color]}`}>
                {r.status}
              </span>
            </div>
            <p className="text-sm text-slate-600 mt-2">
              Accuracy: {r.accuracy_pct}% {r.attempted ? "" : "(not attempted)"}
            </p>
            {r.exam_frequency > 0 && (
              <p className="text-xs text-slate-500 mt-1">
                Appears in {r.exam_frequency} past-paper question{r.exam_frequency > 1 ? "s" : ""}
              </p>
            )}
            <p className="text-sm text-slate-700 mt-3">{r.reason}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
