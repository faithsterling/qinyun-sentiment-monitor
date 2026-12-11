import os
import time
from pathlib import Path

DB_PATH = Path("test_e2e_api.db")
DB_PATH.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", f"sqlite:///./{DB_PATH}")

from fastapi.testclient import TestClient
from backend.app.db import engine
from backend.app.main import app

RUN_ID = int(time.time())
SHARK_HEADERS = {"Authorization": "Bearer dev-shark-token", "Content-Type": "application/json"}
GRAVITY_HEADERS = {"Authorization": "Bearer dev-gravity-token", "Content-Type": "application/json"}

with TestClient(app) as client:
    bad_login = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad_login.status_code == 401
    login = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    assert client.get("/api/auth/me").json()["role"] == "superadmin"

    operator_login = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@12345"})
    operator_token = operator_login.json()["access_token"]
    forbidden = client.get("/api/users", headers={"Authorization": f"Bearer {operator_token}"})
    assert forbidden.status_code == 403

    bad = client.post("/api/ingest/shark", json={"unique_id": "bad_001", "content": "书店 服务 退款 客服"}, headers={"Authorization": "Bearer wrong"})
    assert bad.status_code == 401, bad.text

    missing = client.post("/api/ingest/shark", json={"unique_id": f"missing_{RUN_ID}", "content": "只有书店两个字", "author_id": "U1002"}, headers=SHARK_HEADERS)
    assert missing.status_code == 200
    assert missing.json()["matched_count"] == 0

    payload = {
        "event_id": f"evt-shark-{RUN_ID}",
        "unique_id": f"shark_{RUN_ID}",
        "content": "书店的客服一直不回复，申请退款也没有入口，服务态度差",
        "author_id": "U1001",
        "nickname": "书虫小满",
        "publish_time": "2026-12-09 16:00:00",
    }
    response = client.post("/api/v1/ingest/shark", json={"event_id": payload["event_id"], "event_type": "create", "payload": payload}, headers=SHARK_HEADERS)
    print("ingest", response.status_code, response.text[:700])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["matched_count"] == 1
    sentiment = data["sentiments"][0]
    assert sentiment["is_sentiment"] is True
    assert sentiment["advices"] == []
    assert sentiment["raw_payload"]["payload"]["unique_id"] == payload["unique_id"]
    sid = sentiment["sentiment_id"]

    duplicate = client.post("/api/v1/ingest/shark", json={"event_id": payload["event_id"], "payload": payload}, headers=SHARK_HEADERS)
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert client.get(f"/api/sentiments/{sid}").json()["risk_reason"] == sentiment["risk_reason"]

    advice = client.post(f"/api/sentiments/{sid}/advice", json={})
    print("advice", advice.status_code, advice.text[:500])
    assert advice.status_code == 200, advice.text
    assert 2 <= len(advice.json()["advices"]) <= 3

    premature = client.post(f"/api/sentiments/{sid}/status", json={"status": "已处理"})
    assert premature.status_code == 400
    reviewed = client.post(f"/api/sentiments/{sid}/risk", json={"risk_level": sentiment["risk_level"]})
    assert reviewed.status_code == 200
    assert reviewed.json()["risk_reviewed"] is True
    assert reviewed.json()["ai_risk_level"] == sentiment["risk_level"]
    processed = client.post(f"/api/sentiments/{sid}/status", json={"status": "已处理"})
    assert processed.status_code == 200

    tags = client.get("/api/tags").json()
    archive = client.post(f"/api/sentiments/{sid}/status", json={"status": "已归档", "tag_ids": [tags[0]["id"]], "note": "自动化回归归档"})
    print("archive", archive.status_code, archive.text[:300])
    assert archive.status_code == 200
    assert archive.json()["status"] == "已归档"
    assert archive.json()["tag_names"] == [tags[0]["name"]]
    assert archive.json()["risk_reason"] == sentiment["risk_reason"]

    author_id = archive.json()['author']['id']
    focus = client.put(f"/api/authors/{author_id}/focus", json={"is_focus": True})
    assert focus.status_code == 200
    assert focus.json()["is_focus"] is True
    assert len(client.get(f"/api/authors/{author_id}/sentiments").json()) >= 1

    item_focus = client.put(f"/api/sentiments/{sid}/focus", json={"is_focus": True})
    assert item_focus.status_code == 200
    assert item_focus.json()["focus_state"] == "focus"
    assert item_focus.json()["is_focus"] is True
    client.put(f"/api/authors/{author_id}/focus", json={"is_focus": False})
    assert client.get(f"/api/sentiments/{sid}").json()["is_focus"] is True
    item_hidden = client.put(f"/api/sentiments/{sid}/focus", json={"is_focus": False})
    assert item_hidden.json()["focus_state"] == "hidden"
    client.put(f"/api/authors/{author_id}/focus", json={"is_focus": True})
    assert client.get(f"/api/sentiments/{sid}").json()["is_focus"] is False

    gravity_payload = {
        "unique_id": f"douyin_{RUN_ID}", "platform": "douyin", "post_id": "D9001",
        "scheme_id": client.get("/api/schemes").json()[0]["id"],
        "content": "外部平台返回的舆情信息，进入统一人工处置流程",
        "post_publish_time": "2026-12-09 16:05:00", "is_original": 2,
        "platform_name": "抖音", "post_category": 1, "feature": {"sensitive": "2"},
        "user_info": {"user_id": "G1001", "nickname": "外部用户"},
    }
    gravity = client.post("/api/ingest/gravity", json=gravity_payload, headers=GRAVITY_HEADERS)
    print("gravity", gravity.status_code, gravity.text[:500])
    assert gravity.status_code == 200
    assert gravity.json()["sentiments"][0]["is_sentiment"] is True
    assert gravity.json()["sentiments"][0]["advices"] == []
    assert gravity.json()["sentiments"][0]["scheme_id"] == gravity_payload["scheme_id"]
    assert gravity.json()["sentiments"][0]["scheme_name"] == "日常品牌巡检"

    historical_before = client.get(f"/api/sentiments/{sid}").json()
    levels = client.get("/api/risk-levels").json()
    mild = next(x for x in levels if x["name"] == "一般吐槽")
    unconfirmed = client.put(f"/api/risk-levels/{mild['id']}", json={"description": "未确认修改不应保存"})
    assert unconfirmed.status_code == 400
    assert client.get("/api/risk-levels").json() == levels

    update = client.put(f"/api/risk-levels/{mild['id']}", json={"description": f"个人体验、功能建议和轻度不满，不包含明确用户权益受损。验证批次：{RUN_ID}", "confirm": True})
    assert update.status_code == 200
    assert update.json()["version"] == mild["version"] + 1

    historical_after = client.get(f"/api/sentiments/{sid}").json()
    assert historical_after["risk_version"] == historical_before["risk_version"]
    assert historical_after["risk_reason"] == historical_before["risk_reason"]
    assert historical_after["risk_level"] == historical_before["risk_level"]

    future_payload = dict(payload, event_id=f"evt-shark-future-{RUN_ID}", unique_id=f"shark_future_{RUN_ID}")
    future = client.post("/api/ingest/shark", json=future_payload, headers=SHARK_HEADERS)
    assert future.status_code == 200, future.text
    future_sentiment = future.json()["sentiments"][0]
    latest_levels = client.get("/api/risk-levels").json()
    assert future_sentiment["risk_version"] == max(x["version"] for x in latest_levels)
    assert future_sentiment["risk_version"] > historical_before["risk_version"]

    notifications = client.get("/api/notifications").json()
    assert notifications["unread"] >= 1
    assert client.post("/api/notifications/read-all", json={}).status_code == 200

    report = client.post("/api/reports", json={"name": f"回归报告{RUN_ID}", "report_type": "临时报告", "window_start": "2020-01-01 00:00:00", "window_end": "2099-01-01 00:00:00"})
    assert report.status_code == 200
    preview = client.get(f"/api/reports/{report.json()['id']}")
    assert preview.status_code == 200
    assert preview.json()["total"] >= 2
    assert len(preview.json()["chapters"]) == 6
    assert preview.json()["facts"]["representatives"]
    word = client.get(f"/api/reports/{report.json()['id']}/download")
    assert word.status_code == 200
    assert word.content.startswith(b"PK")

    export = client.get("/api/sentiments/export")
    assert export.status_code == 200
    assert export.content.startswith(b"PK")
    assert export.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    archived_rows = client.get("/api/sentiments?status=已归档").json()
    assert all(item["status"] == "已归档" for item in archived_rows)
    comment_rows = client.get("/api/sentiments?content_type=comment").json()
    assert all(item["content_type"] == "comment" for item in comment_rows)

    role = client.post("/api/roles", json={"name": f"验收角色{RUN_ID}", "description": "只读角色", "permissions": ["p1", "p5"]})
    assert role.status_code == 200, role.text
    role_id = role.json()["id"]
    role_code = role.json()["code"]
    invalid_user = client.post("/api/users", json={"username": "operator02", "name": "测试", "department": "运营中心", "role": role_code, "password": "Aa1!test"})
    assert invalid_user.status_code == 400
    phone = f"139{RUN_ID % 100000000:08d}"
    new_user = client.post("/api/users", json={"username": phone, "name": "测试", "department": "运营中心", "role": role_code, "password": "Aa1!test"})
    assert new_user.status_code == 200, new_user.text
    assert new_user.json()["department"] == "运营中心"
    user_login = client.post("/api/auth/login", json={"username": phone, "password": "Aa1!test"})
    assert user_login.status_code == 200
    user_token = user_login.json()["access_token"]
    assert client.get("/api/schemes", headers={"Authorization": f"Bearer {user_token}"}).status_code == 200
    assert client.post("/api/schemes", json={"name": "越权方案", "keywords": ["测试"]}, headers={"Authorization": f"Bearer {user_token}"}).status_code == 403
    assert client.post("/api/sync/shark", json={}).status_code == 400
    deleted = client.request("DELETE", f"/api/roles/{role_id}", json={"confirm": True})
    assert deleted.status_code == 200
    assert client.get("/api/dashboard", headers={"Authorization": f"Bearer {user_token}"}).status_code in (401, 403)

    dashboard_24h = client.get("/api/dashboard?range=24h")
    assert dashboard_24h.status_code == 200
    assert len(dashboard_24h.json()["trend"]) == 24

    dashboard = client.get("/api/dashboard?range=30d")
    assert dashboard.status_code == 200
    assert 30 <= len(dashboard.json()["trend"]) <= 31
    print("dashboard", dashboard.json()["total"], dashboard.json()["risk"])

engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("E2E_CORE_FLOW=PASS")
