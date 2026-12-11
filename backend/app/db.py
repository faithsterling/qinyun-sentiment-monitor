"""数据库连接、轻量兼容迁移及历史数据回填。

数据库地址由 DATABASE_URL 环境变量提供。新增字段采用可重复执行的
兼容迁移，新增处置历史只按可确认信息回填，不推测更早操作。
"""

import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./sentiment.db")
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def ensure_schema():
    """轻量兼容迁移；新表由 create_all 创建，既有库仅补充明确的新列。"""
    inspector = inspect(engine)
    additions = []
    definitions = {
        "users": {
            "password_hash": "VARCHAR(255) NOT NULL DEFAULT ''",
            "must_change_password": "BOOLEAN NOT NULL DEFAULT 0",
            "department": "VARCHAR(80) NOT NULL DEFAULT ''",
            "created_at": "DATETIME",
        },
        "schemes": {
            "created_by": "VARCHAR(80) NOT NULL DEFAULT '系统初始化'",
            "updated_by": "VARCHAR(80) NOT NULL DEFAULT '系统初始化'",
        },
        "risk_levels": {
            "color_value": "VARCHAR(7)",
        },
        "business_tags": {
            "remark": "VARCHAR(500) NOT NULL DEFAULT ''",
        },
        "sentiments": {
            "sentiment_polarity": "VARCHAR(20) NOT NULL DEFAULT '敏感'",
            "focus_state": "VARCHAR(20) NOT NULL DEFAULT 'inherit'",
            "ai_risk_level": "VARCHAR(30) NOT NULL DEFAULT ''",
            "risk_reviewed": "BOOLEAN NOT NULL DEFAULT 0",
            "reviewed_by": "VARCHAR(80)",
            "reviewed_at": "DATETIME",
            "disposition_by": "VARCHAR(80)",
            "disposition_at": "DATETIME",
        },
        "reports": {
            "content_json": "TEXT NOT NULL DEFAULT '{}'",
        },
    }
    existing_tables = set(inspector.get_table_names())
    for table, columns in definitions.items():
        if table not in existing_tables:
            continue
        existing_columns = {column["name"] for column in inspector.get_columns(table)}
        for column, definition in columns.items():
            if column not in existing_columns:
                additions.append(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    with engine.begin() as connection:
        for statement in additions:
            connection.execute(text(statement))
        if "sentiments" in existing_tables:
            connection.execute(text("UPDATE sentiments SET status = '后续跟进' WHERE status = '处理中'"))
    from .models import DispositionRecord, OperationLog, Sentiment, User
    db = SessionLocal()
    try:
        for sentiment in db.query(Sentiment).filter(Sentiment.disposition_at == None).all():
            latest = db.query(OperationLog).filter(OperationLog.target == f"舆情#{sentiment.id}").order_by(OperationLog.id.desc()).first()
            operator = db.get(User, latest.user_id) if latest and latest.user_id else None
            sentiment.disposition_at = latest.created_at if latest else sentiment.updated_at
            sentiment.disposition_by = operator.username if operator else sentiment.reviewed_by
        db.commit()
        for sentiment in db.query(Sentiment).all():
            if db.query(DispositionRecord).filter(DispositionRecord.sentiment_id == sentiment.id).first():
                continue
            if not (sentiment.disposition_at or sentiment.reviewed_at or sentiment.risk_reviewed):
                continue
            username = sentiment.disposition_by or sentiment.reviewed_by or "system"
            operator = db.query(User).filter(User.username == username).first()
            db.add(DispositionRecord(
                sentiment_id=sentiment.id,
                ai_risk_level=sentiment.ai_risk_level or sentiment.risk_level,
                new_risk_level=sentiment.risk_level,
                status=sentiment.status,
                operator_username=username,
                operator_name=operator.name if operator else username,
                created_at=sentiment.disposition_at or sentiment.reviewed_at or sentiment.updated_at,
            ))
        db.commit()
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
