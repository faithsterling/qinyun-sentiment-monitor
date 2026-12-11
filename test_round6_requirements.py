import io
import os
from pathlib import Path

from openpyxl import load_workbook

DB_PATH = Path("test_round6_requirements.db")
DB_PATH.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", f"sqlite:///./{DB_PATH}")

from fastapi.testclient import TestClient
from backend.app.db import SessionLocal, engine
from backend.app.main import app
from backend.app.models import Report

with TestClient(app) as client:
    token = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"}).json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}

    invalid_color = client.post("/api/risk-levels", json={"name": "无效色值", "description": "测试", "color": "other", "color_value": "purple"}, headers=auth)
    assert invalid_color.status_code == 400

    created_level = client.post("/api/risk-levels", json={"name": "回归自定义等级", "description": "验证自定义颜色", "color": "other", "color_value": "#a1b2c3"}, headers=auth)
    assert created_level.status_code == 200, created_level.text
    assert created_level.json()["color"] == "other"
    assert created_level.json()["color_value"] == "#A1B2C3"
    level_id = created_level.json()["id"]
    levels = client.get("/api/risk-levels", headers=auth).json()
    assert next(item for item in levels if item["id"] == level_id)["color_value"] == "#A1B2C3"

    updated_level = client.put(f"/api/risk-levels/{level_id}", json={"name": "回归自定义等级", "description": "验证自定义颜色", "color": "purple", "confirm": True}, headers=auth)
    assert updated_level.status_code == 200, updated_level.text
    updated = next(item for item in updated_level.json()["levels"] if item["id"] == level_id)
    assert updated["color"] == "purple" and updated["color_value"] is None
    assert client.delete(f"/api/risk-levels/{level_id}", headers=auth).status_code == 200

    created_tag = client.post("/api/tags", json={"name": "回归业务标签", "remark": "用于验证备注保存"}, headers=auth)
    assert created_tag.status_code == 200, created_tag.text
    tag_id = created_tag.json()["id"]
    assert created_tag.json()["remark"] == "用于验证备注保存"
    renamed_tag = client.put(f"/api/tags/{tag_id}", json={"name": "回归业务标签新名称"}, headers=auth)
    assert renamed_tag.status_code == 200
    assert renamed_tag.json()["remark"] == "用于验证备注保存"
    tags = client.get("/api/tags", headers=auth).json()
    assert any(item["id"] == tag_id and item["remark"] == "用于验证备注保存" for item in tags)
    assert client.delete(f"/api/tags/{tag_id}", headers=auth).status_code == 200

    db = SessionLocal()
    report = Report(name="回归专项临时报告", report_type="临时报告", scheme_id=None, window_start="2026-12-01 00:00:00", window_end="2026-12-01 23:59:59", content_json="{}")
    db.add(report)
    db.commit()
    report_id = report.id
    db.close()

    filtered = client.get("/api/reports?keyword=回归专项", headers=auth)
    assert filtered.status_code == 200, filtered.text
    assert [item["id"] for item in filtered.json()] == [report_id]
    exported = client.get("/api/reports/export?keyword=回归专项", headers=auth)
    assert exported.status_code == 200, exported.text
    workbook = load_workbook(io.BytesIO(exported.content))
    sheet = workbook.active
    assert sheet.max_row == 2
    assert sheet.cell(2, 2).value == "回归专项临时报告"
    assert sheet.cell(2, 3).value == "临时报告"

    db = SessionLocal()
    db.delete(db.get(Report, report_id))
    db.commit()
    db.close()

engine.dispose()
DB_PATH.unlink(missing_ok=True)
print("ROUND6_REQUIREMENTS=PASS")
