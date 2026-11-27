import { useState } from "react";
import api from "../api";

/**
 * Clickable citation badge that opens an inline/modal source excerpt preview
 * using either a preloaded excerpt or a live lookup against `/citations/excerpt`.
 */
export default function CitationBadge({ citation, excerpt }) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [snippets, setSnippets] = useState([]);

  if (!citation) return null;

  const handleOpen = async () => {
    setOpen(true);
    if (excerpt) {
      setSnippets([{ citation, content: excerpt }]);
      return;
    }
    setLoading(true);
    try {
      const res = await api.get("/citations/excerpt", { params: { citation } });
      setSnippets(res.data.snippets || []);
    } catch {
      setSnippets([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        title="View source excerpt"
        className="text-xs bg-slate-100 hover:bg-indigo-50 hover:text-indigo-700 border border-slate-200 text-slate-600 rounded-full px-2.5 py-0.5 whitespace-nowrap transition cursor-pointer"
      >
        {citation}
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4"
          onClick={() => setOpen(false)}
        >
          <div
            className="bg-white rounded-xl border border-slate-200 max-w-lg w-full p-5 shadow-lg space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3">
              <h4 className="text-sm font-semibold text-slate-900">Source Excerpt — {citation}</h4>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="text-xs text-slate-500 hover:text-slate-800 px-2 py-1 rounded border border-slate-200"
              >
                Close
              </button>
            </div>
            {loading && <p className="text-sm text-slate-400">Loading excerpt…</p>}
            {!loading && snippets.length === 0 && (
              <p className="text-sm text-slate-500">No stored note snippet matched this citation.</p>
            )}
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {snippets.map((s, idx) => (
                <div key={idx} className="text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3 whitespace-pre-wrap">
                  {s.content}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
