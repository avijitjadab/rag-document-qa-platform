# RAG Document Q&A Platform

Upload PDFs or text files and ask questions in plain English. The app retrieves the most relevant passages with a vector search and asks Gemini to answer **only from those passages**, citing each source (file name and page).

**Stack:** React (Vite) · FastAPI · ChromaDB · Gemini API · JWT authentication · SQLite

## How it works
1. **Ingest:** extract text per page (pypdf), split into 800-character chunks with 150-character overlap.
2. **Index:** embed chunks and store them in ChromaDB with `user_id`, `doc_id`, file name and page metadata.
3. **Retrieve:** the question is embedded and the top 5 most similar chunks are fetched, filtered to the signed-in user (and optionally selected documents).
4. **Generate:** Gemini answers using only those chunks and cites them as [1], [2]. The UI lists each source.

## Run locally
Requirements: Python 3.10+, Node 18+, a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # then add your GEMINI_API_KEY and a random JWT_SECRET
uvicorn app.main:app --reload --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173
```
The first upload downloads a small embedding model (about 80 MB), so it can take a minute.

## API
| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Returns a JWT |
| GET | `/documents` | List your documents |
| POST | `/documents` | Upload PDF/TXT/MD (max 15 MB) |
| DELETE | `/documents/{id}` | Remove a document and its vectors |
| POST | `/chat` | `{question, document_ids?}` returns `{answer, sources}` |

Interactive docs: http://localhost:8000/docs

## Limitations
- Scanned (image-only) PDFs are rejected because OCR is not included.
- Each question is answered independently; chat history is not sent to the model.
