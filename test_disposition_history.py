import os
from pathlib import Path

DB_PATH = Path("test_disposition_history.db")
DB_PATH.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", f"sqlite:///./{DB_PATH}")

from fastapi.testclient import TestClient
from backend.app.db import engine
from backend.app.main import app

with TestClient(app) as client:
    token = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"}).json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    shark = {"Authorization": "Bearer dev-shark-token"}

    ingest = client.post("/api/ingest/shark", json={
        "event_id": "history-1", "unique_id": "history-1",
        "content": "书店客服服务退款问题一直未处理", "author_id": "HISTORY-U1",
    }, headers=shark)
    assert ingest.status_code == 200, ingest.text
    sid = ingest.json()["sentiments"][0]["sentiment_id"]
    ai_level = ingest.json()["sentiments"][0]["ai_risk_level"]

    assert client.get(f"/api/sentiments/{sid}/disposition-history", headers=auth).json() == []

    follow_up = client.post(f"/api/sentiments/{sid}/submit", json={"status": "后续跟进", "risk_level": "严重负面", "note": "首次跟进"}, headers=auth)
    assert follow_up.status_code == 200, follow_up.text
    latest = client.get(f"/api/sentiments/{sid}/disposition-history?limit=1", headers=auth).json()
    assert len(latest) == 1
    assert latest[0]["status"] == "后续跟进"
    assert latest[0]["ai_risk_level"] == ai_level
    assert latest[0]["new_risk_level"] == "严重负面"
    assert latest[0]["operator_username"] == "admin"
    assert latest[0]["operator_name"] == "系统管理员"
    assert latest[0]["note"] == "首次跟进"

    processed = client.post(f"/api/sentiments/{sid}/submit", json={"status": "已处理", "risk_level": "一般吐槽", "note": "第二次处理"}, headers=auth)
    assert processed.status_code == 200, processed.text
    latest = client.get(f"/api/sentiments/{sid}/disposition-history?limit=1", headers=auth).json()
    assert len(latest) == 1 and latest[0]["status"] == "已处理"
    assert latest[0]["new_risk_level"] == "一般吐槽"
    assert len(client.get(f"/api/sentiments/{sid}/disposition-history", headers=auth).json()) == 2

    tags = client.get("/api/tags", headers=auth).json()
    archived = client.post(f"/api/sentiments/{sid}/status", json={"status": "已归档", "tag_ids": [tags[0]["id"]], "note": "归档留痕"}, headers=auth)
    assert archived.status_code == 200, archived.text
    latest = client.get(f"/api/sentiments/{sid}/disposition-history?limit=1", headers=auth).json()
    assert latest[0]["status"] == "已归档" and latest[0]["note"] == "归档留痕"
    assert len(client.get(f"/api/sentiments/{sid}/disposition-history", headers=auth).json()) == 3

    second = client.post("/api/ingest/shark", json={
        "event_id": "history-2", "unique_id": "history-2",
        "content": "书店客服服务退款问题需要再次核实", "author_id": "HISTORY-U2",
    }, headers=shark)
    second_id = second.json()["sentiments"][0]["sentiment_id"]
    ignored = client.post(f"/api/sentiments/{second_id}/submit", json={"status": "已忽略", "risk_level": "一般吐槽", "confirm": True}, headers=auth)
    assert ignored.status_code == 200, ignored.text
    restored = client.post(f"/api/sentiments/{second_id}/status", json={"status": "待处理"}, headers=auth)
    assert restored.status_code == 200, restored.text
    records = client.get(f"/api/sentiments/{second_id}/disposition-history", headers=auth).json()
    assert len(records) == 2
    assert records[0]["status"] == "待处理" and records[1]["status"] == "已忽略"

engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("DISPOSITION_HISTORY=PASS")
