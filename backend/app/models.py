"""核心业务数据模型。

方案、原始信息、舆情、用户、风险等级、业务标签、处置历史、报告及
操作日志均通过 SQLAlchemy 映射，支撑 SQLite 验收与 PostgreSQL 部署。
"""

from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


class Scheme(Base):
    __tablename__ = "schemes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    platforms_json: Mapped[str] = mapped_column(Text, default='["shark"]')
    region: Mapped[str] = mapped_column(String(100), default="全国")
    dimensions_json: Mapped[str] = mapped_column(Text, default='["post","comment"]')
    risk_config_version: Mapped[int] = mapped_column(Integer, default=1)
    report_frequency: Mapped[str] = mapped_column(String(20), default="每周")
    report_window_start: Mapped[str | None] = mapped_column(String(30), nullable=True)
    report_window_end: Mapped[str | None] = mapped_column(String(30), nullable=True)
    station_alert: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(80), default="系统初始化")
    updated_by: Mapped[str] = mapped_column(String(80), default="系统初始化")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Platform(Base):
    __tablename__ = "platforms"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_reserved: Mapped[bool] = mapped_column(Boolean, default=True)
    connection_status: Mapped[str] = mapped_column(String(30), default="预留")
    config_json: Mapped[str] = mapped_column(Text, default="{}")


class Author(Base):
    __tablename__ = "authors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[str] = mapped_column(String(100), unique=True)
    nickname: Mapped[str | None] = mapped_column(String(200), nullable=True)
    level: Mapped[str | None] = mapped_column(String(80), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_focus: Mapped[bool] = mapped_column(Boolean, default=False)
    extra_json: Mapped[str] = mapped_column(Text, default="{}")


class SourceItem(Base):
    __tablename__ = "source_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_channel: Mapped[str] = mapped_column(String(30))
    source_platform: Mapped[str] = mapped_column(String(50))
    source_unique_id: Mapped[str] = mapped_column(String(150))
    source_post_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    content_type: Mapped[str] = mapped_column(String(30), default="post")
    media_type: Mapped[str] = mapped_column(String(30), default="text")
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("authors.id"), nullable=True)
    publish_time: Mapped[str | None] = mapped_column(String(40), nullable=True)
    received_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    parent_source_unique_id: Mapped[str | None] = mapped_column(String(150), nullable=True)
    relation_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    raw_payload: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[str] = mapped_column(String(20), default="1.0")
    author = relationship("Author")
    sentiment = relationship("Sentiment", back_populates="source_item", uselist=False)
    __table_args__ = (UniqueConstraint("source_channel", "source_platform", "source_unique_id", name="uq_source_identity"),)


class Sentiment(Base):
    __tablename__ = "sentiments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_item_id: Mapped[int] = mapped_column(ForeignKey("source_items.id"), unique=True)
    scheme_id: Mapped[int | None] = mapped_column(ForeignKey("schemes.id"), nullable=True)
    is_sentiment: Mapped[bool] = mapped_column(Boolean, default=True)
    sentiment_polarity: Mapped[str] = mapped_column(String(20), default="敏感")
    risk_level: Mapped[str] = mapped_column(String(30), default="一般吐槽")
    ai_risk_level: Mapped[str] = mapped_column(String(30), default="")
    risk_reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    disposition_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    disposition_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    risk_reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="待处理")
    focus_state: Mapped[str] = mapped_column(String(20), default="inherit")
    model_version: Mapped[str] = mapped_column(String(40), default="doubao-v1")
    risk_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    source_item = relationship("SourceItem", back_populates="sentiment")
    scheme = relationship("Scheme")
    advices = relationship("Advice", back_populates="sentiment", cascade="all, delete-orphan")
    tags = relationship("SentimentTag", back_populates="sentiment", cascade="all, delete-orphan")


class DispositionRecord(Base):
    __tablename__ = "disposition_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sentiment_id: Mapped[int] = mapped_column(ForeignKey("sentiments.id"), index=True)
    ai_risk_level: Mapped[str] = mapped_column(String(30))
    new_risk_level: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30))
    operator_username: Mapped[str] = mapped_column(String(80))
    operator_name: Mapped[str] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Advice(Base):
    __tablename__ = "advices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sentiment_id: Mapped[int] = mapped_column(ForeignKey("sentiments.id"))
    content: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    sentiment = relationship("Sentiment", back_populates="advices")


class SentimentTag(Base):
    __tablename__ = "sentiment_tags"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sentiment_id: Mapped[int] = mapped_column(ForeignKey("sentiments.id"))
    tag_id: Mapped[int] = mapped_column(ForeignKey("business_tags.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    tag = relationship("BusinessTag")
    sentiment = relationship("Sentiment", back_populates="tags")


class RiskLevel(Base):
    __tablename__ = "risk_levels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(30))
    color: Mapped[str] = mapped_column(String(20))
    color_value: Mapped[str | None] = mapped_column(String(7), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    builtin: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    effective_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BusinessTag(Base):
    __tablename__ = "business_tags"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    remark: Mapped[str] = mapped_column(String(500), default="")
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    report_type: Mapped[str] = mapped_column(String(30))
    scheme_id: Mapped[int | None] = mapped_column(ForeignKey("schemes.id"), nullable=True)
    scheme = relationship("Scheme")
    window_start: Mapped[str] = mapped_column(String(30))
    window_end: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default="已生成")
    content_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    permissions_json: Mapped[str] = mapped_column(Text, default="[]")
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    department: Mapped[str] = mapped_column(String(80), default="")
    role: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sentiment_id: Mapped[int] = mapped_column(ForeignKey("sentiments.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    sentiment = relationship("Sentiment")


class IngestEvent(Base):
    __tablename__ = "ingest_events"
    event_id: Mapped[str] = mapped_column(String(180), primary_key=True)
    channel: Mapped[str] = mapped_column(String(30))
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SyncRun(Base):
    __tablename__ = "sync_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(30), default="shark")
    status: Mapped[str] = mapped_column(String(30))
    received_count: Mapped[int] = mapped_column(Integer, default=0)
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class OperationLog(Base):
    __tablename__ = "operation_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(200), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ModelCall(Base):
    __tablename__ = "model_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sentiment_id: Mapped[int | None] = mapped_column(ForeignKey("sentiments.id"), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
