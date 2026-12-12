"""Retrieval over the controlled knowledge base.

Only ``approved`` knowledge documents are indexed for retrieval. Ranking uses Okapi
BM25 computed in-process over the tenant's chunks plus platform-wide references
(adequate for the MVP corpus size). The ``embedding`` column is reserved for a
vector index (e.g. pgvector) — see docs/architecture.md, "Outstanding work".
"""
from __future__ import annotations

import math
import re
import uuid
from collections import Counter

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import canonical_hash
from app.models import Document, DocumentVersion, KnowledgeChunk, KnowledgeDocument

_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")
_STOP = set("the a an and or of to in for on by with is are be as at that this it from which shall should must may can not".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


def chunk_text(text: str, max_words: int = 180) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], []
    for p in paras:
        words = p.split()
        if cur and len(cur) + len(words) > max_words:
            chunks.append(" ".join(cur))
            cur = []
        cur.extend(words)
        while len(cur) > max_words:
            chunks.append(" ".join(cur[:max_words]))
            cur = cur[max_words:]
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def index_document(db: Session, kd: KnowledgeDocument) -> int:
    for c in db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == kd.id)):
        db.delete(c)
    db.flush()
    n = 0
    for i, ch in enumerate(chunk_text(kd.content)):
        db.add(KnowledgeChunk(tenant_id=kd.tenant_id, document_id=kd.id, ordinal=i, text=ch))
        n += 1
    return n


def add_knowledge(db: Session, *, tenant_id, source_type, reference, title, source_version, content, authority=None, status="approved", url=None, content_note=None, effective_date=None, linked_entity_type=None, linked_entity_id=None) -> KnowledgeDocument:
    kd = KnowledgeDocument(id=uuid.uuid4(), tenant_id=tenant_id, source_type=source_type, reference=reference, title=title, source_version=source_version, content=content, content_hash=canonical_hash(content), authority=authority, status=status, url=url, content_note=content_note, effective_date=effective_date, linked_entity_type=linked_entity_type, linked_entity_id=linked_entity_id)
    db.add(kd)
    db.flush()
    index_document(db, kd)
    return kd


def index_approved_document(db: Session, doc: Document, v: DocumentVersion) -> None:
    """Approved validation documents become retrievable knowledge (previous revision retired)."""
    for old in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == doc.tenant_id, KnowledgeDocument.linked_entity_type == "document", KnowledgeDocument.linked_entity_id == doc.id, KnowledgeDocument.status == "approved")):
        old.status = "retired"
    add_knowledge(db, tenant_id=doc.tenant_id, source_type="validation_document", reference=doc.doc_number, title=doc.title, source_version=v.label, content=v.content, authority="internal", linked_entity_type="document", linked_entity_id=doc.id)


def retrieve(db: Session, tenant_id, query: str, k: int = 6, source_types: list[str] | None = None) -> list[dict]:
    q = (
        select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(KnowledgeDocument.status == "approved", or_(KnowledgeDocument.tenant_id == tenant_id, KnowledgeDocument.tenant_id.is_(None)))
    )
    if source_types:
        q = q.where(KnowledgeDocument.source_type.in_(source_types))
    rows = db.execute(q).all()
    if not rows:
        return []
    q_terms = tokenize(query)
    if not q_terms:
        return []
    docs_tokens = [tokenize(f"{kd.reference} {kd.title} {ch.text}") for ch, kd in rows]
    N = len(rows)
    avgdl = sum(len(t) for t in docs_tokens) / N or 1
    df = Counter()
    for toks in docs_tokens:
        df.update(set(toks))
    k1, b = 1.5, 0.75
    scored = []
    for (ch, kd), toks in zip(rows, docs_tokens):
        tf = Counter(toks)
        s = 0.0
        for t in set(q_terms):
            if t not in tf:
                continue
            idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(toks) / avgdl))
        if s > 0:
            coverage = len(set(q_terms) & set(tf)) / len(set(q_terms))
            scored.append((s, coverage, ch, kd))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for i, (s, cov, ch, kd) in enumerate(scored[:k], start=1):
        out.append({
            "source_id": f"S{i}", "knowledge_document_id": str(kd.id), "chunk_id": str(ch.id), "reference": kd.reference,
            "title": kd.title, "source_type": kd.source_type, "authority": kd.authority, "source_version": kd.source_version,
            "content_note": kd.content_note, "url": kd.url, "text": ch.text, "score": round(s, 3), "term_coverage": round(cov, 2),
        })
    return out
