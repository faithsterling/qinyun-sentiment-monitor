"""ECHO 舆情研判模型服务。

鲨鱼原始信息先进行广告、营销导流及灌水内容预处理，再判断舆情与
风险等级；建议和分析报告按需生成。真实模型异常时明确报错，禁止
静默以模拟结果冒充真实处理结果。
"""

import json
import os
import re
import time

import httpx


class ModelServiceError(RuntimeError):
    """真实模型已启用但调用或结果校验失败，禁止回退为模拟结果。"""


class DoubaoService:
    def __init__(self):
        self.api_key = os.getenv("DOUBAO_API_KEY", "")
        self.model_id = os.getenv("DOUBAO_MODEL_ID", "")
        self.endpoint = os.getenv("DOUBAO_ENDPOINT", "https://ark.cn-beijing.volces.com/api/v3/chat/completions")
        self.prompt_version = os.getenv("MODEL_PROMPT_VERSION", "echo-preprocess-v2")
        self.last_latency_ms = 0

    @property
    def live(self):
        return bool(self.api_key and self.model_id)

    def judge(self, text, risk_levels):
        if not self.live:
            return self._mock_judge(text, risk_levels)
        try:
            result = self._call(text, risk_levels, task="judge")
            allowed_levels = {item["name"] for item in risk_levels}
            if not isinstance(result.get("is_sentiment"), bool):
                raise ValueError("is_sentiment 必须是布尔值")
            if result.get("risk_level") not in allowed_levels:
                raise ValueError("risk_level 不在当前生效等级中")
            if not str(result.get("risk_reason") or "").strip():
                raise ValueError("risk_reason 不能为空")
            if result.get("sentiment_polarity") not in {"敏感", "非敏感", "中性"}:
                raise ValueError("sentiment_polarity 不在允许范围")
            return result
        except Exception as exc:
            raise ModelServiceError(f"ECHO 舆情研判模型舆情判断失败：{type(exc).__name__}") from exc

    def advise(self, text, risk_level):
        if not self.live:
            return self._mock_advise(text, risk_level)
        try:
            result = self._call(text, [], task="advise", risk_level=risk_level)
            if not 2 <= len(result) <= 3:
                raise ValueError("建议数量必须为 2–3 条")
            for item in result:
                if not isinstance(item, dict) or not str(item.get("content") or "").strip():
                    raise ValueError("建议内容不能为空")
                item["content"] = str(item["content"]).strip()
                item["reason"] = str(item.get("reason") or "").strip()
            return result
        except Exception as exc:
            raise ModelServiceError(f"ECHO 舆情研判模型处理建议生成失败：{type(exc).__name__}") from exc

    def analyze(self, facts):
        if not self.live:
            return self._mock_analysis(facts)
        try:
            result = self._call(json.dumps(facts, ensure_ascii=False), [], task="report")
            chapters = result.get("chapters") if isinstance(result, dict) else None
            if not isinstance(chapters, list) or len(chapters) != 6:
                raise ValueError("报告必须恰好包含 6 个章节")
            for chapter in chapters:
                if not chapter.get("title") or not isinstance(chapter.get("paragraphs"), list):
                    raise ValueError("报告章节结构不完整")
                chapter["paragraphs"] = [str(p).strip() for p in chapter["paragraphs"] if str(p).strip()]
                if not chapter["paragraphs"]:
                    raise ValueError("报告章节正文不能为空")
            return result
        except Exception as exc:
            raise ModelServiceError(f"ECHO 舆情研判模型分析报告生成失败：{type(exc).__name__}") from exc

    def _mock_analysis(self, facts):
        titles = ["一、舆情概况", "二、事件或业务脉络", "三、传播与统计分析", "四、舆论焦点", "五、事件风险分析", "六、舆情处置建议"]
        total = facts.get("total", 0)
        top_risk = max(facts.get("risk", {"一般吐槽": 0}), key=facts.get("risk", {"一般吐槽": 0}).get)
        return {"chapters": [{"title": title, "paragraphs": [f"本统计窗口共形成 {total} 条舆情记录，数量最多的风险类型为{top_risk}。本章仅依据系统真实统计生成。"]} for title in titles]}

    def _mock_judge(self, text, risk_levels):
        severe_words = ["退款", "乱码", "没发货", "客服也不回", "无法使用", "打不开", "投诉", "失败", "无法", "没有声音"]
        mild_words = ["太差", "太小", "不方便", "建议", "希望", "有点"]
        is_sentiment = any(w in text for w in severe_words + mild_words)
        if not is_sentiment:
            return {"is_sentiment": False, "sentiment_polarity": "非敏感", "risk_level": "一般吐槽", "risk_reason": "内容未呈现明确的产品或服务风险，仅作普通信息处理。"}
        if any(w in text for w in severe_words):
            level = "严重负面" if any(r["name"] == "严重负面" for r in risk_levels) else "一般吐槽"
            return {"is_sentiment": True, "sentiment_polarity": "敏感", "risk_level": level, "risk_reason": "文本包含明确的产品、订单或售后问题，需要当日跟进。"}
        return {"is_sentiment": True, "sentiment_polarity": "敏感", "risk_level": "一般吐槽", "risk_reason": "文本属于一般体验反馈，暂未见明显扩散或重大权益影响。"}

    def _mock_advise(self, text, risk_level):
        return [
            {"content": "您好，非常抱歉给您带来不便。我们已记录您反馈的问题，会尽快核实阅读或订单状态，并在确认后第一时间与您联系。感谢您的耐心等待。", "reason": "回应直接、态度诚恳，适合一般服务问题。"},
            {"content": "您好，您提到的情况我们非常重视。请提供相关页面或订单信息，我们会安排专人核查处理，避免类似问题再次发生。", "reason": "便于进一步定位具体原因，减少用户疑虑。"},
            {"content": "感谢您的反馈。我们已将该问题提交给运营和技术团队，后续会同步处理进度，也欢迎您继续补充详细信息。", "reason": "适合需要跨团队核查的反馈。"},
        ]

    def _call(self, text, risk_levels, task, risk_level=""):
        rules = "\n".join(f"- {r['name']}：{r['description']}" for r in risk_levels)
        if task == "judge":
            prompt = (
                "你是鲨鱼阅读舆情分析助手。鲨鱼阅读是陕西新华出版传媒集团所属融创数字公司的数智阅读平台，"
                "相关场景还包括鲨鱼书店文化电商服务。请区分正常文学评价与平台服务舆情，只根据文本判断，不虚构事实。"
                "普通书评、阅读偏好和正面资讯不应直接算平台舆情。\n"
                "预处理时先识别明显广告、营销导流、无意义刷屏和重复灌水内容；确认属于上述无效信息时，"
                "返回 is_sentiment=false。无法可靠确认时不得仅凭猜测给用户或内容贴水军标签，也不得机械过滤正常服务反馈。"
                "被排除的信息在 risk_reason 中简要说明排除原因，不虚构额外事实。\n"
                f"当前生效的风险等级判定条件：\n{rules}\n"
                "同时判断情感类型：敏感（负面风险）、非敏感（正面或普通资讯）、中性（客观讨论）。"
                "请只返回JSON：{\"is_sentiment\":true或false,\"sentiment_polarity\":\"敏感/非敏感/中性\",\"risk_level\":\"等级名称\",\"risk_reason\":\"判断理由\"}。"
                f"待分析文本：{text}"
            )
        elif task == "advise":
            prompt = (
                "你是舆情处置文案助手。请基于以下舆情内容生成3个文本回帖建议，每个建议必须可直接复制使用，"
                "不得生成视频脚本，不得编造订单、补偿、调查结果或处理承诺，保持诚恳、克制。\n"
                f"舆情风险等级：{risk_level}\n舆情内容：{text}\n"
                "请只返回JSON数组：[{\"content\":\"回帖内容\",\"reason\":\"简短理由\"}]"
            )
        else:
            prompt = (
                "你是舆情分析助手。请只依据给定统计和代表性原文撰写分析报告，禁止补充未提供的事件、媒体、热搜、MCN、"
                "大V观点、互动数据或官方处置结果。报告固定六章：一、舆情概况；二、事件或业务脉络；三、传播与统计分析；"
                "四、舆论焦点；五、事件风险分析；六、舆情处置建议。没有对比基期就明确写暂无对比基期。"
                "只返回JSON对象：{\"chapters\":[{\"title\":\"章节名\",\"paragraphs\":[\"正文段落\"]}]}，"
                "必须恰好6个章节，每章1—3个客观、可核查的段落。\n"
                f"真实数据：{text}"
            )
        start = time.monotonic()
        try:
            response = httpx.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model_id, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
                timeout=90 if task == "report" else 45,
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            return self._extract_json(content)
        finally:
            self.last_latency_ms = int((time.monotonic() - start) * 1000)

    @staticmethod
    def _extract_json(content):
        content = content.strip()
        match = re.search(r"```(?:json)?\s*(.*?)```", content, re.S)
        if match:
            content = match.group(1).strip()
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            starts = sorted(pos for pos in (content.find("{"), content.find("[")) if pos >= 0)
            decoder = json.JSONDecoder()
            for start in starts:
                try:
                    data, _ = decoder.raw_decode(content[start:])
                    return data
                except json.JSONDecodeError:
                    continue
            raise ValueError("模型返回内容不是有效 JSON")
