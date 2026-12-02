"""Municipal knowledge base: extraction, chunking, permission-aware BM25 retrieval with source references."""
import io
import math
import re
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument, User

STOP = set("""a an the and or of to in on for is are be by with at as it this that from was were will can may
should must not no your you we our their they i me my what when where how which who do does any all
has have had if then than so such there into about per""".split())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[\wऀ-෿]+", text.lower())
    out = []
    for w in words:
        if w in STOP or len(w) < 2:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def extract_text(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith(".pdf") or data.startswith(b"%PDF-"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join((p.extract_text() or "") for p in reader.pages)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"Could not read the PDF: {e.__class__.__name__}")
    if name.endswith((".txt", ".md", ".markdown")):
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1")
    raise HTTPException(415, "Upload a .txt, .md or .pdf document.")


def chunk_document(text: str, max_chars: int = 900) -> list[tuple[str, str]]:
    """Split on headings/paragraphs into ~max_chars chunks, keeping the nearest heading for citations."""
    chunks: list[tuple[str, str]] = []
    heading, buf = "", ""
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        m = re.match(r"^#{1,6}\s+(.*)", block)
        if m and "\n" not in block:
            if buf:
                chunks.append((heading, buf.strip()))
                buf = ""
            heading = m.group(1).strip()
            continue
        if len(buf) + len(block) > max_chars and buf:
            chunks.append((heading, buf.strip()))
            buf = ""
        buf += block + "\n\n"
    if buf.strip():
        chunks.append((heading, buf.strip()))
    return chunks


def index_document(db: Session, doc: KnowledgeDocument) -> None:
    doc.chunks.clear()
    for i, (heading, text) in enumerate(chunk_document(doc.content)):
        doc.chunks.append(KnowledgeChunk(position=i, heading=heading[:200], text=text))


def visible_documents_filter(user: User | None):
    conds = [KnowledgeDocument.visibility == "public"]
    if user and user.can("knowledge.read.staff"):
        conds.append(KnowledgeDocument.visibility == "staff")
        if user.department_id:
            conds.append((KnowledgeDocument.visibility == "department") & (KnowledgeDocument.department_id == user.department_id))
        if user.can("incident.read.all"):
            conds.append(KnowledgeDocument.visibility == "department")
    return or_(*conds)


def search(db: Session, user: User | None, query: str, limit: int = 4, category: str | None = None) -> list[dict]:
    stmt = select(KnowledgeChunk).join(KnowledgeDocument).where(visible_documents_filter(user))
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)
    chunks = list(db.scalars(stmt))
    if not chunks:
        return []
    q = tokenize(query)
    if not q:
        return []
    docs_tokens = [tokenize(c.heading + " " + c.document.title + " " + c.text) for c in chunks]
    n = len(chunks)
    avgdl = sum(len(t) for t in docs_tokens) / n
    df = Counter()
    for toks in docs_tokens:
        df.update(set(toks))
    k1, b = 1.4, 0.75
    scored = []
    for c, toks in zip(chunks, docs_tokens):
        tf = Counter(toks)
        score = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(toks) / avgdl))
        if score > 0:
            scored.append((score, c))
    scored.sort(key=lambda s: -s[0])
    out = []
    for score, c in scored[:limit]:
        d = c.document
        out.append({
            "document_id": d.id, "chunk_id": c.id, "title": d.title, "heading": c.heading, "text": c.text,
            "source": d.source, "category": d.category, "is_official": d.is_official, "is_demo_data": d.is_demo_data,
            "visibility": d.visibility, "score": round(score, 3),
        })
    return out
