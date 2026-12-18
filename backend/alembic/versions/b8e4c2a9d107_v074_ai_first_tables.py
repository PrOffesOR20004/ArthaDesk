"""v074_ai_first_tables — Additive, reversible tables for ArthaDesk v0.7.4 AI-First Assistant.

Revision ID: b8e4c2a9d107
Revises: ffc49c1f5b8e
Create Date: 2026-12-19 01:02:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "b8e4c2a9d107"
down_revision: Union[str, None] = "ffc49c1f5b8e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("current_route", sa.String(length=128), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ai_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=48), nullable=True),
        sa.Column("model", sa.String(length=96), nullable=True),
        sa.Column("intent", sa.String(length=48), nullable=True),
        sa.Column("tool_calls_json", sa.JSON(), nullable=False),
        sa.Column("citations_json", sa.JSON(), nullable=False),
        sa.Column("ui_actions_json", sa.JSON(), nullable=False),
        sa.Column("pending_confirmation_json", sa.JSON(), nullable=True),
        sa.Column("usage_json", sa.JSON(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["ai_conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_messages_conv_created", "ai_messages", ["conversation_id", "created_at"])

    op.create_table(
        "ai_memory_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=96), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )

    op.create_table(
        "ai_provider_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("preferred_provider", sa.String(length=32), nullable=False),
        sa.Column("preferred_model", sa.String(length=96), nullable=True),
        sa.Column("fallback_provider", sa.String(length=32), nullable=False),
        sa.Column("fallback_model", sa.String(length=96), nullable=True),
        sa.Column("anthropic_base_url", sa.String(length=255), nullable=False),
        sa.Column("anthropic_api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("fcc_base_url", sa.String(length=255), nullable=True),
        sa.Column("fcc_api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("fcc_model", sa.String(length=96), nullable=True),
        sa.Column("ollama_base_url", sa.String(length=255), nullable=False),
        sa.Column("ollama_model", sa.String(length=96), nullable=False),
        sa.Column("web_search_enabled", sa.Boolean(), nullable=False),
        sa.Column("voice_enabled", sa.Boolean(), nullable=False),
        sa.Column("voice_auto_speak", sa.Boolean(), nullable=False),
        sa.Column("memory_enabled", sa.Boolean(), nullable=False),
        sa.Column("response_style", sa.String(length=32), nullable=False),
        sa.Column("preferred_language", sa.String(length=32), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("daily_token_budget", sa.Integer(), nullable=False),
        sa.Column("tokens_used_today", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "ai_tool_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("action_class", sa.String(length=8), nullable=False),
        sa.Column("arguments_redacted", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_tool_audit_created", "ai_tool_audit_logs", ["created_at"])

    op.create_table(
        "proactive_insights",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_key", sa.String(length=128), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("opportunity_status", sa.String(length=48), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("symbol", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("deterministic_summary", sa.Text(), nullable=False),
        sa.Column("ai_explanation", sa.Text(), nullable=True),
        sa.Column("ai_provider_used", sa.String(length=64), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("route_href", sa.String(length=128), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("acknowledged", sa.Boolean(), nullable=False),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_proactive_insights_created", "proactive_insights", ["created_at"])
    op.create_index("ix_proactive_insights_event_key", "proactive_insights", ["event_key"])
    op.create_index("ix_proactive_insights_symbol", "proactive_insights", ["symbol"])

    op.create_table(
        "web_push_subscriptions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth_key", sa.Text(), nullable=False),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("endpoint"),
    )


def downgrade() -> None:
    op.drop_table("web_push_subscriptions")
    op.drop_index("ix_proactive_insights_symbol", table_name="proactive_insights")
    op.drop_index("ix_proactive_insights_event_key", table_name="proactive_insights")
    op.drop_index("ix_proactive_insights_created", table_name="proactive_insights")
    op.drop_table("proactive_insights")
    op.drop_index("ix_ai_tool_audit_created", table_name="ai_tool_audit_logs")
    op.drop_table("ai_tool_audit_logs")
    op.drop_table("ai_provider_configs")
    op.drop_table("ai_memory_items")
    op.drop_index("ix_ai_messages_conv_created", table_name="ai_messages")
    op.drop_table("ai_messages")
    op.drop_table("ai_conversations")
