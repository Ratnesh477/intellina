import { useEffect, useState } from "react";
import api from "../api";
import TopicChat from "../components/TopicChat";

const STATUS_STYLES = {
  Weak: "bg-red-100 text-red-700",
  Medium: "bg-amber-100 text-amber-700",
  Strong: "bg-green-100 text-green-700",
};

export default function RevisionPlan() {
  const [daysLeft, setDaysLeft] = useState(5);
  const [hoursPerDay, setHoursPerDay] = useState(2);
  const [examDate, setExamDate] = useState("");
  const [plan, setPlan] = useState({ days: [] });
  const [loading, setLoading] = useState(false);
  const [rebalancing, setRebalancing] = useState(false);
  const [error, setError] = useState("");
  const [selectedTopic, setSelectedTopic] = useState("");

  const loadLatest = async () => {
    try {
      const res = await api.get("/revision-plan/latest");
      setPlan(res.data);
      if (res.data.days_left) setDaysLeft(res.data.days_left);
      if (res.data.hours_per_day) setHoursPerDay(res.data.hours_per_day);
      if (res.data.exam_date) setExamDate(res.data.exam_date);
    } catch {
      // no plan yet
    }
  };

  useEffect(() => {
    loadLatest();
  }, []);

  const handleGenerate = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res = await api.post("/revision-plan", {
        days_left: Number(daysLeft),
        hours_per_day: Number(hoursPerDay),
        exam_date: examDate || null,
      });
      setPlan(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't build a revision plan.");
    } finally {
      setLoading(false);
    }
  };

  const handleToggleBlock = async (blockId) => {
    if (!plan.plan_id) return;
    setError("");
    try {
      const res = await api.patch(`/revision-plan/${plan.plan_id}/blocks/toggle`, {
        block_id: blockId,
      });
      setPlan(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't update study block.");
    }
  };

  const handleRebalance = async () => {
    if (!plan.plan_id) return;
    setRebalancing(true);
    setError("");
    try {
      const res = await api.post(`/revision-plan/${plan.plan_id}/rebalance`, {
        days_left: Number(daysLeft),
        hours_per_day: Number(hoursPerDay),
      });
      setPlan(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't rebalance plan.");
    } finally {
      setRebalancing(false);
    }
  };

  const handleExport = async (format) => {
    if (!plan.plan_id) return;
    try {
      const res = await api.get(`/revision-plan/${plan.plan_id}/export`, {
        params: { format },
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", `revision-plan.${format}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.response?.data?.detail || "Export failed.");
    }
  };

  const allBlocks = (plan.days || []).flatMap((d) => d.blocks || []);
  const totalHours = allBlocks.reduce((acc, b) => acc + Number(b.hours || 0), 0);
  const completedHours = allBlocks
    .filter((b) => b.completed)
    .reduce((acc, b) => acc + Number(b.hours || 0), 0);
  const progressPct = totalHours > 0 ? Math.round((completedHours / totalHours) * 100) : 0;

  return (
    <div className="grid lg:grid-cols-3 gap-8">
      <div className="lg:col-span-2">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <h2 className="text-xl font-semibold text-slate-900">Adaptive revision plan</h2>
          {plan.plan_id && (
            <div className="flex flex-wrap gap-2 print:hidden">
              <button
                type="button"
                onClick={handleRebalance}
                disabled={rebalancing}
                className="text-xs rounded-lg bg-slate-900 text-white px-3 py-1.5 hover:bg-slate-700 disabled:opacity-50 cursor-pointer"
              >
                {rebalancing ? "Rebalancing…" : "Auto-rebalance"}
              </button>
              <button
                type="button"
                onClick={() => handleExport("ics")}
                className="text-xs rounded-lg border border-slate-300 bg-white text-slate-700 px-3 py-1.5 hover:bg-slate-50 cursor-pointer"
              >
                Export .ics
              </button>
              <button
                type="button"
                onClick={() => handleExport("md")}
                className="text-xs rounded-lg border border-slate-300 bg-white text-slate-700 px-3 py-1.5 hover:bg-slate-50 cursor-pointer"
              >
                Export .md
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="text-xs rounded-lg border border-slate-300 bg-white text-slate-700 px-3 py-1.5 hover:bg-slate-50 cursor-pointer"
              >
                Print / PDF
              </button>
            </div>
          )}
        </div>

        <form onSubmit={handleGenerate} className="bg-white border border-slate-200 rounded-xl p-5 flex flex-wrap items-end gap-4 mb-6 print:hidden">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Days left</label>
            <input
              type="number"
              min={1}
              value={daysLeft}
              onChange={(e) => setDaysLeft(e.target.value)}
              className="w-28 rounded-lg border border-slate-300 px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Hours / day</label>
            <input
              type="number"
              min={0.5}
              step={0.5}
              value={hoursPerDay}
              onChange={(e) => setHoursPerDay(e.target.value)}
              className="w-28 rounded-lg border border-slate-300 px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Exam date (optional)</label>
            <input
              type="date"
              value={examDate}
              onChange={(e) => setExamDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="rounded-lg bg-indigo-600 text-white font-medium px-4 py-2 hover:bg-indigo-700 transition disabled:opacity-50 cursor-pointer"
          >
            {loading ? "Building…" : "Build plan"}
          </button>
        </form>

        {allBlocks.length > 0 && (
          <div className="bg-white border border-slate-200 rounded-xl p-4 mb-4">
            <div className="flex justify-between text-xs font-medium text-slate-600 mb-1.5">
              <span>Completed {completedHours.toFixed(1)}h of {totalHours.toFixed(1)}h</span>
              <span>{progressPct}%</span>
            </div>
            <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
              <div
                className="h-full bg-indigo-600 transition-all"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
        )}

        {error && <p className="text-sm text-red-600 mb-4">{error}</p>}
        {plan.note && <p className="text-sm text-slate-500 mb-4">{plan.note}</p>}

        <div className="space-y-4">
          {(plan.days || []).map((day) => (
            <div key={day.day} className="bg-white border border-slate-200 rounded-xl p-5">
              <h3 className="font-semibold text-slate-800 mb-3">Day {day.day}</h3>
              <div className="space-y-2">
                {day.blocks.map((b, i) => {
                  const blockId = b.id || `d${day.day}_b${i}`;
                  return (
                    <div
                      key={blockId}
                      className={`flex items-center justify-between gap-3 rounded-lg px-3 py-2 transition ${
                        b.completed ? "bg-green-50/70 border border-green-200" : "bg-slate-50 hover:bg-slate-100"
                      }`}
                    >
                      <div className="flex items-start gap-3 flex-1 min-w-0">
                        <input
                          type="checkbox"
                          checked={!!b.completed}
                          onChange={() => handleToggleBlock(blockId)}
                          className="mt-1 h-4 w-4 rounded border-slate-300 text-indigo-600 cursor-pointer"
                        />
                        <button
                          type="button"
                          onClick={() => setSelectedTopic(b.topic_name)}
                          className="text-left flex-1 min-w-0 cursor-pointer"
                        >
                          <span
                            className={`text-sm font-medium ${
                              b.completed ? "line-through text-slate-400" : "text-slate-800"
                            }`}
                          >
                            {b.topic_name}
                          </span>
                          <span className={`ml-2 text-xs rounded-full px-2 py-0.5 ${STATUS_STYLES[b.status] || ""}`}>
                            {b.status}
                          </span>
                          <p className="text-xs text-slate-500 mt-0.5">{b.reason}</p>
                        </button>
                      </div>
                      <span className="text-sm text-slate-500 whitespace-nowrap">{b.hours}h</span>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="print:hidden">
        <TopicChat topicName={selectedTopic} />
      </div>
    </div>
  );
}
