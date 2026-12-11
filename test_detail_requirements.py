import os
from pathlib import Path

DB_PATH = Path("test_detail_requirements.db")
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
        "event_id": "detail-1", "unique_id": "detail-1",
        "content": "书店客服服务退款问题一直未处理", "author_id": "DETAIL-U1",
    }, headers=shark)
    assert ingest.status_code == 200, ingest.text
    sid = ingest.json()["sentiments"][0]["sentiment_id"]

    premature = client.post(f"/api/sentiments/{sid}/status", json={"status": "已处理"}, headers=auth)
    assert premature.status_code == 400
    reviewed = client.post(f"/api/sentiments/{sid}/risk", json={"risk_level": "严重负面"}, headers=auth)
    assert reviewed.status_code == 200
    assert reviewed.json()["ai_risk_level"]
    processing = client.post(f"/api/sentiments/{sid}/status", json={"status": "后续跟进"}, headers=auth)
    assert processing.status_code == 200
    tags = client.get("/api/tags", headers=auth).json()
    early_archive = client.post(f"/api/sentiments/{sid}/status", json={"status": "已归档", "tag_ids": [tags[0]["id"]]}, headers=auth)
    assert early_archive.status_code == 400
    assert client.post(f"/api/sentiments/{sid}/status", json={"status": "已处理"}, headers=auth).status_code == 200
    archived = client.post(f"/api/sentiments/{sid}/status", json={"status": "已归档", "tag_ids": [tags[0]["id"]]}, headers=auth)
    assert archived.status_code == 200

    second = client.post("/api/ingest/shark", json={
        "event_id": "detail-submit", "unique_id": "detail-submit",
        "content": "书店客服服务退款问题需要继续核实", "author_id": "DETAIL-U2",
    }, headers=shark)
    second_id = second.json()["sentiments"][0]["sentiment_id"]
    follow_up = client.post(f"/api/sentiments/{second_id}/submit", json={"status": "后续跟进", "risk_level": "严重负面"}, headers=auth)
    assert follow_up.status_code == 200, follow_up.text
    assert follow_up.json()["risk_reviewed"] is True
    assert follow_up.json()["status"] == "后续跟进"
    blocked_archive = client.post(f"/api/sentiments/{second_id}/status", json={"status": "已归档", "risk_level": "严重负面", "disposition_status": "后续跟进", "tag_ids": [tags[0]["id"]]}, headers=auth)
    assert blocked_archive.status_code == 400
    submitted = client.post(f"/api/sentiments/{second_id}/submit", json={"status": "已处理", "risk_level": "严重负面"}, headers=auth)
    assert submitted.status_code == 200
    archived_second = client.post(f"/api/sentiments/{second_id}/status", json={"status": "已归档", "risk_level": "严重负面", "disposition_status": "已处理", "tag_ids": [tags[0]["id"]]}, headers=auth)
    assert archived_second.status_code == 200, archived_second.text

    third = client.post("/api/ingest/shark", json={
        "event_id": "detail-pending-archive", "unique_id": "detail-pending-archive",
        "content": "书店客服服务退款问题已回复但尚未归档", "author_id": "DETAIL-U3",
    }, headers=shark)
    third_id = third.json()["sentiments"][0]["sentiment_id"]
    submitted_third = client.post(f"/api/sentiments/{third_id}/submit", json={"status": "已处理", "risk_level": "严重负面"}, headers=auth)
    assert submitted_third.status_code == 200
    assert submitted_third.json()["disposition_by"] == "admin"
    assert submitted_third.json()["disposition_by_name"] == "系统管理员"
    assert submitted_third.json()["disposition_at"]
    operation_second = submitted_third.json()["disposition_at"].replace("T", " ")[:19]
    operation_filtered = client.get(f"/api/sentiments?status=已处理&sort=disposition&operation_start={operation_second}&operation_end={operation_second}", headers=auth)
    assert operation_filtered.status_code == 200, operation_filtered.text
    assert third_id in [item["sentiment_id"] for item in operation_filtered.json()]
    disposition_times = [item["disposition_at"] for item in operation_filtered.json()]
    assert disposition_times == sorted(disposition_times, reverse=True)
    pending_archive = client.get("/api/sentiments?status=已处理", headers=auth).json()
    assert pending_archive and all(item["status"] == "已处理" for item in pending_archive)
    all_rows = client.get("/api/sentiments", headers=auth).json()
    sentiment_ids = [item["sentiment_id"] for item in all_rows]
    assert len(sentiment_ids) == len(set(sentiment_ids))
    received_times = [item["created_at"] for item in all_rows]
    assert received_times == sorted(received_times, reverse=True)
    completed = client.get("/api/sentiments?status_group=completed", headers=auth).json()
    assert completed and all(item["status"] in ("已处理", "已归档") for item in completed)
    hot_hour = client.get("/api/hotwords?period=hour", headers=auth)
    hot_year = client.get("/api/hotwords?period=year", headers=auth)
    assert hot_hour.status_code == hot_year.status_code == 200
    year_dashboard = client.get("/api/dashboard?granularity=year", headers=auth)
    assert year_dashboard.status_code == 200
    assert all(item["label"].endswith("年") for item in year_dashboard.json()["trend"])
    assert all(item["status"] in ("待处理", "后续跟进") for item in year_dashboard.json()["recent"])

    logs = client.get("/api/logs?action=人工复核风险等级&operator=系统管理员", headers=auth)
    assert logs.status_code == 200, logs.text
    assert any(item["target_sentiment_id"] == sid and item["operator_account"] == "admin" for item in logs.json())

    role = client.post("/api/roles", json={"name": "细节验收角色", "description": "测试", "permissions": ["p1"]}, headers=auth).json()
    phone = "13800000001"
    invalid_name = client.post("/api/users", json={"username": phone, "name": "五个汉字名", "department": "运营中心", "role": role["code"], "password": "Aa1!test"}, headers=auth)
    assert invalid_name.status_code == 400
    weak_password = client.post("/api/users", json={"username": phone, "name": "测试", "department": "运营中心", "role": role["code"], "password": "Aa1!tes"}, headers=auth)
    assert weak_password.status_code == 400
    created = client.post("/api/users", json={"username": phone, "name": "测试", "department": "运营中心", "role": role["code"], "password": "Aa1!test"}, headers=auth)
    assert created.status_code == 200, created.text
    uid = created.json()["id"]
    updated = client.put(f"/api/users/{uid}", json={"name": "新姓名", "department": "品牌公关部", "role": "operator", "password": "Bb2@demo"}, headers=auth)
    assert updated.status_code == 200, updated.text
    assert updated.json()["department"] == "品牌公关部"
    assert client.post("/api/auth/login", json={"username": phone, "password": "Aa1!test"}).status_code == 401
    changed_login = client.post("/api/auth/login", json={"username": phone, "password": "Bb2@demo"})
    assert changed_login.status_code == 200
    old_session_token = changed_login.json()["access_token"]
    changed = client.post("/api/auth/change-password", json={"old_password": "Bb2@demo", "new_password": "Cc3#demo", "confirm": "Cc3#demo"}, headers={"Authorization": f"Bearer {old_session_token}"})
    assert changed.status_code == 200, changed.text
    new_session_token = changed.json()["access_token"]
    assert client.post("/api/auth/login", json={"username": phone, "password": "Bb2@demo"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": phone, "password": "Cc3#demo"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_session_token}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_session_token}"}).status_code == 200
    switched = client.put(f"/api/users/{uid}/active", json={"active": False}, headers=auth)
    assert switched.status_code == 200
    assert client.post("/api/auth/login", json={"username": phone, "password": "Cc3#demo"}).status_code == 401

engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("DETAIL_REQUIREMENTS=PASS")
