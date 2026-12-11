from backend.app.model_service import DoubaoService

captured = {}

class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": '{"is_sentiment":false,"sentiment_polarity":"中性","risk_level":"一般吐槽","risk_reason":"明显营销导流"}'}}]}


def fake_post(url, headers, json, timeout):
    captured.update(json)
    return FakeResponse()


def main():
    service = DoubaoService()
    service.api_key = "test-key"
    service.model_id = "test-model"
    original_post = __import__("backend.app.model_service", fromlist=["httpx"]).httpx.post
    try:
        __import__("backend.app.model_service", fromlist=["httpx"]).httpx.post = fake_post
        result = service.judge("重复营销导流内容", [{"name": "一般吐槽", "description": "个人体验"}])
    finally:
        __import__("backend.app.model_service", fromlist=["httpx"]).httpx.post = original_post

    assert result["is_sentiment"] is False
    prompt = captured["messages"][0]["content"]
    assert "明显广告、营销导流、无意义刷屏和重复灌水内容" in prompt
    assert "不得仅凭猜测给用户或内容贴水军标签" in prompt
    assert "is_sentiment=false" in prompt
    assert service.prompt_version == "echo-preprocess-v2"
    print("MODEL_PREPROCESS=PASS")


if __name__ == "__main__":
    main()
