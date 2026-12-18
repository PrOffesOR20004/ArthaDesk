"""Controlled Conversation & Non-Sensitive Memory Manager (Section 13).

Strictly separates:
1. Conversation history (`ai_conversations` / `ai_messages`)
2. Explicit user-controlled non-sensitive memory (`ai_memory_items`)
Never stores credentials, API keys, passwords, or private authentication secrets.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ai.safety_guard import contains_secret_for_memory, redact_secrets
from app.config import IST
from app.models.tables import AIConversation, AIMemoryItem, AIMessage


def create_conversation(db: Session, *, title: str = "New ArthaDesk AI Session", current_route: str | None = None) -> AIConversation:
    now = datetime.now(timezone.utc)
    conv = AIConversation(title=title[:190], current_route=current_route, created_at=now, updated_at=now)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        db.query(AIConversation)
        .filter(AIConversation.is_archived.is_(False))
        .order_by(AIConversation.updated_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "title": r.title,
            "current_route": r.current_route,
            "created_at_ist": r.created_at.astimezone(IST).isoformat(),
            "updated_at_ist": r.updated_at.astimezone(IST).isoformat(),
        }
        for r in rows
    ]


def get_conversation_messages(db: Session, conversation_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = (
        db.query(AIMessage)
        .filter_by(conversation_id=conversation_id)
        .order_by(AIMessage.created_at.asc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": m.id,
            "conversation_id": m.conversation_id,
            "role": m.role,
            "content": m.content,
            "provider": m.provider,
            "model": m.model,
            "intent": m.intent,
            "tool_calls": m.tool_calls_json or [],
            "citations": m.citations_json or [],
            "ui_actions": m.ui_actions_json or [],
            "pending_confirmation": m.pending_confirmation_json,
            "usage": m.usage_json,
            "latency_ms": m.latency_ms,
            "created_at_ist": m.created_at.astimezone(IST).isoformat(),
        }
        for m in rows
    ]


def append_message(
    db: Session,
    *,
    conversation_id: int,
    role: str,
    content: str,
    provider: str | None = None,
    model: str | None = None,
    intent: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    citations: list[dict[str, Any]] | None = None,
    ui_actions: list[dict[str, Any]] | None = None,
    pending_confirmation: dict[str, Any] | None = None,
    usage: dict[str, Any] | None = None,
    latency_ms: float | None = None,
) -> AIMessage:
    now = datetime.now(timezone.utc)
    msg = AIMessage(
        conversation_id=conversation_id,
        role=role,
        content=redact_secrets(content),
        provider=provider,
        model=model,
        intent=intent,
        tool_calls_json=tool_calls or [],
        citations_json=citations or [],
        ui_actions_json=ui_actions or [],
        pending_confirmation_json=pending_confirmation,
        usage_json=usage,
        latency_ms=latency_ms,
        created_at=now,
    )
    db.add(msg)
    conv = db.query(AIConversation).filter_by(id=conversation_id).first()
    if conv:
        conv.updated_at = now
        if role == "user" and conv.title == "New ArthaDesk AI Session":
            conv.title = redact_secrets(content).strip()[:80] or conv.title
    db.commit()
    db.refresh(msg)
    return msg


def clear_conversation(db: Session, conversation_id: int) -> dict[str, Any]:
    conv = db.query(AIConversation).filter_by(id=conversation_id).first()
    if not conv:
        return {"deleted": False, "conversation_id": conversation_id}
    db.delete(conv)
    db.commit()
    return {"deleted": True, "conversation_id": conversation_id}


def list_memory_items(db: Session, *, enabled_only: bool = False) -> list[dict[str, Any]]:
    q = db.query(AIMemoryItem)
    if enabled_only:
        q = q.filter(AIMemoryItem.enabled.is_(True))
    rows = q.order_by(AIMemoryItem.updated_at.desc()).all()
    return [
        {
            "id": r.id,
            "category": r.category,
            "key": r.key,
            "value": r.value,
            "enabled": r.enabled,
            "updated_at_ist": r.updated_at.astimezone(IST).isoformat(),
        }
        for r in rows
    ]


def save_memory_item(db: Session, *, key: str, value: str, category: str = "preference") -> dict[str, Any]:
    if contains_secret_for_memory(key, value):
        raise ValueError("Refused to store sensitive credential/secret in assistant memory.")
    now = datetime.now(timezone.utc)
    clean_key = key.strip()[:90]
    clean_val = redact_secrets(value.strip())[:1000]
    row = db.query(AIMemoryItem).filter_by(key=clean_key).first()
    if row:
        row.value = clean_val
        row.category = category[:32]
        row.enabled = True
        row.updated_at = now
    else:
        row = AIMemoryItem(key=clean_key, value=clean_val, category=category[:32], enabled=True, created_at=now, updated_at=now)
        db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "category": row.category,
        "key": row.key,
        "value": row.value,
        "enabled": row.enabled,
    }


def delete_memory_item(db: Session, item_id: int) -> dict[str, Any]:
    row = db.query(AIMemoryItem).filter_by(id=item_id).first()
    if not row:
        return {"deleted": False, "id": item_id}
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": item_id}
