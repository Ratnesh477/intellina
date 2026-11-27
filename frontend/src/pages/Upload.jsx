import { useEffect, useRef, useState } from "react";
import api from "../api";

const DOC_TYPES = [
  { value: "syllabus", label: "Syllabus" },
  { value: "notes", label: "Study Material / Notes" },
  { value: "past_paper", label: "Past Exam Paper" },
];

const EMBEDDING_OPTIONS = [
  { value: "local", label: "Local Keyword (HashingVectorizer — offline)" },
  { value: "gemini", label: "Gemini Semantic Embeddings" },
  { value: "openai", label: "OpenAI Semantic Embeddings" },
];

export default function Upload() {
  const [docType, setDocType] = useState("syllabus");
  const [file, setFile] = useState(null);
  const fileInputRef = useRef(null);
  const [documents, setDocuments] = useState([]);
  const [topics, setTopics] = useState([]);
  const [embeddingProvider, setEmbeddingProvider] = useState("local");
  const [savingEmbedding, setSavingEmbedding] = useState(false);

  const [newTopicName, setNewTopicName] = useState("");
  const [addingSubTo, setAddingSubTo] = useState(null);
  const [subtopicName, setSubtopicName] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [editingName, setEditingName] = useState("");

  const [pastQuestionsModal, setPastQuestionsModal] = useState(null); // { topicName, items }
  const [uploading, setUploading] = useState(false);
  const [buildingMap, setBuildingMap] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadDocuments = async () => {
    const res = await api.get("/documents");
    setDocuments(res.data);
  };

  const loadTopics = async () => {
    const res = await api.get("/topics");
    setTopics(res.data);
  };

  const loadRetrievalSettings = async () => {
    try {
      const res = await api.get("/settings/retrieval");
      setEmbeddingProvider(res.data.embedding_provider || "local");
    } catch {
      // default to local
    }
  };

  useEffect(() => {
    loadDocuments();
    loadTopics();
    loadRetrievalSettings();
  }, []);

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    setError("");
    setMessage("");
    try {
      const formData = new FormData();
      formData.append("doc_type", docType);
      formData.append("file", file);
      const res = await api.post("/documents/upload", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setMessage(
        `Indexed "${res.data.filename}" — ${res.data.pages} page(s), ${res.data.chunks_indexed} chunk(s).`
      );
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      await loadDocuments();
    } catch (err) {
      setError(err.response?.data?.detail || "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDocument = async (doc) => {
    setError("");
    setMessage("");
    try {
      const res = await api.delete(`/documents/${doc.id}`);
      await loadDocuments();
      setMessage(
        `Removed "${doc.filename}"` +
          (res.data.chunks_deleted ? ` (${res.data.chunks_deleted} chunks deleted).` : ".")
      );
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't delete document.");
    }
  };

  const handleEmbeddingChange = async (nextProvider) => {
    setSavingEmbedding(true);
    setError("");
    setMessage("");
    try {
      const res = await api.post("/settings/retrieval", { embedding_provider: nextProvider });
      setEmbeddingProvider(res.data.embedding_provider);
      setMessage(
        `Retrieval switched to ${res.data.embedding_provider}` +
          (res.data.chunks_reindexed ? ` (${res.data.chunks_reindexed} chunks re-indexed).` : ".")
      );
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't switch embedding provider.");
    } finally {
      setSavingEmbedding(false);
    }
  };

  const handleBuildMap = async () => {
    setBuildingMap(true);
    setError("");
    setMessage("");
    try {
      const res = await api.post("/topics/build-map");
      await loadTopics();
      setMessage(`Topic map rebuilt with ${res.data.length} topic(s).`);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't build the topic map.");
    } finally {
      setBuildingMap(false);
    }
  };

  const handleAddTopic = async (e) => {
    e.preventDefault();
    if (!newTopicName.trim()) return;
    setError("");
    try {
      await api.post("/topics", { name: newTopicName.trim(), parent_id: null });
      setNewTopicName("");
      await loadTopics();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't add topic.");
    }
  };

  const handleAddSubtopic = async (parentId) => {
    if (!subtopicName.trim()) return;
    setError("");
    try {
      await api.post("/topics", { name: subtopicName.trim(), parent_id: parentId });
      setSubtopicName("");
      setAddingSubTo(null);
      await loadTopics();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't add subtopic.");
    }
  };

  const handleSaveRename = async (topicId) => {
    if (!editingName.trim()) return;
    setError("");
    try {
      await api.patch(`/topics/${topicId}`, { name: editingName.trim() });
      setEditingId(null);
      setEditingName("");
      await loadTopics();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't rename topic.");
    }
  };

  const handleDeleteTopic = async (topicId) => {
    setError("");
    try {
      await api.delete(`/topics/${topicId}`);
      await loadTopics();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't delete topic.");
    }
  };

  const handleViewPastQuestions = async (topic) => {
    try {
      const res = await api.get(`/topics/${topic.id}/past-questions`);
      setPastQuestionsModal({ topicName: topic.name, items: res.data });
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't load past-paper questions.");
    }
  };

  const topLevelTopics = topics.filter((t) => !t.parent_id);
  const childrenOf = (id) => topics.filter((t) => t.parent_id === id);

  return (
    <div className="grid md:grid-cols-2 gap-8">
      <section>
        <h2 className="text-xl font-semibold text-slate-900 mb-4">Upload material</h2>
        <form onSubmit={handleUpload} className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Document type</label>
            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              {DOC_TYPES.map((t) => (
                <option key={t.value} value={t.value}>{t.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">File (PDF or .txt)</label>
            <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3 hover:border-indigo-400 transition">
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.txt,.md"
                onChange={(e) => setFile(e.target.files[0] || null)}
                className="w-full text-sm text-slate-600 cursor-pointer file:mr-3 file:rounded-lg file:border file:border-indigo-200 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-indigo-700 hover:file:bg-indigo-100 file:cursor-pointer"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={uploading || !file}
            className="w-full rounded-lg bg-indigo-600 text-white font-medium py-2 hover:bg-indigo-700 transition disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            {uploading ? "Uploading…" : "Upload & index"}
          </button>
        </form>

        <div className="bg-white border border-slate-200 rounded-xl p-4 mt-4">
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <label className="text-xs font-semibold text-slate-700 uppercase tracking-wide">
              Retrieval embeddings
            </label>
            {savingEmbedding && <span className="text-xs text-indigo-600">Re-indexing…</span>}
          </div>
          <select
            value={embeddingProvider}
            disabled={savingEmbedding}
            onChange={(e) => handleEmbeddingChange(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          >
            {EMBEDDING_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
          <p className="text-xs text-slate-400 mt-1.5">
            Hybrid keyword + vector search runs automatically on your notes.
          </p>
        </div>

        {message && <p className="text-sm text-green-700 mt-3">{message}</p>}
        {error && <p className="text-sm text-red-600 mt-3">{error}</p>}

        <h3 className="text-sm font-semibold text-slate-700 mt-6 mb-2">Uploaded documents</h3>
        <ul className="space-y-1.5">
          {documents.length === 0 && <li className="text-sm text-slate-400">No documents yet.</li>}
          {documents.map((d) => (
            <li
              key={d.id}
              className="text-sm text-slate-600 flex items-center justify-between gap-3 bg-white border border-slate-200 rounded-lg px-3 py-2"
            >
              <div className="min-w-0">
                <p className="truncate font-medium text-slate-700">{d.filename}</p>
                <p className="text-xs text-slate-400 capitalize">
                  {d.doc_type.replace("_", " ")} • {d.pages} page(s)
                </p>
              </div>
              <button
                type="button"
                onClick={() => handleDeleteDocument(d)}
                className="text-xs text-red-600 hover:bg-red-50 rounded px-2 py-1 border border-red-200 shrink-0 cursor-pointer"
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-xl font-semibold text-slate-900">Topic map</h2>
          <button
            onClick={handleBuildMap}
            disabled={buildingMap}
            className="text-sm rounded-lg bg-slate-900 text-white px-3 py-1.5 hover:bg-slate-700 transition disabled:opacity-50 cursor-pointer"
          >
            {buildingMap ? "Building…" : "Build / rebuild map"}
          </button>
        </div>

        <form onSubmit={handleAddTopic} className="flex gap-2 mb-3">
          <input
            type="text"
            value={newTopicName}
            onChange={(e) => setNewTopicName(e.target.value)}
            placeholder="Add topic manually…"
            className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          />
          <button
            type="submit"
            disabled={!newTopicName.trim()}
            className="text-sm rounded-lg bg-indigo-600 text-white px-3 py-1.5 hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
          >
            + Add topic
          </button>
        </form>

        <div className="bg-white border border-slate-200 rounded-xl p-6">
          {topLevelTopics.length === 0 && (
            <p className="text-sm text-slate-400">
              Upload a syllabus or study notes (plus optional past papers), then build the topic map.
            </p>
          )}
          <ul className="space-y-3">
            {topLevelTopics.map((t) => (
              <li key={t.id} className="border-b border-slate-100 pb-2.5 last:border-0 last:pb-0">
                <div className="flex items-center justify-between gap-2">
                  {editingId === t.id ? (
                    <div className="flex items-center gap-1.5 flex-1">
                      <input
                        type="text"
                        value={editingName}
                        onChange={(e) => setEditingName(e.target.value)}
                        className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => handleSaveRename(t.id)}
                        className="text-xs bg-indigo-600 text-white px-2 py-1 rounded"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="text-xs text-slate-500 px-1.5 py-1"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="font-medium text-slate-800 flex items-center gap-2 flex-wrap">
                      <span>{t.name}</span>
                      {t.past_paper_frequency > 0 && (
                        <button
                          type="button"
                          onClick={() => handleViewPastQuestions(t)}
                          className="text-xs bg-amber-100 hover:bg-amber-200 text-amber-800 rounded-full px-2 py-0.5 cursor-pointer"
                        >
                          {t.past_paper_frequency} past-paper hit{t.past_paper_frequency > 1 ? "s" : ""}
                        </button>
                      )}
                    </div>
                  )}

                  {editingId !== t.id && (
                    <div className="flex items-center gap-1.5 text-xs shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setAddingSubTo(addingSubTo === t.id ? null : t.id);
                          setSubtopicName("");
                        }}
                        className="text-indigo-600 hover:underline cursor-pointer"
                      >
                        +Sub
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(t.id);
                          setEditingName(t.name);
                        }}
                        className="text-slate-500 hover:text-slate-800 cursor-pointer"
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteTopic(t.id)}
                        className="text-red-500 hover:text-red-700 cursor-pointer"
                      >
                        ×
                      </button>
                    </div>
                  )}
                </div>

                {addingSubTo === t.id && (
                  <div className="ml-4 mt-2 flex gap-1.5">
                    <input
                      type="text"
                      value={subtopicName}
                      onChange={(e) => setSubtopicName(e.target.value)}
                      placeholder="New subtopic…"
                      className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleAddSubtopic(t.id)}
                      className="text-xs bg-slate-900 text-white px-2.5 py-1 rounded"
                    >
                      Add
                    </button>
                  </div>
                )}

                <ul className="ml-4 mt-1.5 space-y-1">
                  {childrenOf(t.id).map((c) => (
                    <li key={c.id} className="text-sm text-slate-500 flex items-center justify-between gap-2">
                      {editingId === c.id ? (
                        <div className="flex items-center gap-1.5 flex-1">
                          <input
                            type="text"
                            value={editingName}
                            onChange={(e) => setEditingName(e.target.value)}
                            className="flex-1 rounded border border-slate-300 px-2 py-0.5 text-xs"
                          />
                          <button
                            type="button"
                            onClick={() => handleSaveRename(c.id)}
                            className="text-xs bg-indigo-600 text-white px-2 py-0.5 rounded"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="text-xs text-slate-500 px-1"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span>• {c.name}</span>
                            {c.past_paper_frequency > 0 && (
                              <button
                                type="button"
                                onClick={() => handleViewPastQuestions(c)}
                                className="text-xs bg-amber-100 hover:bg-amber-200 text-amber-800 rounded-full px-2 py-0.5 cursor-pointer"
                              >
                                {c.past_paper_frequency}
                              </button>
                            )}
                          </div>
                          <div className="flex items-center gap-1.5 text-xs shrink-0">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(c.id);
                                setEditingName(c.name);
                              }}
                              className="text-slate-400 hover:text-slate-700 cursor-pointer"
                            >
                              Rename
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteTopic(c.id)}
                              className="text-red-400 hover:text-red-600 cursor-pointer"
                            >
                              ×
                            </button>
                          </div>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {pastQuestionsModal && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4"
          onClick={() => setPastQuestionsModal(null)}
        >
          <div
            className="bg-white rounded-xl border border-slate-200 max-w-lg w-full p-5 shadow-lg space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-slate-900">
                Past-Paper Questions — {pastQuestionsModal.topicName}
              </h3>
              <button
                type="button"
                onClick={() => setPastQuestionsModal(null)}
                className="text-xs text-slate-500 border border-slate-200 rounded px-2 py-1"
              >
                Close
              </button>
            </div>
            {pastQuestionsModal.items.length === 0 ? (
              <p className="text-sm text-slate-500">No past-paper questions matched yet.</p>
            ) : (
              <ul className="space-y-2 max-h-80 overflow-y-auto">
                {pastQuestionsModal.items.map((pq) => (
                  <li key={pq.id} className="text-sm bg-amber-50/60 border border-amber-200 rounded-lg p-3">
                    <p className="text-slate-800">{pq.question_text}</p>
                    <p className="text-xs text-slate-500 mt-1">
                      {pq.filename}, Page {pq.page}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
