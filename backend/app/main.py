import os

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import rag
from .auth import create_token, current_user_id, hash_password, verify_password
from .config import (ALLOWED_EXTENSIONS, CORS_ORIGINS, GEMINI_API_KEY,
                     MAX_UPLOAD_BYTES)
from .db import get_conn, init_db

app = FastAPI(title="RAG Document Q&A Platform")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=72)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[int] | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------- auth ----------
@app.post("/auth/register")
def register(body: Credentials):
    email = body.email.lower()
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise HTTPException(409, "An account with this email already exists")
        cur = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (?, ?)",
            (email, hash_password(body.password)),
        )
        user_id = cur.lastrowid
    return {"access_token": create_token(user_id)}


@app.post("/auth/login")
def login(body: Credentials):
    with get_conn() as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (body.email.lower(),)
        ).fetchone()
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Incorrect email or password")
    return {"access_token": create_token(user["id"])}


# ---------- documents ----------
@app.get("/documents")
def list_documents(user_id: int = Depends(current_user_id)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, filename, chunk_count, created_at FROM documents "
            "WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/documents", status_code=201)
def upload_document(file: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    filename = os.path.basename(file.filename or "")
    if os.path.splitext(filename)[1].lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Upload a PDF, TXT or MD file")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 15 MB")
    try:
        chunks = rag.build_chunks(rag.extract_pages(filename, data))
    except Exception:
        raise HTTPException(422, "This file could not be read. It may be corrupted or password-protected")
    if not chunks:
        raise HTTPException(422, "No text found. Scanned PDFs need OCR before they can be searched")

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO documents (user_id, filename, chunk_count) VALUES (?, ?, ?)",
            (user_id, filename, len(chunks)),
        )
        doc_id = cur.lastrowid
    rag.add_chunks(user_id, doc_id, filename, chunks)
    return {"id": doc_id, "filename": filename, "chunk_count": len(chunks)}


@app.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, user_id: int = Depends(current_user_id)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM documents WHERE id = ? AND user_id = ?", (doc_id, user_id)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    rag.delete_document(user_id, doc_id)


# ---------- chat ----------
@app.post("/chat")
def chat(body: ChatRequest, user_id: int = Depends(current_user_id)):
    if not GEMINI_API_KEY:
        raise HTTPException(503, "The server has no GEMINI_API_KEY configured")

    doc_ids = body.document_ids or None
    if doc_ids:
        marks = ",".join("?" * len(doc_ids))
        with get_conn() as conn:
            owned = conn.execute(
                f"SELECT COUNT(*) FROM documents WHERE user_id = ? AND id IN ({marks})",
                (user_id, *doc_ids),
            ).fetchone()[0]
        if owned != len(set(doc_ids)):
            raise HTTPException(404, "One of the selected documents was not found")

    hits = rag.retrieve(user_id, body.question, doc_ids)
    if not hits:
        return {"answer": "There is nothing to search yet. Upload a document first.", "sources": []}
    try:
        answer = rag.generate_answer(body.question, hits)
    except Exception:
        raise HTTPException(502, "The language model request failed. Check your API key and try again")

    sources = [
        {"index": i + 1, "filename": h["filename"], "page": h["page"], "snippet": h["text"][:240]}
        for i, h in enumerate(hits)
    ]
    return {"answer": answer, "sources": sources}
