"""
Step 2: Document Ingestion & Chunking Pipeline.

Extracts text page-by-page (PDF via PyMuPDF, or plain .txt), splits it into
overlapping chunks tagged with filename/doc_type/page/section metadata, and
writes the chunks into a per-user ChromaDB collection so later retrieval can
filter strictly by user_id and doc_type.
"""
import os

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from typing import List, Dict, Any

import pymupdf as fitz  # PyMuPDF (new import name; `fitz` alias kept for readability)
import chromadb
from chromadb import EmbeddingFunction
from sklearn.feature_extraction.text import HashingVectorizer

STORAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "storage")
CHROMA_DIR = os.path.join(STORAGE_DIR, "chroma_db")
os.makedirs(CHROMA_DIR, exist_ok=True)


class LocalHashEmbeddingFunction(EmbeddingFunction):
    """
    A fully local, network-free embedding function for ChromaDB.

    By default ChromaDB downloads a sentence-transformers ONNX model from the
    internet the first time it's used, which won't work in network-restricted
    environments and adds a slow first-run download elsewhere. This uses
    scikit-learn's HashingVectorizer (bag-of-words hashed into a fixed-size
    vector) instead — deterministic, instant, and good enough for keyword-level
    topic/notes retrieval in this app.

    To swap in a real hosted embedding model later (e.g. OpenAI's
    text-embedding-3-small or Gemini's embedding API), replace this class with
    one that calls that API in `__call__` and pass it the same way to
    `get_or_create_collection(embedding_function=...)`.
    """

    def __init__(self, n_features: int = 1024):
        self.n_features = n_features
        self._vectorizer = HashingVectorizer(
            n_features=n_features, alternate_sign=False, norm="l2"
        )

    def __call__(self, input: List[str]) -> List[List[float]]:
        matrix = self._vectorizer.transform(input)
        return matrix.toarray().tolist()

    def embed_query(self, input: List[str]) -> List[List[float]]:
        return self.__call__(input)

    @staticmethod
    def name() -> str:
        return "local-hashing-vectorizer"

    def get_config(self) -> Dict[str, Any]:
        return {"n_features": self.n_features}

    @staticmethod
    def build_from_config(config: Dict[str, Any]) -> "LocalHashEmbeddingFunction":
        return LocalHashEmbeddingFunction(n_features=config.get("n_features", 1024))


class GeminiEmbeddingFunction(EmbeddingFunction):
    """Hosted semantic embeddings via Gemini's embedding API (REST transport)."""

    def __init__(self, model: str = "models/gemini-embedding-001"):
        self.model = model

    def __call__(self, input: List[str]) -> List[List[float]]:
        import google.generativeai as genai

        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set for Gemini embeddings.")
        genai.configure(api_key=api_key, transport="rest")
        vectors: List[List[float]] = []
        # Batch in small chunks to stay within payload limits
        for start in range(0, len(input), 32):
            batch = input[start:start + 32]
            res = genai.embed_content(model=self.model, content=batch)
            emb = res["embedding"]
            if batch and isinstance(emb[0], float):
                vectors.append(emb)
            else:
                vectors.extend(emb)
        return vectors

    def embed_query(self, input: List[str]) -> List[List[float]]:
        return self.__call__(input)

    @staticmethod
    def name() -> str:
        return "gemini-semantic-embedding"

    def get_config(self) -> Dict[str, Any]:
        return {"model": self.model}

    @staticmethod
    def build_from_config(config: Dict[str, Any]) -> "GeminiEmbeddingFunction":
        return GeminiEmbeddingFunction(model=config.get("model", "models/gemini-embedding-001"))


class OpenAIEmbeddingFunction(EmbeddingFunction):
    """Hosted semantic embeddings via OpenAI's embeddings API."""

    def __init__(self, model: str = "text-embedding-3-small"):
        self.model = model

    def __call__(self, input: List[str]) -> List[List[float]]:
        from openai import OpenAI

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set for OpenAI embeddings.")
        client = OpenAI(api_key=api_key)
        vectors: List[List[float]] = []
        for start in range(0, len(input), 64):
            batch = input[start:start + 64]
            resp = client.embeddings.create(model=self.model, input=batch)
            vectors.extend([item.embedding for item in resp.data])
        return vectors

    def embed_query(self, input: List[str]) -> List[List[float]]:
        return self.__call__(input)

    @staticmethod
    def name() -> str:
        return "openai-semantic-embedding"

    def get_config(self) -> Dict[str, Any]:
        return {"model": self.model}

    @staticmethod
    def build_from_config(config: Dict[str, Any]) -> "OpenAIEmbeddingFunction":
        return OpenAIEmbeddingFunction(model=config.get("model", "text-embedding-3-small"))


_embedding_function = LocalHashEmbeddingFunction()
_chroma_client = chromadb.PersistentClient(
    path=CHROMA_DIR,
    settings=chromadb.config.Settings(anonymized_telemetry=False),
)

CHUNK_SIZE = 600
CHUNK_STEP = 500  # 100-char overlap


def get_embedding_provider() -> str:
    provider = os.environ.get("EMBEDDING_PROVIDER", "local").strip().lower()
    return provider if provider in ("local", "gemini", "openai") else "local"


def get_embedding_function(provider: str = None) -> EmbeddingFunction:
    active = (provider or get_embedding_provider()).lower()
    if active == "gemini":
        return GeminiEmbeddingFunction()
    if active == "openai":
        return OpenAIEmbeddingFunction()
    return _embedding_function


def _collection_name(user_id: int, provider: str) -> str:
    # Keep default 'student_{id}_materials' for local so existing indexes remain usable.
    return f"student_{user_id}_materials" if provider == "local" else f"student_{user_id}_materials_{provider}"


def get_user_collection(user_id: int, provider: str = None):
    """One Chroma collection per user (and embedding provider) keeps material isolated."""
    active = (provider or get_embedding_provider()).lower()
    return _chroma_client.get_or_create_collection(
        name=_collection_name(user_id, active),
        embedding_function=get_embedding_function(active),
    )


def delete_document_chunks(user_id: int, filename: str, doc_type: str) -> int:
    """Deletes all chunks matching filename+doc_type across any user collections."""
    deleted = 0
    existing_names = {c.name for c in _chroma_client.list_collections()}
    for provider in ("local", "gemini", "openai"):
        cname = _collection_name(user_id, provider)
        if cname not in existing_names:
            continue
        col = get_user_collection(user_id, provider)
        res = col.get(where={"$and": [{"filename": filename}, {"doc_type": doc_type}]})
        ids = res.get("ids", [])
        if ids:
            col.delete(ids=ids)
            deleted += len(ids)
    return deleted


def extract_pages(file_path: str) -> List[str]:
    """Returns a list of page texts. Supports .pdf (PyMuPDF) and .txt/.md (plain read)."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        doc = fitz.open(file_path)
        pages = []
        for page_num in range(len(doc)):
            text = doc[page_num].get_text("text").strip()
            pages.append(text)
        doc.close()
        return pages
    else:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        # Plain text files have no page concept; treat the whole file as "page 1".
        # If it's long, split on form-feed or double-blank-line as a soft page break.
        if "\f" in content:
            return [p.strip() for p in content.split("\f") if p.strip()]
        return [content.strip()] if content.strip() else []


def chunk_text(text: str) -> List[str]:
    chunks = []
    for i in range(0, len(text), CHUNK_STEP):
        chunk = text[i: i + CHUNK_SIZE].strip()
        if chunk:
            chunks.append(chunk)
        if i + CHUNK_SIZE >= len(text):
            break
    return chunks


def extract_chunks_with_metadata(
    file_path: str, filename: str, doc_type: str
) -> List[Dict[str, Any]]:
    """doc_type is one of 'syllabus', 'notes', 'past_paper'."""
    pages = extract_pages(file_path)
    chunks: List[Dict[str, Any]] = []
    for page_num, text in enumerate(pages):
        if not text:
            continue
        for chunk_text_value in chunk_text(text):
            chunks.append({
                "text": chunk_text_value,
                "metadata": {
                    "filename": filename,
                    "doc_type": doc_type,
                    "page": page_num + 1,
                },
            })
    return chunks


def ingest_document(user_id: int, file_path: str, filename: str, doc_type: str) -> int:
    """
    Extracts, chunks, and stores a document's text in the user's Chroma
    collection. Returns the number of chunks written.
    """
    chunks = extract_chunks_with_metadata(file_path, filename, doc_type)
    if not chunks:
        return 0

    collection = get_user_collection(user_id)
    ids = [f"{doc_type}_{filename}_p{c['metadata']['page']}_{i}" for i, c in enumerate(chunks)]
    documents = [c["text"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]

    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
    return len(chunks)


def page_count(file_path: str) -> int:
    return len(extract_pages(file_path))
