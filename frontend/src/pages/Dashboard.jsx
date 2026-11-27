import { useEffect, useState } from "react";
import api from "../api";
import ProgressChart from "../components/ProgressChart";

export default function Dashboard() {
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/progress").then((res) => {
      setHistory(res.data);
      setLoading(false);
    });
  }, []);

  return (
    <div>
      <h2 className="text-xl font-semibold text-slate-900 mb-4">Progress dashboard</h2>
      {loading && <p className="text-sm text-slate-400">Loading…</p>}
      {!loading && history.length === 0 && (
        <p className="text-sm text-slate-400">
          Take a quiz (and retake it after studying) to see your score improve here.
        </p>
      )}
      <div className="grid md:grid-cols-2 gap-4">
        {history.map((h) => (
          <div key={h.topic_id} className="bg-white border border-slate-200 rounded-xl p-5">
            <h3 className="font-semibold text-slate-800 mb-2">{h.topic_name}</h3>
            <ProgressChart series={h.series} />
            <div className="flex gap-3 mt-2 flex-wrap">
              {h.series.map((s) => (
                <span key={s.attempt} className="text-xs text-slate-500">
                  Attempt {s.attempt}: {s.accuracy_pct}%
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
