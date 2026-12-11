"""舆情监控和预警系统后端入口。

职责包括账号权限、方案配置、双渠道数据接入、模型调用、舆情处置、
处置历史、报告、看板、导出和操作审计。真实密钥只从服务端环境变量读取。
"""

import csv
import io
import json
import os
import threading
import time

import httpx
from datetime import datetime, timedelta
from pathlib import Path

from docx import Document
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from .auth import (
    SESSION_HOURS, create_session, hash_password, public_user,
    user_from_authorization, validate_new_password, validate_person_text, verify_password,
)
from .db import Base, SessionLocal, engine, ensure_schema, get_db
from .model_service import DoubaoService, ModelServiceError
from .report_service import generate_report as build_analysis_report
from .models import (
    Advice, AuthSession, Author, BusinessTag, DispositionRecord, IngestEvent, ModelCall,
    Notification, OperationLog, Platform, Report, RiskLevel, Role, Scheme,
    Sentiment, SentimentTag, SourceItem, SyncRun, User,
)

Base.metadata.create_all(bind=engine)
ensure_schema()
PRODUCTION = os.getenv("APP_ENV", "development").lower() == "production"
app = FastAPI(
    title="舆情监控和预警系统 API",
    version="1.1.0",
    docs_url=None if PRODUCTION else "/docs",
    redoc_url=None if PRODUCTION else "/redoc",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:7100,http://127.0.0.1:7100,https://yq.qinyunlian.com").split(","),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
model_service = DoubaoService()
PUBLIC_API_PATHS = {
    "/api/health", "/api/auth/login", "/api/ingest/shark", "/api/v1/ingest/shark",
    "/api/ingest/gravity", "/api/v1/ingest/gravity",
}


def J(value, default=None):
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    return json.loads(value)


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def now():
    return datetime.utcnow().isoformat(timespec="seconds")


def parse_time(value, end=False):
    if not value:
        return None
    text = str(value).strip().replace("T", " ").replace("Z", "")
    formats = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"]
    for fmt in formats:
        try:
            parsed = datetime.strptime(text, fmt)
            if end and fmt == "%Y-%m-%d":
                return parsed + timedelta(days=1) - timedelta(microseconds=1)
            if end and fmt == "%Y-%m-%d %H:%M:%S":
                return parsed + timedelta(seconds=1) - timedelta(microseconds=1)
            if end and fmt == "%Y-%m-%d %H:%M":
                return parsed + timedelta(minutes=1) - timedelta(microseconds=1)
            return parsed
        except ValueError:
            continue
    raise HTTPException(400, f"时间格式不正确：{value}")


def log(db, action, target="", detail="", user=None):
    db.add(OperationLog(action=action, target=target, detail=detail, user_id=user.id if user else None))


def initial_password(username):
    env_name = "ADMIN_INITIAL_PASSWORD" if username == "admin" else "OPERATOR_INITIAL_PASSWORD"
    configured = os.getenv(env_name, "")
    if configured:
        return configured
    if PRODUCTION:
        raise RuntimeError(f"生产环境首次启动必须配置 {env_name}")
    return "Admin@12345" if username == "admin" else "Operator@12345"


def seed(db):
    if db.query(Platform).count() == 0:
        db.add_all([
            Platform(code="shark", name="鲨鱼阅读", enabled=True, is_reserved=False, connection_status="已连接"),
            Platform(code="gravity", name="外部平台", enabled=False, is_reserved=True, connection_status="预留"),
            Platform(code="xiaohongshu", name="小红书", enabled=False, is_reserved=True, connection_status="预留"),
            Platform(code="shipin", name="视频号", enabled=False, is_reserved=True, connection_status="预留"),
            Platform(code="douyin", name="抖音", enabled=False, is_reserved=True, connection_status="预留"),
            Platform(code="weibo", name="微博", enabled=False, is_reserved=True, connection_status="预留"),
        ])
    if db.query(RiskLevel).count() == 0:
        db.add_all([
            RiskLevel(code="major", name="重大危机", color="red", description="涉及人身安全、违法违规、群体性投诉、快速扩散或可能造成明显长期品牌损害的事件。"),
            RiskLevel(code="severe", name="严重负面", color="orange", description="明确的产品或服务失误、重复投诉、用户权益问题或有一定传播风险，需要当天跟进。"),
            RiskLevel(code="mild", name="一般吐槽", color="blue", description="个人体验、功能建议、轻度不满，影响范围小且没有明显扩散趋势。"),
        ])
    if db.query(BusinessTag).count() == 0:
        for name in ["产品质量", "服务态度", "物流配送", "功能建议", "积分兑换", "内容质量"]:
            db.add(BusinessTag(name=name, builtin=True))
    if db.query(Role).count() == 0:
        db.add_all([
            Role(code="superadmin", name="系统管理员", description="最高权限，含配置与维护", builtin=True, permissions_json=dumps(["p1", "p2", "p3", "p4", "p5", "p6", "p7"])),
            Role(code="operator", name="运营人员", description="监控与处置，无系统配置权限", permissions_json=dumps(["p1", "p2", "p3", "p5"])),
            Role(code="brand_viewer", name="品牌 / 公关负责人", description="只读查看报告与预警", permissions_json=dumps(["p1", "p5"])),
        ])
    if db.query(User).count() == 0:
        db.add_all([
            User(username="admin", name="系统管理员", role="superadmin"),
            User(username="operator", name="普通管理员", role="operator"),
        ])
        db.flush()
    for user in db.query(User).all():
        if not user.password_hash:
            user.password_hash = hash_password(initial_password(user.username))
            user.must_change_password = PRODUCTION
        if not user.created_at:
            user.created_at = datetime.utcnow()
    if db.query(Scheme).count() == 0:
        db.add(Scheme(name="日常品牌巡检", keywords_json=dumps(["书店", "服务", "退款", "客服"])))
    db.commit()


def validate_production_config():
    if not PRODUCTION:
        return
    if os.getenv("SHARK_ACCESS_TOKEN", "dev-shark-token") == "dev-shark-token":
        raise RuntimeError("生产环境必须配置独立 SHARK_ACCESS_TOKEN")
    if os.getenv("GRAVITY_ACCESS_TOKEN", "dev-gravity-token") == "dev-gravity-token":
        raise RuntimeError("生产环境必须配置独立 GRAVITY_ACCESS_TOKEN")
    if not model_service.live:
        raise RuntimeError("生产环境必须配置 ECHO 舆情研判模型服务，禁止模拟模型结果")


@app.middleware("http")
async def authenticate_api(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path not in PUBLIC_API_PATHS:
        db = SessionLocal()
        try:
            user = user_from_authorization(db, request.headers.get("Authorization", ""))
            if not user:
                return JSONResponse(status_code=401, content={"detail": "登录已失效，请重新登录"})
            role = db.query(Role).filter(Role.code == user.role).first()
            if not role:
                return JSONResponse(status_code=403, content={"detail": "账号未分配有效角色，请联系管理员"})
            request.state.user = user
            request.state.role = role
            request.state.role_name = role.name
            request.state.permissions = J(role.permissions_json, [])
            auth_paths = {"/api/auth/me", "/api/auth/logout", "/api/auth/change-password"}
            if "p1" not in request.state.permissions and request.url.path not in auth_paths:
                return JSONResponse(status_code=403, content={"detail": "当前角色没有舆情查看权限"})
        finally:
            db.close()
    return await call_next(request)


@app.on_event("startup")
def startup():
    validate_production_config()
    db = next(get_db())
    seed(db)
    db.close()
    threading.Thread(target=report_scheduler_loop, daemon=True, name="report-scheduler").start()


def require_permission(request: Request, permission: str):
    if permission not in getattr(request.state, "permissions", []):
        raise HTTPException(status_code=403, detail="当前角色没有此操作权限")


def require_admin(request: Request):
    path = request.url.path
    if path.startswith("/api/schemes"):
        permission = "p4"
    elif path.endswith("/advice"):
        permission = "p2"
    elif path.endswith(("/status", "/risk", "/focus")):
        permission = "p3"
    elif path.startswith("/api/reports"):
        permission = "p5"
    else:
        permission = "p6"
    require_permission(request, permission)


def scheme_out(s):
    return {
        "id": s.id, "name": s.name, "keywords": J(s.keywords_json, []),
        "platforms": J(s.platforms_json, []), "region": s.region,
        "dimensions": J(s.dimensions_json, []), "risk_config_version": s.risk_config_version,
        "report_frequency": s.report_frequency, "report_window_start": s.report_window_start,
        "report_window_end": s.report_window_end, "station_alert": s.station_alert,
        "enabled": s.enabled, "created_by": s.created_by, "updated_by": s.updated_by,
        "created_at": s.created_at.isoformat(), "updated_at": s.updated_at.isoformat(),
    }


def item_out(item):
    author = item.author
    return {
        "id": item.id, "source_channel": item.source_channel, "source_platform": item.source_platform,
        "source_unique_id": item.source_unique_id, "source_post_id": item.source_post_id,
        "content_type": item.content_type, "media_type": item.media_type, "title": item.title,
        "content": item.content, "url": item.url, "publish_time": item.publish_time,
        "received_time": item.received_time.isoformat(), "parent_source_unique_id": item.parent_source_unique_id,
        "relation_type": item.relation_type, "raw_payload": J(item.raw_payload, {}),
        "author": None if not author else {
            "id": author.id, "external_id": author.external_id, "nickname": author.nickname,
            "level": author.level, "note": author.note, "is_focus": author.is_focus,
            "extra": J(author.extra_json, {}),
        },
    }


def sentiment_out(s, db):
    out = item_out(s.source_item)
    level = db.query(RiskLevel).filter(RiskLevel.name == s.risk_level).first()
    out.update({
        "sentiment_id": s.id, "scheme_id": s.scheme_id,
        "scheme_name": s.scheme.name if s.scheme else None,
        "is_sentiment": s.is_sentiment, "sentiment_polarity": s.sentiment_polarity, "risk_level": s.risk_level,
        "risk_color": level.color if level else None, "risk_color_value": level.color_value if level else None,
        "ai_risk_level": s.ai_risk_level or s.risk_level, "risk_reviewed": s.risk_reviewed,
        "reviewed_by": s.reviewed_by, "reviewed_at": s.reviewed_at.isoformat() if s.reviewed_at else None,
        "risk_reason": s.risk_reason, "status": s.status,
        "disposition_by": s.disposition_by,
        "disposition_by_name": (db.query(User).filter(User.username == s.disposition_by).first().name if s.disposition_by and db.query(User).filter(User.username == s.disposition_by).first() else s.disposition_by),
        "disposition_at": s.disposition_at.isoformat() if s.disposition_at else None,
        "focus_state": s.focus_state,
        "is_focus": s.focus_state == "focus" or (s.focus_state == "inherit" and bool(s.source_item.author and s.source_item.author.is_focus)),
        "model_version": s.model_version, "risk_version": s.risk_version,
        "tag_names": [st.tag.name if st.tag else "未分类" for st in s.tags],
        "created_at": s.created_at.isoformat(), "updated_at": s.updated_at.isoformat(),
        "advices": [{"id": a.id, "content": a.content, "reason": a.reason, "created_at": a.created_at.isoformat()} for a in s.advices],
    })
    return out


def add_notification(db, sentiment):
    if not sentiment.is_sentiment:
        return
    if sentiment.scheme and not sentiment.scheme.station_alert:
        return
    db.add(Notification(
        sentiment_id=sentiment.id,
        title=f"{sentiment.risk_level}舆情预警",
        content=sentiment.source_item.content[:500],
    ))


@app.get("/api/health")
def health():
    return {"status": "ok", "model_mode": "live" if model_service.live else "mock", "time": now()}


@app.post("/api/auth/login")
def login(payload: dict, db: Session = Depends(get_db)):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    user = db.query(User).filter(User.username == username).first()
    if not user or not user.active or not verify_password(password, user.password_hash):
        raise HTTPException(401, "账号或密码错误")
    role = db.query(Role).filter(Role.code == user.role).first()
    if not role:
        raise HTTPException(403, "账号未分配有效角色，请联系管理员")
    token = create_session(db, user)
    user.last_login = datetime.utcnow()
    log(db, "登录系统", username, "登录成功", user)
    db.commit()
    result = public_user(user)
    result.update({"role_name": role.name, "permissions": J(role.permissions_json, [])})
    return {"access_token": token, "token_type": "bearer", "expires_in": SESSION_HOURS * 3600, "user": result}


@app.get("/api/auth/me")
def me(request: Request):
    result = public_user(request.state.user)
    result.update({"role_name": request.state.role_name, "permissions": request.state.permissions})
    return result


@app.post("/api/auth/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    import hashlib
    db.query(AuthSession).filter(AuthSession.token_hash == hashlib.sha256(token.encode()).hexdigest()).delete()
    db.commit()
    return {"ok": True}


@app.post("/api/auth/change-password")
def change_password(payload: dict, request: Request, db: Session = Depends(get_db)):
    # 中间件会话已关闭，必须在当前事务中重新绑定用户，否则密码修改不会持久化。
    user = db.get(User, request.state.user.id)
    old_password = str(payload.get("old_password") or "")
    new_password = str(payload.get("new_password") or "")
    if not verify_password(old_password, user.password_hash):
        raise HTTPException(400, "原密码不正确")
    if not validate_new_password(new_password):
        raise HTTPException(400, "新密码须为 8–16 位，并同时包含大写字母、小写字母、数字和特殊符号")
    if verify_password(new_password, user.password_hash):
        raise HTTPException(400, "新密码不能与原密码相同")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.query(AuthSession).filter(AuthSession.user_id == user.id).delete()
    token = create_session(db, user)
    log(db, "修改密码", user.username, "已注销其他登录会话", user)
    db.commit()
    return {"access_token": token, "expires_in": SESSION_HOURS * 3600}


@app.get("/api/schemes")
def list_schemes(db: Session = Depends(get_db)):
    return [scheme_out(s) for s in db.query(Scheme).order_by(Scheme.id.desc()).all()]


def validate_keywords(payload):
    keywords = [str(k).strip() for k in payload.get("keywords", []) if str(k).strip()]
    if not keywords:
        raise HTTPException(400, "至少需要一个关键词")
    total = sum(len(k) for k in keywords)
    if total > 100:
        raise HTTPException(400, f"关键词合计 {total} 个字符，超过 100 字限制")
    return keywords


@app.post("/api/schemes")
def create_scheme(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "方案名称不能为空")
    keywords = validate_keywords(payload)
    s = Scheme(
        name=name, keywords_json=dumps(keywords), platforms_json=dumps(payload.get("platforms", ["shark"])),
        region=payload.get("region", "全国"), dimensions_json=dumps(payload.get("dimensions", ["post", "comment"])),
        report_frequency=payload.get("report_frequency", "每周"), report_window_start=payload.get("report_window_start"),
        report_window_end=payload.get("report_window_end"), station_alert=payload.get("station_alert", True), enabled=payload.get("enabled", True),
        created_by=request.state.user.username, updated_by=request.state.user.username,
    )
    db.add(s)
    log(db, "创建方案", name, f"关键词 {len(keywords)} 个，合计 {sum(len(k) for k in keywords)} 字", request.state.user)
    db.commit()
    db.refresh(s)
    return scheme_out(s)


@app.put("/api/schemes/{scheme_id}")
def update_scheme(scheme_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    s = db.get(Scheme, scheme_id)
    if not s:
        raise HTTPException(404, "方案不存在")
    if "name" in payload:
        s.name = payload["name"].strip() or s.name
    if "keywords" in payload:
        s.keywords_json = dumps(validate_keywords(payload))
    for key, column in (("platforms", "platforms_json"), ("dimensions", "dimensions_json")):
        if key in payload:
            setattr(s, column, dumps(payload[key]))
    for key in ("region", "report_frequency", "report_window_start", "report_window_end", "station_alert", "enabled"):
        if key in payload:
            setattr(s, key, payload[key])
    s.updated_by = request.state.user.username
    log(db, "更新方案", s.name, dumps(payload), request.state.user)
    db.commit()
    db.refresh(s)
    return scheme_out(s)


@app.delete("/api/schemes/{scheme_id}")
def delete_scheme(scheme_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    s = db.get(Scheme, scheme_id)
    if not s:
        raise HTTPException(404, "方案不存在")
    if db.query(Sentiment).filter(Sentiment.scheme_id == s.id).count():
        raise HTTPException(400, "方案已有舆情记录，请停用而不是删除，以保留历史归属")
    log(db, "删除方案", s.name, "删除方案及其监控配置", request.state.user)
    db.delete(s)
    db.commit()
    return {"ok": True}


@app.get("/api/platforms")
def list_platforms(db: Session = Depends(get_db)):
    return [{"id": p.id, "code": p.code, "name": p.name, "enabled": p.enabled, "is_reserved": p.is_reserved, "connection_status": p.connection_status, "config": J(p.config_json, {})} for p in db.query(Platform).all()]


@app.put("/api/platforms/{code}")
def toggle_platform(code: str, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    p = db.query(Platform).filter(Platform.code == code).first()
    if not p:
        raise HTTPException(404, "平台不存在")
    enabled = bool(payload.get("enabled"))
    if code == "shark" and not enabled:
        raise HTTPException(400, "鲨鱼为本期正式数据源，不能停用")
    adapter_ready = os.getenv("GRAVITY_ADAPTER_ENABLED", "false").lower() == "true"
    if code != "shark" and enabled and not adapter_ready:
        raise HTTPException(400, "本期仅做接口预留，外部平台适配器启用后方可开启")
    p.enabled = enabled
    p.connection_status = "已连接" if enabled else "预留"
    log(db, "更新平台开关", p.name, f"enabled={enabled}", request.state.user)
    db.commit()
    return {"code": p.code, "enabled": p.enabled, "connection_status": p.connection_status}


def risk_levels(db):
    return [{"id": r.id, "code": r.code, "name": r.name, "color": r.color, "color_value": r.color_value, "description": r.description, "version": r.version, "builtin": r.builtin, "effective_at": r.effective_at.isoformat()} for r in db.query(RiskLevel).order_by(RiskLevel.id).all()]


def validated_risk_color(payload, current=None):
    color = payload.get("color", current.color if current else "purple")
    if color not in {"red", "orange", "blue", "green", "purple", "other"}:
        raise HTTPException(400, "标识颜色不正确")
    if color != "other":
        return color, None
    value = str(payload.get("color_value") or (current.color_value if current else "")).upper()
    if len(value) != 7 or not value.startswith("#") or not all(char in "0123456789ABCDEF" for char in value[1:]):
        raise HTTPException(400, "自定义颜色须为 #RRGGBB 格式的颜色代码")
    return color, value


@app.get("/api/risk-levels")
def list_risk_levels(db: Session = Depends(get_db)):
    return risk_levels(db)


@app.put("/api/risk-levels/{level_id}")
def update_risk_level(level_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    if not payload.get("confirm"):
        raise HTTPException(400, "此修改会影响后续判断，但不会对已经形成的信息生效，确认保存吗")
    level = db.get(RiskLevel, level_id)
    if not level:
        raise HTTPException(404, "风险等级不存在")
    description = (payload.get("description") or "").strip()
    name = (payload.get("name") or level.name).strip()
    if not description or not name:
        raise HTTPException(400, "等级名称和判定说明不能为空")
    level.name = name
    level.color, level.color_value = validated_risk_color(payload, level)
    level.description = description
    level.version += 1
    level.effective_at = datetime.utcnow()
    log(db, "修改风险判定说明", level.name, f"新版本={level.version}，仅影响后续判断", request.state.user)
    db.commit()
    return {"ok": True, "version": level.version, "effective_at": level.effective_at.isoformat(), "levels": risk_levels(db)}


@app.post("/api/risk-levels")
def create_risk_level(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    name = (payload.get("name") or "").strip()
    description = (payload.get("description") or "").strip()
    if not name or not description:
        raise HTTPException(400, "等级名称和判定说明不能为空")
    if db.query(RiskLevel).filter(RiskLevel.name == name).first():
        raise HTTPException(400, "风险等级已存在")
    color, color_value = validated_risk_color(payload)
    level = RiskLevel(code=f"custom_{int(datetime.utcnow().timestamp() * 1000)}", name=name, color=color, color_value=color_value, description=description, builtin=False)
    db.add(level)
    log(db, "新增风险等级", name, description, request.state.user)
    db.commit()
    db.refresh(level)
    return {"id": level.id, "code": level.code, "name": level.name, "color": level.color, "color_value": level.color_value, "version": level.version}


@app.delete("/api/risk-levels/{level_id}")
def delete_risk_level(level_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    level = db.get(RiskLevel, level_id)
    if not level:
        raise HTTPException(404, "风险等级不存在")
    if level.builtin:
        raise HTTPException(400, "系统预置等级不可删除")
    if db.query(Sentiment).filter(Sentiment.risk_level == level.name).count():
        raise HTTPException(400, "该等级已有历史舆情，不可删除")
    log(db, "删除风险等级", level.name, "自定义等级", request.state.user)
    db.delete(level)
    db.commit()
    return {"ok": True}


def upsert_author(db, author_id, nickname=None, level=None, note=None, focus=False, extra=None):
    if not author_id:
        return None
    author = db.query(Author).filter(Author.external_id == str(author_id)).first()
    if not author:
        author = Author(external_id=str(author_id), nickname=nickname, level=level, note=note, is_focus=focus, extra_json=dumps(extra or {}))
        db.add(author)
        db.flush()
    else:
        if nickname is not None:
            author.nickname = nickname
        if level is not None:
            author.level = level
        if note is not None:
            author.note = note
        if focus:
            author.is_focus = True
        if extra:
            merged = J(author.extra_json, {})
            merged.update(extra)
            author.extra_json = dumps(merged)
    return author


def normalize_payload(db, payload, channel):
    source_platform = payload.get("platform") or payload.get("source_platform") or ("shark" if channel == "shark" else "unknown")
    source_unique_id = payload.get("unique_id") or payload.get("source_unique_id") or payload.get("post_id") or payload.get("event_id")
    if not source_unique_id:
        raise HTTPException(400, "缺少唯一标识 unique_id 或 source_unique_id")
    content = payload.get("content") or payload.get("text") or payload.get("title") or ""
    feature = payload.get("feature") or {}
    if not content:
        content = feature.get("ocr") or feature.get("asr") or ""
    if not content:
        raise HTTPException(400, "缺少正文内容")
    original_map = {0: "repost", 1: "post", 2: "comment"}
    content_type = payload.get("content_type") or original_map.get(payload.get("is_original"), "post")
    category_map = {1: "text", 2: "video"}
    media_type = category_map.get(payload.get("post_category"), "text")
    author_id = payload.get("author_id") or payload.get("user_id") or (payload.get("user_info") or {}).get("user_id")
    nickname = payload.get("nickname") or (payload.get("user_info") or {}).get("nickname")
    author = upsert_author(db, author_id, nickname, payload.get("user_level"), payload.get("note"), bool(payload.get("is_focus")), payload.get("user_info") or {})
    return {
        "source_channel": channel, "source_platform": source_platform,
        "source_unique_id": str(source_unique_id), "source_post_id": payload.get("post_id"),
        "content_type": content_type, "media_type": media_type, "title": payload.get("title"),
        "content": content, "content_html": payload.get("content_html"), "url": payload.get("url"),
        "author_id": author.id if author else None, "publish_time": payload.get("publish_time") or payload.get("post_publish_time"),
        "parent_source_unique_id": payload.get("parent_id") or (payload.get("origin") or {}).get("unique_id"),
        "relation_type": payload.get("relation_type"), "raw_payload": dumps(payload), "schema_version": "1.0",
    }


def store_item(db, data):
    item = db.query(SourceItem).filter_by(source_channel=data["source_channel"], source_platform=data["source_platform"], source_unique_id=data["source_unique_id"]).first()
    if not item:
        item = SourceItem(**data)
        db.add(item)
        db.flush()
    else:
        for key, value in data.items():
            setattr(item, key, value)
    return item


def match_schemes(db, text, source_platform=None):
    text = text.lower()
    matches = []
    for scheme in db.query(Scheme).filter(Scheme.enabled == True).all():
        platforms = J(scheme.platforms_json, [])
        if source_platform and platforms and source_platform not in platforms:
            continue
        keywords = J(scheme.keywords_json, [])
        if keywords and all(k.lower() in text for k in keywords):
            matches.append(scheme)
    return matches


def create_sentiment_if_needed(db, item, scheme, judge=True):
    existing = db.query(Sentiment).filter_by(source_item_id=item.id).first()
    if existing:
        return existing
    s = Sentiment(source_item_id=item.id, scheme_id=scheme.id if scheme else None)
    db.add(s)
    db.flush()
    if judge:
        levels = risk_levels(db)
        try:
            result = model_service.judge(item.content, levels)
        except ModelServiceError as exc:
            db.delete(s)
            db.add(ModelCall(sentiment_id=None, prompt_version=model_service.prompt_version, status="failed", latency_ms=model_service.last_latency_ms))
            db.commit()
            raise HTTPException(502, str(exc)) from exc
        s.is_sentiment = result["is_sentiment"]
        s.sentiment_polarity = result.get("sentiment_polarity") or ("敏感" if result["is_sentiment"] else "非敏感")
        s.risk_level = result["risk_level"]
        s.ai_risk_level = result["risk_level"]
        s.risk_reason = result["risk_reason"]
        s.model_version = model_service.prompt_version
        s.risk_version = max([r["version"] for r in levels], default=1)
        db.add(ModelCall(sentiment_id=s.id, prompt_version=model_service.prompt_version, status="success", latency_ms=model_service.last_latency_ms if model_service.live else 0))
    else:
        s.is_sentiment = True
        s.risk_reason = "ECHO 舆情研判模型已完成信息预处理与风险分析。"
    db.flush()
    add_notification(db, s)
    return s


def event_body(payload):
    if isinstance(payload.get("payload"), dict):
        body = dict(payload["payload"])
        for key in ("event_id", "event_type", "occurred_at"):
            if key in payload:
                body[key] = payload[key]
        return body
    return dict(payload)


def check_ingest_token(authorization, env_name, development_default):
    expected = os.getenv(env_name, development_default)
    if authorization != f"Bearer {expected}":
        raise HTTPException(401, "访问令牌无效")


def duplicate_event(db, channel, event_id):
    return bool(event_id and db.query(IngestEvent).filter_by(event_id=event_id, channel=channel).first())


@app.post("/api/ingest/shark")
@app.post("/api/v1/ingest/shark")
def ingest_shark(payload: dict, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    check_ingest_token(authorization, "SHARK_ACCESS_TOKEN", "dev-shark-token")
    body = event_body(payload)
    event_id = str(body.get("event_id") or body.get("unique_id") or body.get("source_unique_id") or "")
    if duplicate_event(db, "shark", event_id):
        return {"code": 0, "message": "duplicate", "event_id": event_id, "duplicate": True, "matched_count": 0, "sentiments": []}
    data = normalize_payload(db, body, "shark")
    data["raw_payload"] = dumps(payload)
    item = store_item(db, data)
    event_type = str(body.get("event_type") or "create").lower()
    existing = db.query(Sentiment).filter_by(source_item_id=item.id).first()
    if event_type in ("delete", "deleted", "删除"):
        if existing:
            existing.status = "已忽略"
            log(db, "来源信息删除", item.source_unique_id, "来源方通知删除，保留历史并转为已忽略")
        db.add(IngestEvent(event_id=event_id or f"shark-{item.id}-{time.time_ns()}", channel="shark"))
        db.commit()
        return {"code": 0, "message": "deleted", "event_id": event_id, "matched_count": 0, "sentiments": []}
    matches = match_schemes(db, f"{item.title or ''} {item.content}", item.source_platform)
    results = []
    if matches:
        results.append(sentiment_out(create_sentiment_if_needed(db, item, matches[0], judge=True), db))
    db.add(IngestEvent(event_id=event_id or f"shark-{item.id}-{time.time_ns()}", channel="shark"))
    log(db, "接收鲨鱼信息", item.source_unique_id, f"命中方案 {len(matches)} 个")
    db.commit()
    return {"code": 0, "message": "accepted", "event_id": event_id, "source_item_id": item.id, "matched_count": len(matches), "sentiments": results}


@app.post("/api/ingest/gravity")
@app.post("/api/v1/ingest/gravity")
def ingest_gravity(payload: dict, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    check_ingest_token(authorization, "GRAVITY_ACCESS_TOKEN", "dev-gravity-token")
    body = event_body(payload)
    event_id = str(body.get("event_id") or body.get("unique_id") or body.get("source_unique_id") or "")
    if duplicate_event(db, "gravity", event_id):
        return {"code": 0, "message": "duplicate", "duplicate": True, "sentiments": []}
    scheme_id = body.get("scheme_id")
    if not isinstance(scheme_id, int):
        raise HTTPException(400, "外部信息接口必须携带本次调用的方案 ID")
    scheme = db.get(Scheme, scheme_id)
    if not scheme or not scheme.enabled:
        raise HTTPException(400, "外部信息接口使用的方案不存在或已停用")
    data = normalize_payload(db, body, "gravity")
    data["raw_payload"] = dumps(payload)
    item = store_item(db, data)
    sentiment = create_sentiment_if_needed(db, item, scheme, judge=False)
    db.add(IngestEvent(event_id=event_id or f"gravity-{item.id}-{time.time_ns()}", channel="gravity"))
    log(db, "接收外部平台信息", item.source_unique_id, "信息已进入统一处置流程")
    db.commit()
    return {"code": 0, "message": "accepted", "source_item_id": item.id, "sentiments": [sentiment_out(sentiment, db)]}


def sentiment_query(db, q="", risk_level="", status="", status_group="", scheme_id=None, source_channel="", content_type="", tag_id=None, start=None, end=None):
    query = db.query(Sentiment).join(SourceItem).filter(Sentiment.is_sentiment == True)
    if status_group == "completed":
        query = query.filter(Sentiment.status.in_(["已处理", "已归档"]))
    if content_type:
        query = query.filter(SourceItem.content_type == content_type)
    if q:
        query = query.filter(SourceItem.content.contains(q))
    if risk_level:
        query = query.filter(Sentiment.risk_level == risk_level)
    if status:
        query = query.filter(Sentiment.status == status)
    if scheme_id:
        query = query.filter(Sentiment.scheme_id == scheme_id)
    if source_channel:
        query = query.filter(SourceItem.source_channel == source_channel)
    if tag_id:
        query = query.join(SentimentTag).filter(SentimentTag.tag_id == tag_id)
    if start:
        query = query.filter(Sentiment.created_at >= parse_time(start))
    if end:
        query = query.filter(Sentiment.created_at <= parse_time(end, end=True))
    return query


@app.get("/api/sentiments")
def list_sentiments(q: str = "", risk_level: str = "", status: str = "", status_group: str = "", scheme_id: int | None = None, source_channel: str = "", content_type: str = "", tag_id: int | None = None, start: str = "", end: str = "", operation_start: str = "", operation_end: str = "", sort: str = "received", limit: int = 200, offset: int = 0, db: Session = Depends(get_db)):
    limit = min(max(limit, 1), 500)
    query = sentiment_query(db, q, risk_level, status, status_group, scheme_id, source_channel, content_type, tag_id, start, end)
    if operation_start:
        query = query.filter(Sentiment.disposition_at >= parse_time(operation_start))
    if operation_end:
        query = query.filter(Sentiment.disposition_at <= parse_time(operation_end, end=True))
    order_field = Sentiment.disposition_at if sort == "disposition" else Sentiment.created_at
    return [sentiment_out(s, db) for s in query.order_by(order_field.desc(), Sentiment.id.desc()).offset(max(offset, 0)).limit(limit).all()]


@app.get("/api/sentiments/export")
def export_sentiments(q: str = "", risk_level: str = "", status: str = "", status_group: str = "", scheme_id: int | None = None, source_channel: str = "", content_type: str = "", tag_id: int | None = None, start: str = "", end: str = "", db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    rows = sentiment_query(db, q, risk_level, status, status_group, scheme_id, source_channel, content_type, tag_id, start, end).order_by(Sentiment.created_at.desc()).all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "舆情信息"
    sheet.append(["舆情ID", "来源", "平台", "风险等级", "状态", "方案", "作者ID", "内容", "标签", "发布时间", "接收时间"])
    for s in rows:
        sheet.append([s.id, "内部信息" if s.source_item.source_channel == "shark" else "外部信息", s.source_item.source_platform, s.risk_level, s.status, s.scheme.name if s.scheme else "未分配", s.source_item.author.external_id if s.source_item.author else "", s.source_item.content, "、".join(st.tag.name if st.tag else "未分类" for st in s.tags), s.source_item.publish_time or "", s.created_at.strftime("%Y-%m-%d %H:%M:%S")])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1677FF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    widths = [12, 12, 14, 14, 12, 20, 18, 60, 22, 22, 22]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=sentiments.xlsx"},
    )


@app.get("/api/sentiments/{sentiment_id}")
def get_sentiment(sentiment_id: int, db: Session = Depends(get_db)):
    s = db.get(Sentiment, sentiment_id)
    if not s:
        raise HTTPException(404, "舆情不存在")
    return sentiment_out(s, db)


@app.post("/api/sentiments/{sentiment_id}/advice")
def generate_advice(sentiment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    s = db.get(Sentiment, sentiment_id)
    if not s:
        raise HTTPException(404, "舆情不存在")
    if not s.is_sentiment:
        raise HTTPException(400, "非舆情内容不生成处理建议")
    if s.advices and not payload.get("force"):
        return {"sentiment_id": s.id, "advices": [{"content": a.content, "reason": a.reason} for a in s.advices]}
    try:
        suggestions = model_service.advise(s.source_item.content, s.risk_level)
    except ModelServiceError as exc:
        db.add(ModelCall(sentiment_id=s.id, prompt_version=model_service.prompt_version, status="failed", latency_ms=model_service.last_latency_ms))
        db.commit()
        raise HTTPException(502, str(exc)) from exc
    if s.advices:
        db.query(Advice).filter(Advice.sentiment_id == s.id).delete()
    for item in suggestions:
        db.add(Advice(sentiment_id=s.id, content=item["content"], reason=item.get("reason", "")))
    db.add(ModelCall(sentiment_id=s.id, prompt_version=model_service.prompt_version, status="success", latency_ms=model_service.last_latency_ms if model_service.live else 0))
    log(db, "生成处理策略", f"舆情#{s.id}", f"生成 {len(suggestions)} 个文本回帖建议", request.state.user)
    db.commit()
    db.refresh(s)
    return {"sentiment_id": s.id, "advices": [{"content": a.content, "reason": a.reason} for a in s.advices]}


def add_disposition_record(db, sentiment, user, note=""):
    db.add(DispositionRecord(
        sentiment_id=sentiment.id,
        ai_risk_level=sentiment.ai_risk_level or sentiment.risk_level,
        new_risk_level=sentiment.risk_level,
        status=sentiment.status,
        operator_username=user.username,
        operator_name=user.name,
        note=note,
    ))


def disposition_record_out(record):
    return {
        "id": record.id, "sentiment_id": record.sentiment_id,
        "ai_risk_level": record.ai_risk_level, "new_risk_level": record.new_risk_level,
        "status": record.status, "operator_username": record.operator_username,
        "operator_name": record.operator_name, "note": record.note,
        "created_at": record.created_at.isoformat(),
    }


@app.get("/api/sentiments/{sentiment_id}/disposition-history")
def disposition_history(sentiment_id: int, limit: int = 50, db: Session = Depends(get_db)):
    if not db.get(Sentiment, sentiment_id):
        raise HTTPException(404, "舆情不存在")
    limit = min(max(limit, 1), 200)
    rows = db.query(DispositionRecord).filter(DispositionRecord.sentiment_id == sentiment_id).order_by(DispositionRecord.id.desc()).limit(limit).all()
    return [disposition_record_out(record) for record in rows]


@app.post("/api/sentiments/{sentiment_id}/status")
def change_status(sentiment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    s = db.get(Sentiment, sentiment_id)
    if not s:
        raise HTTPException(404, "舆情不存在")
    status = payload.get("status")
    if status not in ("待处理", "后续跟进", "已处理", "已归档", "已忽略"):
        raise HTTPException(400, "无效状态")
    if status == "已归档":
        risk_level = payload.get("risk_level")
        if risk_level:
            if risk_level not in {item.name for item in db.query(RiskLevel).all()}:
                raise HTTPException(400, "风险等级不存在")
            s.risk_level = risk_level
            s.risk_reviewed = True
            s.reviewed_by = request.state.user.username
            s.reviewed_at = datetime.utcnow()
        if payload.get("disposition_status", s.status) != "已处理":
            raise HTTPException(400, "只有已处理的舆情才能归档")
        tag_ids = payload.get("tag_ids") or []
        tags = db.query(BusinessTag).filter(BusinessTag.id.in_(tag_ids)).all() if tag_ids else []
        if not tags:
            raise HTTPException(400, "归档时至少选择一个有效业务标签")
        db.query(SentimentTag).filter(SentimentTag.sentiment_id == s.id).delete()
        for tag in tags:
            db.add(SentimentTag(sentiment_id=s.id, tag_id=tag.id))
    if status != "待处理" and not s.risk_reviewed:
        raise HTTPException(400, "请先复核风险等级，再进行处置")
    if status == "已忽略" and not payload.get("confirm"):
        raise HTTPException(400, "误报操作需要二次确认")
    s.status = status
    s.disposition_by = request.state.user.username
    s.disposition_at = datetime.utcnow()
    note = str(payload.get("note") or "").strip()
    add_disposition_record(db, s, request.state.user, note)
    log(db, "变更舆情状态", f"舆情#{s.id}", f"变更为{status}" + (f"；备注：{note}" if note else ""), request.state.user)
    db.commit()
    return sentiment_out(s, db)


@app.post("/api/sentiments/{sentiment_id}/submit")
def submit_disposition(sentiment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    s = db.get(Sentiment, sentiment_id)
    if not s:
        raise HTTPException(404, "舆情不存在")
    status = payload.get("status")
    if status not in ("后续跟进", "已处理", "已忽略"):
        raise HTTPException(400, "普通提交仅支持后续跟进、已处理或误报；归档请使用独立归档弹窗")
    risk_level = payload.get("risk_level")
    if risk_level not in {item.name for item in db.query(RiskLevel).all()}:
        raise HTTPException(400, "请先选择有效的复核风险等级")
    if status == "已忽略" and not payload.get("confirm"):
        raise HTTPException(400, "误报操作需要二次确认")
    note = str(payload.get("note") or "").strip()
    s.risk_level = risk_level
    s.risk_reviewed = True
    s.reviewed_by = request.state.user.username
    s.reviewed_at = datetime.utcnow()
    s.status = status
    s.disposition_by = request.state.user.username
    s.disposition_at = datetime.utcnow()
    add_disposition_record(db, s, request.state.user, note)
    log(db, "提交处置结果", f"舆情#{s.id}", f"复核等级：{risk_level}；处置状态：{status}" + (f"；备注：{note}" if note else ""), request.state.user)
    db.commit()
    return sentiment_out(s, db)


@app.post("/api/sentiments/{sentiment_id}/risk")
def change_risk(sentiment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    s = db.get(Sentiment, sentiment_id)
    if not s:
        raise HTTPException(404, "舆情不存在")
    level = payload.get("risk_level")
    if level not in {item.name for item in db.query(RiskLevel).all()}:
        raise HTTPException(400, "风险等级不存在")
    s.risk_level = level
    s.risk_reviewed = True
    s.reviewed_by = request.state.user.username
    s.reviewed_at = datetime.utcnow()
    note = str(payload.get("note") or "").strip()
    add_disposition_record(db, s, request.state.user, note)
    log(db, "人工复核风险等级", f"舆情#{s.id}", level + (f"；备注：{note}" if note else ""), request.state.user)
    db.commit()
    return sentiment_out(s, db)


@app.get("/api/tags")
def list_tags(db: Session = Depends(get_db)):
    tags = db.query(BusinessTag).all()
    return [{"id": t.id, "name": t.name, "remark": t.remark, "builtin": t.builtin, "used_count": db.query(SentimentTag).filter(SentimentTag.tag_id == t.id).count()} for t in tags]


@app.post("/api/tags")
def create_tag(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    name = (payload.get("name") or "").strip()
    remark = str(payload.get("remark") or "").strip()
    if not name:
        raise HTTPException(400, "标签名称不能为空")
    if db.query(BusinessTag).filter(BusinessTag.name == name).first():
        raise HTTPException(400, "标签已存在")
    tag = BusinessTag(name=name, remark=remark, builtin=False)
    db.add(tag)
    log(db, "新增业务标签", name, remark, request.state.user)
    db.commit()
    db.refresh(tag)
    return {"id": tag.id, "name": tag.name, "remark": tag.remark, "builtin": tag.builtin, "used_count": 0}


@app.put("/api/tags/{tag_id}")
def rename_tag(tag_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    tag = db.get(BusinessTag, tag_id)
    if not tag:
        raise HTTPException(404, "标签不存在")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "标签名称不能为空")
    duplicate = db.query(BusinessTag).filter(BusinessTag.name == name, BusinessTag.id != tag.id).first()
    if duplicate:
        raise HTTPException(400, "标签已存在")
    old_name = tag.name
    tag.name = name
    if "remark" in payload:
        tag.remark = str(payload.get("remark") or "").strip()
    log(db, "重命名业务标签", old_name, f"新名称：{name}", request.state.user)
    db.commit()
    return {"id": tag.id, "name": tag.name, "remark": tag.remark, "builtin": tag.builtin}


@app.delete("/api/tags/{tag_id}")
def delete_tag(tag_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    tag = db.get(BusinessTag, tag_id)
    if not tag:
        raise HTTPException(404, "标签不存在")
    if tag.builtin:
        raise HTTPException(400, "预置标签不可删除")
    db.query(SentimentTag).filter(SentimentTag.tag_id == tag.id).delete()
    log(db, "删除业务标签", tag.name, "历史关联转为未分类", request.state.user)
    db.delete(tag)
    db.commit()
    return {"ok": True, "fallback": "未分类"}


@app.put("/api/authors/{author_id}/focus")
def toggle_author_focus(author_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    author = db.get(Author, author_id)
    if not author:
        raise HTTPException(404, "作者不存在")
    author.is_focus = bool(payload.get("is_focus", True))
    log(db, "更新重点关注", author.external_id, f"is_focus={author.is_focus}", request.state.user)
    db.commit()
    return {"id": author.id, "external_id": author.external_id, "is_focus": author.is_focus}


@app.get("/api/authors/{author_id}/sentiments")
def author_sentiments(author_id: int, db: Session = Depends(get_db)):
    author = db.get(Author, author_id)
    if not author:
        raise HTTPException(404, "作者不存在")
    rows = db.query(Sentiment).join(SourceItem).filter(SourceItem.author_id == author.id, Sentiment.is_sentiment == True).order_by(Sentiment.created_at.desc()).all()
    return [sentiment_out(s, db) for s in rows]


@app.get("/api/notifications")
def notifications(request: Request, unread_only: bool = False, db: Session = Depends(get_db)):
    user = request.state.user
    query = db.query(Notification).filter((Notification.user_id == None) | (Notification.user_id == user.id))
    if unread_only:
        query = query.filter(Notification.is_read == False)
    rows = query.order_by(Notification.created_at.desc()).limit(100).all()
    return {"unread": db.query(Notification).filter((Notification.user_id == None) | (Notification.user_id == user.id), Notification.is_read == False).count(), "items": [{"id": n.id, "sentiment_id": n.sentiment_id, "title": n.title, "content": n.content, "is_read": n.is_read, "created_at": n.created_at.isoformat()} for n in rows]}


@app.post("/api/notifications/{notification_id}/read")
def read_notification(notification_id: int, db: Session = Depends(get_db)):
    notification = db.get(Notification, notification_id)
    if not notification:
        raise HTTPException(404, "站内信不存在")
    notification.is_read = True
    db.commit()
    return {"ok": True}


@app.post("/api/notifications/read-all")
def read_all_notifications(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    db.query(Notification).filter((Notification.user_id == None) | (Notification.user_id == user.id), Notification.is_read == False).update({"is_read": True})
    db.commit()
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(
    period: str = Query(default="24h", alias="range"), start: str = "", end: str = "",
    scheme_id: int | None = None, source_channel: str = "", risk_level: str = "",
    granularity: str = "day", db: Session = Depends(get_db),
):
    now_dt = datetime.utcnow()
    days = {"24h": 1, "7d": 7, "30d": 30}.get(period, 1)
    range_start = parse_time(start) or now_dt - timedelta(days=365 * 5 if granularity == "year" else days)
    range_end = parse_time(end, end=True) or now_dt
    base = db.query(Sentiment).join(SourceItem).filter(
        Sentiment.is_sentiment == True,
        Sentiment.created_at >= range_start,
        Sentiment.created_at <= range_end,
    )
    raw_base = db.query(SourceItem).filter(SourceItem.received_time >= range_start, SourceItem.received_time <= range_end)
    if scheme_id or risk_level:
        raw_base = raw_base.join(Sentiment)
    if scheme_id:
        base = base.filter(Sentiment.scheme_id == scheme_id)
        raw_base = raw_base.filter(Sentiment.scheme_id == scheme_id)
    if source_channel:
        base = base.filter(SourceItem.source_channel == source_channel)
        raw_base = raw_base.filter(SourceItem.source_channel == source_channel)
    if risk_level:
        base = base.filter(Sentiment.risk_level == risk_level)
        raw_base = raw_base.filter(Sentiment.risk_level == risk_level)
    rows = base.all()
    raw_rows = raw_base.all()
    total = len(rows)
    risk_names = [r.name for r in db.query(RiskLevel).all()]
    risk = {name: sum(s.risk_level == name for s in rows) for name in risk_names}
    channels = {name: sum(s.source_item.source_channel == name for s in rows) for name in ["shark", "gravity"]}

    trend = []
    if granularity == "hour" or (period == "24h" and not start and granularity not in ("month", "year")):
        bucket_start = now_dt.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        for i in range(24):
            point = bucket_start + timedelta(hours=i)
            next_point = point + timedelta(hours=1)
            bucket_items = [item for item in raw_rows if point <= item.received_time < next_point]
            trend.append({"label": point.strftime("%H时"), "value": len(bucket_items), "sensitive": sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in bucket_items)})
    elif granularity == "year":
        current = range_start.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        while current <= range_end:
            next_point = current.replace(year=current.year + 1)
            bucket_items = [item for item in raw_rows if current <= item.received_time < next_point]
            trend.append({"label": current.strftime("%Y年"), "value": len(bucket_items), "sensitive": sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in bucket_items)})
            current = next_point
    elif granularity == "month":
        current = range_start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        while current <= range_end:
            year, month = current.year + int(current.month == 12), current.month % 12 + 1
            next_point = current.replace(year=year, month=month)
            bucket_items = [item for item in raw_rows if current <= item.received_time < next_point]
            trend.append({"label": current.strftime("%Y-%m"), "value": len(bucket_items), "sensitive": sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in bucket_items)})
            current = next_point
    else:
        current = range_start.replace(hour=0, minute=0, second=0, microsecond=0)
        while current <= range_end:
            next_point = current + timedelta(days=1)
            bucket_items = [item for item in raw_rows if current <= item.received_time < next_point]
            trend.append({"label": current.strftime("%m-%d"), "value": len(bucket_items), "sensitive": sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in bucket_items)})
            current = next_point

    duration = range_end - range_start
    previous_base = db.query(Sentiment).join(SourceItem).filter(
        Sentiment.is_sentiment == True,
        Sentiment.created_at >= range_start - duration,
        Sentiment.created_at < range_start,
    )
    if scheme_id:
        previous_base = previous_base.filter(Sentiment.scheme_id == scheme_id)
    if source_channel:
        previous_base = previous_base.filter(SourceItem.source_channel == source_channel)
    previous_rows = previous_base.all()
    comparison = {name: risk[name] - sum(item.risk_level == name for item in previous_rows) for name in risk_names}

    recent = base.filter(Sentiment.status.in_(["待处理", "后续跟进"])).order_by(Sentiment.created_at.desc()).limit(6).all()
    keywords = sorted({keyword for scheme in db.query(Scheme).all() for keyword in J(scheme.keywords_json, [])})
    hotwords = [{"word": word, "count": sum(word.lower() in item.content.lower() for item in raw_rows)} for word in keywords]
    latest_failure = db.query(ModelCall).filter(ModelCall.status == "failed").order_by(ModelCall.id.desc()).first()
    latest_sync = db.query(SyncRun).order_by(SyncRun.id.desc()).first()
    latest_received = db.query(SourceItem).order_by(SourceItem.received_time.desc()).first()
    today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    received_today = db.query(SourceItem).filter(SourceItem.received_time >= today_start).count()
    processed_today = sum(s.updated_at >= today_start and s.status in ("已处理", "已归档") for s in rows)
    processed_count = sum(s.status in ("已处理", "已归档") for s in rows)
    sensitive = sum(bool(item.sentiment and item.sentiment.sentiment_polarity == "敏感") for item in raw_rows)
    non_sensitive = sum(bool(item.sentiment and item.sentiment.sentiment_polarity == "非敏感") for item in raw_rows)
    neutral = len(raw_rows) - sensitive - non_sensitive
    return {
        "total": total,
        "pending": sum(s.status in ("待处理", "后续跟进") for s in rows),
        "processed": sum(s.status == "已处理" for s in rows),
        "processed_today": processed_today,
        "processed_rate": round(processed_count / total * 100, 1) if total else 0,
        "archived": sum(s.status == "已归档" for s in rows),
        "ignored": sum(s.status == "已忽略" for s in rows),
        "risk": risk, "comparison": comparison, "channels": channels, "trend": trend,
        "hotwords": sorted(hotwords, key=lambda x: x["count"], reverse=True)[:10],
        "recent": [sentiment_out(s, db) for s in recent],
        "info": {"total": len(raw_rows), "sensitive": sensitive, "non_sensitive": non_sensitive, "neutral": neutral},
        "alerts": {"count": total, "sensitive_rate": round(sensitive / len(raw_rows) * 100, 1) if raw_rows else 0},
        "runtime": {
            "source": "鲨鱼阅读 / 鲨鱼书店（API 对接）", "received_today": received_today,
            "last_received_at": latest_received.received_time.isoformat() if latest_received else None,
            "filtered_count": max(0, len(raw_rows) - len(rows)),
            "last_sync": None if not latest_sync else {"status": latest_sync.status, "message": latest_sync.message, "finished_at": latest_sync.finished_at.isoformat() if latest_sync.finished_at else None},
        },
        "model": {"mode": "live" if model_service.live else "mock", "status": "连接中" if model_service.live else "未连接", "latest_error_at": latest_failure.created_at.isoformat() if latest_failure else None},
        "range": {"start": range_start.isoformat(), "end": range_end.isoformat()},
    }


@app.get("/api/trend")
def trend_data(
    period: str = Query(default="7d", alias="range"), scheme_id: int | None = None,
    source_channel: str = "", risk_level: str = "", db: Session = Depends(get_db),
):
    now_dt = datetime.utcnow()
    if period == "24h":
        start = now_dt - timedelta(days=1)
    elif period == "month":
        start = now_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == "year":
        start = now_dt.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        period = "7d"
        start = (now_dt - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    duration = now_dt - start

    def rows_between(left, right):
        query = db.query(SourceItem).filter(SourceItem.received_time >= left, SourceItem.received_time < right)
        if scheme_id or risk_level:
            query = query.join(Sentiment)
        if scheme_id:
            query = query.filter(Sentiment.scheme_id == scheme_id)
        if source_channel:
            query = query.filter(SourceItem.source_channel == source_channel)
        if risk_level:
            query = query.filter(Sentiment.risk_level == risk_level)
        return query.all()

    rows = rows_between(start, now_dt + timedelta(microseconds=1))
    previous_rows = rows_between(start - duration, start)
    trend = []
    if period == "24h":
        current = now_dt.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        step = "hour"
    elif period == "year":
        current = start
        step = "month"
    else:
        current = start.replace(hour=0, minute=0, second=0, microsecond=0)
        step = "day"
    while current <= now_dt:
        if step == "hour":
            next_point = current + timedelta(hours=1)
            label = current.strftime("%H时")
        elif step == "month":
            year, month = current.year + int(current.month == 12), current.month % 12 + 1
            next_point = current.replace(year=year, month=month)
            label = current.strftime("%Y-%m")
        else:
            next_point = current + timedelta(days=1)
            label = current.strftime("%m-%d")
        bucket = [item for item in rows if current <= item.received_time < next_point]
        trend.append({
            "label": label,
            "value": len(bucket),
            "sensitive": sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in bucket),
        })
        current = next_point

    current_sensitive = sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in rows)
    previous_sensitive = sum(bool(item.sentiment and item.sentiment.is_sentiment) for item in previous_rows)
    delta = current_sensitive - previous_sensitive
    if delta > 0:
        keywords = sorted({keyword for scheme in db.query(Scheme).all() for keyword in J(scheme.keywords_json, [])})
        counts = [{
            "word": keyword,
            "count": sum(bool(item.sentiment and item.sentiment.is_sentiment) and keyword.lower() in item.content.lower() for item in rows),
        } for keyword in keywords]
        top = max(counts, key=lambda item: item["count"], default={"word": "相关风险", "count": 0})
        focus = f"“{top['word']}”相关信息" if top["count"] else "高风险等级相关内容"
        insight = f"敏感信息较上一周期增加 {delta} 条，主要集中在{focus}。"
    elif delta < 0:
        insight = f"敏感信息较上一周期减少 {abs(delta)} 条，整体风险热度有所下降。"
    else:
        insight = "敏感信息数量与上一周期持平。"
    return {
        "trend": trend, "insight": insight, "current_sensitive": current_sensitive,
        "previous_sensitive": previous_sensitive, "range": period,
    }


def report_rows(db, report):
    query = db.query(Sentiment).filter(Sentiment.is_sentiment == True)
    if report.scheme_id:
        query = query.filter(Sentiment.scheme_id == report.scheme_id)
    start = parse_time(report.window_start)
    end = parse_time(report.window_end, end=True)
    if start:
        query = query.filter(Sentiment.created_at >= start)
    if end:
        query = query.filter(Sentiment.created_at <= end)
    return query.order_by(Sentiment.created_at.desc()).all()


def report_summary(db, report):
    content = J(report.content_json, {})
    if content.get("facts"):
        return {
            "id": report.id, "name": report.name, "report_type": report.report_type,
            "scheme_id": report.scheme_id, "scheme_name": report.scheme.name if report.scheme else "全部方案",
            "window_start": report.window_start, "window_end": report.window_end,
            "status": report.status, "created_at": report.created_at.isoformat(),
            "total": content["facts"]["total"], "facts": content["facts"],
            "chapters": content.get("chapters", []),
            "evidence_sentiment_ids": content.get("evidence_sentiment_ids", []),
        }
    rows = report_rows(db, report)
    return {
        "id": report.id, "name": report.name, "report_type": report.report_type,
        "scheme_id": report.scheme_id, "scheme_name": report.scheme.name if report.scheme else "全部方案",
        "window_start": report.window_start, "window_end": report.window_end,
        "status": report.status, "created_at": report.created_at.isoformat(), "total": len(rows),
        "risk": {level.name: sum(s.risk_level == level.name for s in rows) for level in db.query(RiskLevel).all()},
        "status_counts": {status: sum(s.status == status for s in rows) for status in ["待处理", "后续跟进", "已处理", "已归档", "已忽略"]},
        "items": [sentiment_out(s, db) for s in rows[:200]], "chapters": [],
    }


def filtered_reports(db, report_type="", keyword="", scheme_id=None, start="", end=""):
    query = db.query(Report)
    if report_type:
        query = query.filter(Report.report_type == report_type)
    if keyword:
        query = query.filter(Report.name.contains(keyword))
    if scheme_id:
        query = query.filter(Report.scheme_id == scheme_id)
    if start:
        query = query.filter(Report.created_at >= parse_time(start))
    if end:
        query = query.filter(Report.created_at <= parse_time(end, end=True))
    return query


def report_list_item(report):
    return {"id": report.id, "name": report.name, "report_type": report.report_type, "scheme_id": report.scheme_id, "scheme_name": report.scheme.name if report.scheme else "全部方案", "window_start": report.window_start, "window_end": report.window_end, "status": report.status, "created_at": report.created_at.isoformat()}


@app.get("/api/reports")
def list_reports(request: Request, report_type: str = "", keyword: str = "", scheme_id: int | None = None, start: str = "", end: str = "", db: Session = Depends(get_db)):
    require_admin(request)
    rows = filtered_reports(db, report_type, keyword, scheme_id, start, end).order_by(Report.id.desc()).all()
    return [report_list_item(report) for report in rows]


@app.get("/api/reports/export")
def export_reports(request: Request, report_type: str = "", keyword: str = "", scheme_id: int | None = None, start: str = "", end: str = "", db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    require_admin(request)
    rows = filtered_reports(db, report_type, keyword, scheme_id, start, end).order_by(Report.id.desc()).all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "舆情报告"
    sheet.append(["报告ID", "报告名称", "类型", "来源方案", "统计开始时间", "统计结束时间", "生成时间", "状态"])
    for report in rows:
        sheet.append([report.id, report.name, report.report_type, report.scheme.name if report.scheme else "全部方案", report.window_start, report.window_end, report.created_at.strftime("%Y-%m-%d %H:%M:%S"), report.status])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1677FF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for column, width in zip("ABCDEFGH", [12, 42, 14, 22, 23, 23, 23, 14]):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=reports.xlsx"})


@app.post("/api/reports")
def create_report(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    start = payload.get("window_start") or ""
    end = payload.get("window_end") or ""
    if not start or not end:
        raise HTTPException(400, "请填写完整的统计时间窗口")
    report_type = payload.get("report_type", "临时报告")
    if report_type not in ("日报", "周报", "月报", "临时报告"):
        raise HTTPException(400, "报告类型不正确")
    try:
        report = build_analysis_report(
            db, model_service, payload.get("scheme_id"), start, end, report_type,
            name=(payload.get("name") or "").strip() or None,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ModelServiceError as exc:
        raise HTTPException(502, str(exc)) from exc
    log(db, "生成分析报告", report.name, f"{start}~{end}", request.state.user)
    db.commit()
    return {"id": report.id, "name": report.name, "status": report.status}


@app.get("/api/reports/{report_id}")
def preview_report(report_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "报告不存在")
    return report_summary(db, report)


@app.get("/api/reports/{report_id}/download")
def download_report(report_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    report = db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "报告不存在")
    summary = report_summary(db, report)
    doc = Document()
    doc.add_heading(report.name, 0)
    doc.add_paragraph(f"来源方案：{summary['scheme_name']}")
    doc.add_paragraph(f"统计窗口：{report.window_start} 至 {report.window_end}")
    doc.add_paragraph(f"生成时间：{report.created_at.isoformat()}")
    doc.add_paragraph("本报告由 AI 基于系统真实统计和代表性原文生成，请复核后使用。")
    if summary["chapters"]:
        facts = summary["facts"]
        doc.add_heading("统计概览", level=1)
        doc.add_paragraph(f"本窗口共形成 {facts['total']} 条舆情记录。")
        doc.add_paragraph("风险分布：" + "、".join(f"{name} {count} 条" for name, count in facts["risk"].items()) + "。")
        doc.add_paragraph("处置情况：" + "、".join(f"{name} {count} 条" for name, count in facts["status_counts"].items()) + "。")
        for chapter in summary["chapters"]:
            doc.add_heading(chapter["title"], level=1)
            for paragraph in chapter["paragraphs"]:
                doc.add_paragraph(paragraph)
        doc.add_heading("代表性原文", level=1)
        for item in facts["representatives"][:8]:
            doc.add_paragraph(f"[{item['risk_level']}｜{item['status']}｜舆情#{item['sentiment_id']}] {item['content']}")
    else:
        doc.add_heading("一、总体情况", level=1)
        risk_text = "、".join(f"{name} {count} 条" for name, count in summary["risk"].items())
        doc.add_paragraph(f"本次共收录舆情 {summary['total']} 条，其中{risk_text}。")
        doc.add_heading("二、处理情况", level=1)
        doc.add_paragraph("、".join(f"{name} {count} 条" for name, count in summary["status_counts"].items()) + "。")
        doc.add_heading("三、舆情明细", level=1)
        for item in summary["items"]:
            doc.add_paragraph(f"[{item['risk_level']}｜{item['status']}] {item['content']}")
    path = Path(os.getenv("REPORT_OUTPUT_DIR", "report_output"))
    path.mkdir(parents=True, exist_ok=True)
    file_path = path / f"report_{report.id}.docx"
    doc.save(file_path)
    return FileResponse(file_path, filename=f"{report.name}.docx", media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.get("/api/users")
def list_users(
    request: Request, keyword: str = "", department: str = "", role: str = "",
    active: str = "", start: str = "", end: str = "", db: Session = Depends(get_db),
):
    require_admin(request)
    query = db.query(User)
    if keyword:
        query = query.filter((User.username.contains(keyword)) | (User.name.contains(keyword)))
    if department:
        query = query.filter(User.department == department)
    if role:
        query = query.filter(User.role == role)
    if active in ("true", "false"):
        query = query.filter(User.active == (active == "true"))
    if start:
        query = query.filter(User.created_at >= parse_time(start))
    if end:
        query = query.filter(User.created_at <= parse_time(end, end=True))
    return [public_user(user) for user in query.order_by(User.id.asc()).all()]


@app.post("/api/users")
def create_user(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    username = (payload.get("username") or "").strip()
    name = (payload.get("name") or "").strip()
    department = (payload.get("department") or "").strip()
    role_code = payload.get("role", "operator")
    password = str(payload.get("password") or "")
    if not username.isdigit() or len(username) != 11:
        raise HTTPException(400, "新增账号必须为 11 位数字手机号")
    if not validate_person_text(name, 8):
        raise HTTPException(400, "姓名最多 4 个汉字或 8 个字符")
    if department and sum(2 if "\u4e00" <= char <= "\u9fff" else 1 for char in department) > 40:
        raise HTTPException(400, "部门最多 20 个汉字或 40 个字符")
    role = db.query(Role).filter(Role.code == role_code).first()
    if not role:
        raise HTTPException(400, "请选择有效角色")
    if not validate_new_password(password):
        raise HTTPException(400, "初始密码须为 8–16 位，并同时包含大写字母、小写字母、数字和特殊符号")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(400, "账号已存在")
    user = User(username=username, name=name, department=department, role=role.code, password_hash=hash_password(password), must_change_password=True)
    db.add(user)
    log(db, "新增账号", username, role.name, request.state.user)
    db.commit()
    db.refresh(user)
    return public_user(user)


@app.put("/api/users/{user_id}/active")
def toggle_user(user_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "账号不存在")
    if user.id == request.state.user.id and not payload.get("active"):
        raise HTTPException(400, "不能停用当前登录账号")
    user.active = bool(payload.get("active"))
    if not user.active:
        db.query(AuthSession).filter(AuthSession.user_id == user.id).delete()
    log(db, "变更账号状态", user.username, "启用" if user.active else "停用", request.state.user)
    db.commit()
    return public_user(user)


@app.get("/api/logs")
def list_logs(request: Request, keyword: str = "", action: str = "", operator: str = "", start: str = "", end: str = "", db: Session = Depends(get_db)):
    require_permission(request, "p7")
    query = db.query(OperationLog, User).outerjoin(User, OperationLog.user_id == User.id)
    if action:
        query = query.filter(OperationLog.action == action)
    if operator:
        query = query.filter((User.username.contains(operator)) | (User.name.contains(operator)))
    if start:
        query = query.filter(OperationLog.created_at >= parse_time(start))
    if end:
        query = query.filter(OperationLog.created_at <= parse_time(end, end=True))
    results = []
    for log_item, user in query.order_by(OperationLog.id.desc()).limit(5000).all():
        target_id = None
        if log_item.target.startswith("舆情#"):
            candidate = log_item.target.removeprefix("舆情#")
            target_id = int(candidate) if candidate.isdigit() else None
        sentiment = db.get(Sentiment, target_id) if target_id else None
        target_text = log_item.target or "系统"
        if not sentiment and ("信息" in log_item.action or log_item.action == "来源信息删除"):
            source = db.query(SourceItem).filter(SourceItem.source_unique_id == log_item.target).first()
            sentiment = source.sentiment if source else None
        if sentiment:
            target_id = sentiment.id
            target_text = sentiment.source_item.content
        elif log_item.action == "更新重点关注":
            author = db.query(Author).filter(Author.external_id == log_item.target).first()
            target_text = f"作者：{author.nickname or author.external_id}（{author.external_id}）" if author else f"作者：{log_item.target}"
        elif "账号" in log_item.action or log_item.action in ("登录系统", "修改密码"):
            target_text = f"账号：{log_item.target}"
        elif "方案" in log_item.action:
            target_text = f"方案：{log_item.target}"
        elif "报告" in log_item.action:
            target_text = f"报告：{log_item.target}"
        operator_name = user.name if user else "系统"
        operator_account = user.username if user else ""
        if keyword and keyword.lower() not in " ".join([target_text, log_item.action, log_item.detail or "", operator_name, operator_account]).lower():
            continue
        results.append({
            "id": log_item.id, "action": log_item.action, "target": target_text,
            "target_sentiment_id": target_id, "detail": log_item.detail,
            "operator": operator_name, "operator_account": operator_account or None,
            "created_at": log_item.created_at.isoformat(),
        })
    return results[:500]


@app.get("/api/model-status")
def model_status(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    total = db.query(ModelCall).count()
    failed = db.query(ModelCall).filter(ModelCall.status == "failed").count()
    latest = db.query(ModelCall).order_by(ModelCall.id.desc()).first()
    return {
        "mode": "live" if model_service.live else "mock", "name": "ECHO 舆情研判模型",
        "prompt_version": model_service.prompt_version, "total_calls": total, "failed_calls": failed,
        "latest_status": latest.status if latest else None,
        "latest_latency_ms": latest.latency_ms if latest else None,
        "latest_call_at": latest.created_at.isoformat() if latest else None,
    }


def run_due_reports():
    """生成已到期的方案报告；固定窗口只生成一次，滚动窗口按频率生成。"""
    db = SessionLocal()
    created = []
    try:
        current = datetime.utcnow()
        frequency = {"每天": ("日报", timedelta(days=1)), "每周": ("周报", timedelta(days=7)), "每月": ("月报", timedelta(days=30))}
        for scheme in db.query(Scheme).filter(Scheme.enabled == True).all():
            if scheme.report_frequency not in frequency:
                continue
            report_type, interval = frequency[scheme.report_frequency]
            existing = db.query(Report).filter(Report.scheme_id == scheme.id, Report.report_type == report_type).order_by(Report.id.desc()).first()
            if scheme.report_window_start and scheme.report_window_end:
                window_start = parse_time(scheme.report_window_start)
                window_end = parse_time(scheme.report_window_end, end=True)
                if window_end > current:
                    continue
                if existing and existing.window_start == scheme.report_window_start and existing.window_end == scheme.report_window_end:
                    continue
            else:
                baseline = existing.created_at if existing else scheme.updated_at
                if baseline + interval > current:
                    continue
                window_start = baseline
                window_end = current
            try:
                report = build_analysis_report(
                    db, model_service, scheme.id,
                    window_start.strftime("%Y-%m-%d %H:%M:%S"),
                    window_end.strftime("%Y-%m-%d %H:%M:%S"), report_type,
                )
                created.append(report.id)
            except (ValueError, ModelServiceError):
                db.rollback()
                continue
        return created
    finally:
        db.close()


def report_scheduler_loop():
    while True:
        time.sleep(300)
        try:
            run_due_reports()
        except Exception:
            # 下一轮继续尝试；接口和前端不受后台报告任务影响。
            pass


PERMISSION_DEFINITIONS = {
    "p1": "舆情看板 / 列表查看",
    "p2": "舆情处置（生成策略 / 文案）",
    "p3": "归档与打标",
    "p4": "方案创建与启停",
    "p5": "报告查看与导出",
    "p6": "账号与权限管理",
    "p7": "操作日志全量查询",
}


def role_out(db, role):
    permissions = J(role.permissions_json, [])
    return {
        "id": role.id, "code": role.code, "name": role.name, "description": role.description,
        "builtin": role.builtin, "permissions": permissions, "permission_names": [PERMISSION_DEFINITIONS[p] for p in permissions],
        "account_count": db.query(User).filter(User.role == role.code).count(),
    }


def valid_permissions(payload):
    permissions = payload.get("permissions", [])
    if not isinstance(permissions, list) or any(p not in PERMISSION_DEFINITIONS for p in permissions):
        raise HTTPException(400, "权限项不正确")
    return sorted(set(permissions))


@app.get("/api/roles")
def list_roles(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    return {
        "permission_definitions": [{"code": code, "name": name} for code, name in PERMISSION_DEFINITIONS.items()],
        "items": [role_out(db, role) for role in db.query(Role).order_by(Role.id).all()],
    }


@app.post("/api/roles")
def create_role(payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "角色名称不能为空")
    if db.query(Role).filter(Role.name == name).first():
        raise HTTPException(400, "角色名称已存在")
    role = Role(
        code=f"custom_{time.time_ns()}", name=name,
        description=str(payload.get("description") or "").strip(),
        permissions_json=dumps(valid_permissions(payload)), builtin=False,
    )
    db.add(role)
    log(db, "新建角色", name, f"授权 {len(valid_permissions(payload))} 项", request.state.user)
    db.commit()
    db.refresh(role)
    return role_out(db, role)


@app.put("/api/roles/{role_id}")
def update_role(role_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    role = db.get(Role, role_id)
    if not role:
        raise HTTPException(404, "角色不存在")
    name = str(payload.get("name") or role.name).strip()
    if role.builtin and name != role.name:
        raise HTTPException(400, "内置角色不可重命名")
    duplicate = db.query(Role).filter(Role.name == name, Role.id != role.id).first()
    if duplicate:
        raise HTTPException(400, "角色名称已存在")
    role.name = name
    role.description = str(payload.get("description") or "").strip()
    role.permissions_json = dumps(valid_permissions(payload))
    log(db, "编辑角色", role.name, f"授权 {len(valid_permissions(payload))} 项", request.state.user)
    db.commit()
    return role_out(db, role)


@app.delete("/api/roles/{role_id}")
def delete_role(role_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    role = db.get(Role, role_id)
    if not role:
        raise HTTPException(404, "角色不存在")
    if role.builtin:
        raise HTTPException(400, "内置角色不可删除")
    if not payload.get("confirm"):
        raise HTTPException(400, "删除角色需要确认影响")
    affected = db.query(User).filter(User.role == role.code).all()
    for user in affected:
        user.role = ""
        db.query(AuthSession).filter(AuthSession.user_id == user.id).delete()
    log(db, "删除角色", role.name, f"关联账号 {len(affected)} 个，已等待重新分配", request.state.user)
    db.delete(role)
    db.commit()
    return {"ok": True, "affected_accounts": len(affected)}


@app.put("/api/users/{user_id}/role")
def assign_user_role(user_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    user = db.get(User, user_id)
    role = db.query(Role).filter(Role.code == payload.get("role")).first()
    if not user or not role:
        raise HTTPException(404, "账号或角色不存在")
    if user.id == request.state.user.id and role.code != user.role:
        raise HTTPException(400, "不能修改当前登录账号自身的角色")
    user.role = role.code
    db.query(AuthSession).filter(AuthSession.user_id == user.id).delete()
    log(db, "分配账号角色", user.username, role.name, request.state.user)
    db.commit()
    return public_user(user)


@app.put("/api/sentiments/{sentiment_id}/focus")
def toggle_sentiment_focus(sentiment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    sentiment = db.get(Sentiment, sentiment_id)
    if not sentiment:
        raise HTTPException(404, "舆情不存在")
    sentiment.focus_state = "focus" if payload.get("is_focus") else "hidden"
    log(db, "更新本条重点关注", f"舆情#{sentiment.id}", sentiment.focus_state, request.state.user)
    db.commit()
    return sentiment_out(sentiment, db)


@app.post("/api/sync/shark")
def sync_shark(request: Request, db: Session = Depends(get_db)):
    url = os.getenv("SHARK_PULL_URL", "").strip()
    run = SyncRun(channel="shark", status="同步中", started_at=datetime.utcnow())
    db.add(run)
    if not url:
        run.status = "未配置"
        run.message = "主动拉取接口尚未配置"
        run.finished_at = datetime.utcnow()
        db.commit()
        raise HTTPException(400, "主动拉取接口尚未配置，请由系统管理员补充鲨鱼增量拉取地址和鉴权参数")
    db.commit()
    db.refresh(run)
    try:
        method = os.getenv("SHARK_PULL_METHOD", "GET").upper()
        headers = {"Accept": "application/json"}
        pull_token = os.getenv("SHARK_PULL_TOKEN", "")
        if pull_token:
            headers["Authorization"] = f"Bearer {pull_token}"
        params = J(os.getenv("SHARK_PULL_PARAMS", "{}"), {})
        response = httpx.request(method, url, headers=headers, params=params, timeout=30)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, list):
            items = payload
        else:
            data = payload.get("data", payload)
            items = data.get("items") or data.get("list") or data.get("records") or []
        if not isinstance(items, list):
            raise ValueError("拉取结果未包含信息列表")
        matched = 0
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            item.setdefault("event_id", f"pull-{run.id}-{index}-{item.get('unique_id') or item.get('source_unique_id') or time.time_ns()}")
            result = ingest_shark(item, authorization=f"Bearer {os.getenv('SHARK_ACCESS_TOKEN', 'dev-shark-token')}", db=db)
            matched += int(result.get("matched_count", 0))
        run.status = "成功"
        run.received_count = len(items)
        run.matched_count = matched
        run.message = "同步完成" if items else "暂无新增信息"
        run.finished_at = datetime.utcnow()
        log(db, "手动同步鲨鱼信息", f"同步#{run.id}", run.message, request.state.user)
        db.commit()
        return {"id": run.id, "status": run.status, "received_count": run.received_count, "matched_count": run.matched_count, "message": run.message, "finished_at": run.finished_at.isoformat()}
    except Exception as exc:
        run.status = "失败"
        run.message = f"主动拉取失败：{type(exc).__name__}"
        run.finished_at = datetime.utcnow()
        db.commit()
        raise HTTPException(502, "主动拉取失败，请检查接口配置或对方服务状态") from exc


@app.put("/api/users/{user_id}")
def update_user(user_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "账号不存在")
    invalidate = False
    if "name" in payload:
        name = str(payload.get("name") or "").strip()
        if not validate_person_text(name, 8):
            raise HTTPException(400, "姓名最多 4 个汉字或 8 个字符")
        user.name = name
    if "department" in payload:
        department = str(payload.get("department") or "").strip()
        if department and sum(2 if "\u4e00" <= char <= "\u9fff" else 1 for char in department) > 40:
            raise HTTPException(400, "部门最多 20 个汉字或 40 个字符")
        user.department = department
    if "role" in payload:
        role = db.query(Role).filter(Role.code == payload.get("role")).first()
        if not role:
            raise HTTPException(400, "角色不存在")
        if user.id == request.state.user.id and role.code != user.role:
            raise HTTPException(400, "不能修改当前登录账号自身的角色")
        user.role = role.code
        invalidate = True
    if payload.get("password"):
        password = str(payload["password"])
        if not validate_new_password(password):
            raise HTTPException(400, "密码须为 8–16 位，并同时包含大写字母、小写字母、数字和特殊符号")
        user.password_hash = hash_password(password)
        invalidate = True
    if invalidate:
        db.query(AuthSession).filter(AuthSession.user_id == user.id).delete()
    log(db, "修改账号信息", user.username, "姓名/部门/角色/密码按提交项更新", request.state.user)
    db.commit()
    return public_user(user)


@app.get("/api/hotwords")
def hotwords(period: str = "hour", scheme_id: int | None = None, source_channel: str = "", risk_level: str = "", start: str = "", end: str = "", db: Session = Depends(get_db)):
    now_dt = datetime.utcnow()
    durations = {"hour": timedelta(days=1), "day": timedelta(days=30), "month": timedelta(days=365), "year": timedelta(days=365 * 5)}
    range_start = parse_time(start) or now_dt - durations.get(period, durations["hour"])
    range_end = parse_time(end, end=True) or now_dt
    query = db.query(SourceItem).filter(SourceItem.received_time >= range_start, SourceItem.received_time <= range_end)
    if scheme_id or risk_level:
        query = query.join(Sentiment)
    if scheme_id:
        query = query.filter(Sentiment.scheme_id == scheme_id)
    if source_channel:
        query = query.filter(SourceItem.source_channel == source_channel)
    if risk_level:
        query = query.filter(Sentiment.risk_level == risk_level)
    rows = query.all()
    keywords = sorted({keyword for scheme in db.query(Scheme).all() for keyword in J(scheme.keywords_json, [])})
    items = [{"word": word, "count": sum(word.lower() in item.content.lower() for item in rows)} for word in keywords]
    return {
        "period": period,
        "start": range_start.isoformat(), "end": range_end.isoformat(),
        "items": sorted(items, key=lambda item: item["count"], reverse=True)[:10],
    }
