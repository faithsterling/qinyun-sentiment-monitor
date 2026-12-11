import os
from pathlib import Path

DB_PATH = Path("test_failure_paths.db")
DB_PATH.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", f"sqlite:///./{DB_PATH}")

from fastapi.testclient import TestClient
from backend.app.db import engine
from backend.app.main import app, model_service
from backend.app.model_service import ModelServiceError

with TestClient(app) as client:
    login = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"})
    token = login.json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    shark = {"Authorization": "Bearer dev-shark-token"}
    original_judge = model_service.judge

    model_service.judge = lambda text, levels: {"is_sentiment": False, "risk_level": "一般吐槽", "risk_reason": "普通资讯，不属于舆情"}
    ordinary = client.post("/api/ingest/shark", json={"event_id": "ordinary-1", "unique_id": "ordinary-1", "content": "书店客服发布退款规则和客服服务时间说明"}, headers=shark)
    assert ordinary.status_code == 200, ordinary.text
    ordinary_id = ordinary.json()["sentiments"][0]["sentiment_id"]
    assert all(item["sentiment_id"] != ordinary_id for item in client.get("/api/sentiments", headers=auth).json())
    assert all(item["sentiment_id"] != ordinary_id for item in client.get("/api/dashboard", headers=auth).json()["recent"])

    def fail_judge(text, levels):
        raise ModelServiceError("模拟模型不可用")

    model_service.judge = fail_judge
    failed = client.post("/api/ingest/shark", json={"event_id": "failure-1", "unique_id": "failure-1", "content": "书店客服服务退款问题一直未处理"}, headers=shark)
    assert failed.status_code == 502, failed.text
    assert all(item["source_unique_id"] != "failure-1" for item in client.get("/api/sentiments", headers=auth).json())

    model_service.judge = original_judge
    retry = client.post("/api/ingest/shark", json={"event_id": "failure-1", "unique_id": "failure-1", "content": "书店客服服务退款问题一直未处理"}, headers=shark)
    assert retry.status_code == 200, retry.text
    assert retry.json()["matched_count"] == 1
    assert retry.json()["sentiments"][0]["is_sentiment"] is True

model_service.judge = original_judge
engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("FAILURE_PATHS=PASS")
