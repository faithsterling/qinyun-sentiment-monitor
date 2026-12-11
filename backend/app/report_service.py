"""舆情分析报告的数据聚合与生成。

只依据统计窗口内的真实舆情、标签、来源和代表性原文计算事实，
再交由模型组织章节；无数据时拒绝生成，未提供的信息不作推测。
"""

import json
from collections import Counter
from datetime import datetime

from .model_service import ModelServiceError
from .models import Report, RiskLevel, Scheme, Sentiment


def parse_window(value, end=False):
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"时间格式不正确：{value}")


def report_rows(db, scheme_id, start, end):
    query = db.query(Sentiment).filter(
        Sentiment.is_sentiment == True,
        Sentiment.created_at >= start,
        Sentiment.created_at <= end,
    )
    if scheme_id:
        query = query.filter(Sentiment.scheme_id == scheme_id)
    return query.order_by(Sentiment.created_at).all()


def compute_facts(db, scheme_id, start, end, previous_start=None, previous_end=None):
    rows = report_rows(db, scheme_id, start, end)
    scheme = db.get(Scheme, scheme_id) if scheme_id else None
    level_configs = {level.name: level for level in db.query(RiskLevel).all()}
    risk = {level.name: 0 for level in level_configs.values()}
    for item in rows:
        risk[item.risk_level] = risk.get(item.risk_level, 0) + 1
    statuses = Counter(item.status for item in rows)
    channels = Counter(item.source_item.source_channel for item in rows)
    content_types = Counter(item.source_item.content_type for item in rows)
    tags = Counter(tag.tag.name if tag.tag else "未分类" for item in rows for tag in item.tags)
    daily = Counter(item.created_at.strftime("%Y-%m-%d") for item in rows)
    keywords = sorted({keyword for item in db.query(Scheme).all() for keyword in json.loads(item.keywords_json)})
    hotwords = [{"word": word, "count": sum(word.lower() in item.source_item.content.lower() for item in rows)} for word in keywords]
    priority = {"重大危机": 0, "严重负面": 1, "一般吐槽": 2}
    representatives = sorted(rows, key=lambda item: (priority.get(item.risk_level, 9), -item.created_at.timestamp()))[:12]
    previous_total = None
    if previous_start and previous_end:
        previous_total = len(report_rows(db, scheme_id, previous_start, previous_end))
    total = len(rows)
    comparison = None
    if previous_total is not None:
        comparison = {
            "previous_total": previous_total,
            "delta": total - previous_total,
            "percentage": round((total - previous_total) / previous_total * 100, 2) if previous_total else None,
        }
    facts = {
        "scheme_name": scheme.name if scheme else "全部方案",
        "window_start": start.strftime("%Y-%m-%d %H:%M:%S"),
        "window_end": end.strftime("%Y-%m-%d %H:%M:%S"),
        "total": total,
        "risk": risk,
        "status_counts": dict(statuses),
        "channels": dict(channels),
        "content_types": dict(content_types),
        "business_tags": dict(tags),
        "trend": [{"date": date, "count": count} for date, count in sorted(daily.items())],
        "hotwords": sorted(hotwords, key=lambda item: item["count"], reverse=True)[:10],
        "comparison": comparison,
        "representatives": [
            {
                "sentiment_id": item.id,
                "content": item.source_item.content,
                "risk_level": item.risk_level,
                "risk_color": level_configs[item.risk_level].color if item.risk_level in level_configs else None,
                "risk_color_value": level_configs[item.risk_level].color_value if item.risk_level in level_configs else None,
                "status": item.status,
                "source_channel": item.source_item.source_channel,
                "author": item.source_item.author.nickname if item.source_item.author else None,
                "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
            for item in representatives
        ],
    }
    return rows, facts


def generate_report(db, model_service, scheme_id, window_start, window_end, report_type, name=None):
    start = parse_window(window_start)
    end = parse_window(window_end)
    if start >= end:
        raise ValueError("统计开始时间必须早于结束时间")
    duration = end - start
    rows, facts = compute_facts(db, scheme_id, start, end, start - duration, start)
    if not rows:
        raise ValueError("当前统计窗口暂无舆情数据，不生成分析报告")
    analysis = model_service.analyze(facts)
    scheme = db.get(Scheme, scheme_id) if scheme_id else None
    report = Report(
        name=name or f"{scheme.name if scheme else '全部方案'}{report_type}（{end.strftime('%Y-%m-%d')}）",
        report_type=report_type,
        scheme_id=scheme_id,
        window_start=start.strftime("%Y-%m-%d %H:%M:%S"),
        window_end=end.strftime("%Y-%m-%d %H:%M:%S"),
        content_json=json.dumps({
            "facts": facts,
            "chapters": analysis["chapters"],
            "evidence_sentiment_ids": [item.id for item in rows],
            "generated_at": datetime.utcnow().isoformat(),
        }, ensure_ascii=False),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


class ReportGenerationError(ModelServiceError):
    pass
