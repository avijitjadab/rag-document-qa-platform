"""Retrieval-Augmented Generation pipeline: parse -> chunk -> embed -> retrieve -> answer."""
import io
import os

import chromadb
from google import genai
from pypdf import PdfReader

from .config import (CHUNK_OVERLAP, CHUNK_SIZE, DATA_DIR, GEMINI_API_KEY,
                     GEMINI_MODEL, TOP_K)

# Chroma embeds text with its built-in MiniLM model, so no embedding API key is needed.
_chroma = chromadb.PersistentClient(path=os.path.join(DATA_DIR, "chroma"))
_collection = _chroma.get_or_create_collection("documents", metadata={"hnsw:space": "cosine"})

_llm = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


def extract_pages(filename: str, data: bytes) -> list[tuple[int, str]]:
    """Return [(page_number, text)] for a PDF, or one entry for plain text files."""
    if filename.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
    return [(1, data.decode("utf-8", errors="ignore"))]


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            space = text.rfind(" ", start + size // 2, end)  # avoid cutting words in half
            if space != -1:
                end = space
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def build_chunks(pages: list[tuple[int, str]]) -> list[dict]:
    chunks = []
    for page_number, text in pages:
        for piece in chunk_text(text):
            chunks.append({"text": piece, "page": page_number})
    return chunks


def add_chunks(user_id: int, doc_id: int, filename: str, chunks: list[dict]) -> int:
    if not chunks:
        return 0
    _collection.add(
        ids=[f"{doc_id}-{i}" for i in range(len(chunks))],
        documents=[c["text"] for c in chunks],
        metadatas=[
            {"user_id": user_id, "doc_id": doc_id, "filename": filename, "page": c["page"]}
            for c in chunks
        ],
    )
    return len(chunks)


def delete_document(user_id: int, doc_id: int) -> None:
    _collection.delete(where={"$and": [{"user_id": user_id}, {"doc_id": doc_id}]})


def retrieve(user_id: int, question: str, doc_ids: list[int] | None = None) -> list[dict]:
    where = {"user_id": user_id}
    if doc_ids:
        where = {"$and": [{"user_id": user_id}, {"doc_id": {"$in": doc_ids}}]}
    result = _collection.query(query_texts=[question], n_results=TOP_K, where=where)
    hits = []
    for text, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        hits.append({"text": text, "filename": meta["filename"], "page": meta["page"], "distance": dist})
    return hits


def generate_answer(question: str, hits: list[dict]) -> str:
    if _llm is None:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    context = "\n\n".join(
        f"[{i + 1}] (source: {h['filename']}, page {h['page']})\n{h['text']}" for i, h in enumerate(hits)
    )
    prompt = (
        "You answer questions using ONLY the numbered context passages below.\n"
        "- Cite the passages you used inline, like [1] or [2][3].\n"
        "- If the context does not contain the answer, say you could not find it in the documents.\n"
        "- Be concise and do not invent facts.\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )
    response = _llm.models.generate_content(model=GEMINI_MODEL, contents=prompt)
    return (response.text or "").strip()
