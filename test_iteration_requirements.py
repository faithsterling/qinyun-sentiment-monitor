import os
from pathlib import Path

DB_PATH = Path("test_iteration_requirements.db")
DB_PATH.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", f"sqlite:///./{DB_PATH}")

from fastapi.testclient import TestClient
from backend.app.db import engine
from backend.app.main import app

with TestClient(app) as client:
    token = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"}).json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    shark = {"Authorization": "Bearer dev-shark-token"}

    initial_users = client.get("/api/users", headers=auth)
    assert initial_users.status_code == 200
    assert all(item.get("created_at") for item in initial_users.json())

    role = client.post("/api/roles", json={"name": "筛选测试角色", "permissions": ["p1"]}, headers=auth).json()
    created = client.post("/api/users", json={
        "username": "13800000002", "name": "筛选甲", "department": "品牌公关部",
        "role": role["code"], "password": "Aa1!test",
    }, headers=auth)
    assert created.status_code == 200, created.text
    user = created.json()
    assert user["created_at"]

    by_account = client.get("/api/users?keyword=00000002", headers=auth).json()
    by_name = client.get("/api/users?keyword=筛选甲", headers=auth).json()
    by_department = client.get("/api/users?department=品牌公关部", headers=auth).json()
    by_role = client.get(f"/api/users?role={role['code']}", headers=auth).json()
    created_second = user["created_at"].replace("T", " ")[:19]
    by_created = client.get(f"/api/users?start={created_second}&end={created_second}", headers=auth).json()
    assert [item["id"] for item in by_account] == [user["id"]]
    assert [item["id"] for item in by_name] == [user["id"]]
    assert [item["id"] for item in by_department] == [user["id"]]
    assert [item["id"] for item in by_role] == [user["id"]]
    assert user["id"] in [item["id"] for item in by_created]
    assert client.get("/api/users?start=2099-01-01 00:00:00", headers=auth).json() == []

    ingest = client.post("/api/ingest/shark", json={
        "event_id": "iteration-1", "unique_id": "iteration-1",
        "content": "书店客服服务退款问题一直未处理", "author_id": "ITER-U1", "nickname": "迭代用户",
    }, headers=shark)
    assert ingest.status_code == 200, ingest.text
    sentiment = ingest.json()["sentiments"][0]
    sid = sentiment["sentiment_id"]
    reviewed = client.post(f"/api/sentiments/{sid}/risk", json={"risk_level": "严重负面"}, headers=auth)
    assert reviewed.status_code == 200

    logs = client.get("/api/logs?keyword=书店客服服务退款", headers=auth)
    assert logs.status_code == 200, logs.text
    matching = [item for item in logs.json() if item["target_sentiment_id"] == sid]
    assert matching
    assert all("书店客服服务退款" in item["target"] for item in matching)
    assert all("舆情#" not in item["target"] for item in matching)

    author_id = reviewed.json()["author"]["id"]
    focused = client.put(f"/api/authors/{author_id}/focus", json={"is_focus": True}, headers=auth)
    assert focused.status_code == 200
    author_logs = client.get("/api/logs?action=更新重点关注", headers=auth).json()
    assert any(item["target"].startswith("作者：迭代用户") for item in author_logs)

    switched = client.put(f"/api/users/{user['id']}/active", json={"active": False}, headers=auth)
    assert switched.status_code == 200
    inactive = client.get("/api/users?active=false", headers=auth).json()
    assert user["id"] in [item["id"] for item in inactive]
    assert user["id"] not in [item["id"] for item in client.get("/api/users?active=true", headers=auth).json()]

    new_tag = client.post("/api/tags", json={"name": "迭代自定义标签"}, headers=auth)
    assert new_tag.status_code == 200
    assert new_tag.json()["builtin"] is False
    new_level = client.post("/api/risk-levels", json={"name": "迭代关注", "description": "仅用于新增等级回归", "color": "purple"}, headers=auth)
    assert new_level.status_code == 200, new_level.text
    assert any(item["name"] == "迭代关注" for item in client.get("/api/risk-levels", headers=auth).json())
    assert client.delete(f"/api/risk-levels/{new_level.json()['id']}", headers=auth).status_code == 200

    dashboard = client.get("/api/dashboard?range=7d", headers=auth).json()
    assert set(dashboard["comparison"]) == set(dashboard["risk"])
    for period, minimum in [("24h", 24), ("7d", 7), ("month", 1), ("year", 1)]:
        trend = client.get(f"/api/trend?range={period}", headers=auth)
        assert trend.status_code == 200, trend.text
        result = trend.json()
        assert len(result["trend"]) >= minimum
        assert all("value" in point and "sensitive" in point for point in result["trend"])
        assert result["insight"]

engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("ITERATION_REQUIREMENTS=PASS")
