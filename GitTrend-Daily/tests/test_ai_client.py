"""AI 客户端的离线测试：检查请求格式、默认参数和错误处理。"""
import unittest
from unittest import mock

from tests import _support  # noqa: F401
from core import ai_client
from core.ai_client import AIClient, AIError


class FakeResponse:
    """模拟 requests.Response 中 AI 客户端会用到的最小接口。"""

    def __init__(self, status_code=200, data=None, text=""):
        self.status_code = status_code
        self._data = data if data is not None else {}
        self.text = text

    def json(self):
        return self._data


def _ok_response(content="测试回答"):
    return FakeResponse(
        200,
        {"choices": [{"message": {"content": content}}]},
    )


class AIClientTests(unittest.TestCase):
    def test_missing_key_is_rejected_without_network_request(self):
        for key in ("", "   "):
            with self.subTest(key=repr(key)):
                client = AIClient(key)
                self.assertFalse(client.available)
                with mock.patch.object(ai_client.requests, "post") as post:
                    with self.assertRaises(AIError):
                        client.chat([{"role": "user", "content": "hi"}])
                    post.assert_not_called()

    def test_default_deepseek_request_disables_thinking(self):
        client = AIClient("sk-test-key")
        self.assertTrue(client.available)
        self.assertEqual(client.model, "deepseek-flash")

        with mock.patch.object(
            ai_client.requests, "post", return_value=_ok_response("  你好  ")
        ) as post:
            result = client.chat(
                [{"role": "user", "content": "打个招呼"}],
                temperature=0.2,
                max_tokens=64,
            )

        self.assertEqual(result, "你好")
        post.assert_called_once()
        url = post.call_args.args[0]
        kwargs = post.call_args.kwargs
        self.assertEqual(url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-test-key")
        self.assertEqual(kwargs["json"]["model"], "deepseek-flash")
        self.assertEqual(kwargs["json"]["thinking"], {"type": "disabled"})
        self.assertEqual(kwargs["json"]["max_tokens"], 64)
        self.assertEqual(kwargs["json"]["temperature"], 0.2)
        self.assertNotIn("max_completion_tokens", kwargs["json"])

    def test_custom_compatible_endpoint_omits_deepseek_thinking(self):
        client = AIClient("sk-test-key", "https://api.example.com/v1/", "my-model")
        self.assertEqual(client.model, "my-model")
        with mock.patch.object(
            ai_client.requests, "post", return_value=_ok_response("ok")
        ) as post:
            self.assertEqual(client.chat([{"role": "user", "content": "hi"}]), "ok")

        url = post.call_args.args[0]
        payload = post.call_args.kwargs["json"]
        self.assertEqual(url, "https://api.example.com/v1/chat/completions")
        self.assertEqual(payload["model"], "my-model")
        self.assertNotIn("thinking", payload)

    def test_http_400_retries_with_max_completion_tokens(self):
        first = FakeResponse(400, {"error": {"message": "unsupported max_tokens"}})
        second = _ok_response("重试成功")
        with mock.patch.object(
            ai_client.requests, "post", side_effect=[first, second]
        ) as post:
            result = AIClient("sk-test-key").chat(
                [{"role": "user", "content": "hi"}], max_tokens=32
            )

        self.assertEqual(result, "重试成功")
        self.assertEqual(post.call_count, 2)
        second_payload = post.call_args_list[1].kwargs["json"]
        self.assertNotIn("max_tokens", second_payload)
        self.assertEqual(second_payload["max_completion_tokens"], 32)

    def test_http_error_uses_readable_message(self):
        response = FakeResponse(401, {"error": {"message": "invalid api key"}})
        with mock.patch.object(ai_client.requests, "post", return_value=response):
            with self.assertRaises(AIError):
                AIClient("sk-test-key").chat([{"role": "user", "content": "hi"}])

    def test_invalid_success_payload_raises_ai_error(self):
        response = FakeResponse(200, {"choices": []})
        with mock.patch.object(ai_client.requests, "post", return_value=response):
            with self.assertRaises(AIError):
                AIClient("sk-test-key").chat([{"role": "user", "content": "hi"}])


if __name__ == "__main__":
    unittest.main()
