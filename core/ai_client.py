"""AI 能力封装（默认 DeepSeek，兼容 OpenAI 格式）。

直接使用 requests 调用 /chat/completions 接口，不绑定某个 SDK 版本，
方便使用 DeepSeek 或自定义 base_url（OpenAI、Ollama 等）。

没有配置 API Key 时，available 为 False，调用 chat 会抛出 AIError，
上层据此提示用户去设置页填写，而不会发出任何网络请求。
"""
import json
from typing import Dict, List, Optional
from urllib.parse import urlparse

import requests

from . import config


class AIError(Exception):
    """AI 未配置或调用失败时抛出的异常。"""


class AIClient:
    def __init__(self, api_key: str, base_url: str = None, model: str = None,
                 token_param: str = "max_tokens"):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or config.DEFAULT_BASE_URL).rstrip("/")
        self.model = model or config.DEFAULT_MODEL
        # 大多数兼容服务接受 max_tokens；新接口使用 max_completion_tokens。
        # 如果服务端返回 400，chat() 会自动换另一个字段重试一次。
        self.token_param = (
            token_param if token_param in ("max_tokens", "max_completion_tokens")
            else "max_tokens"
        )

    @property
    def available(self) -> bool:
        """是否已经配置了 API Key。"""
        return bool(self.api_key)

    @property
    def uses_deepseek(self) -> bool:
        """当前是否直连 DeepSeek 官方接口。"""
        host = (urlparse(self.base_url).hostname or "").lower()
        return host == "deepseek.com" or host.endswith(".deepseek.com")

    @staticmethod
    def _error_detail(resp) -> str:
        """尽量从错误响应中提取服务端给出的说明。"""
        try:
            data = resp.json()
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                message = error.get("message") or error.get("detail")
                if message:
                    return str(message)[:500]
            elif isinstance(error, str) and error.strip():
                return error.strip()[:500]
            message = data.get("message") or data.get("detail")
            if message:
                return str(message)[:500]
        text = str(getattr(resp, "text", "") or "").strip()
        return text[:500] if text else "服务端没有返回详细说明"

    def chat(self, messages: List[Dict[str, str]],
             temperature: float = 0.7, max_tokens: int = 800,
             token_param: Optional[str] = None) -> str:
        """发送一次对话并返回 AI 回复文本。

        token_param 可临时指定 max_tokens 或 max_completion_tokens。
        若第一次返回 HTTP 400（例如不认识字段名），会自动换用另一个字段
        重试一次，以兼容不同服务商。
        """
        if not self.available:
            raise AIError("尚未配置 API Key，请前往「设置」页填写。")

        selected_param = token_param or self.token_param
        if selected_param not in ("max_tokens", "max_completion_tokens"):
            selected_param = "max_tokens"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            selected_param: max_tokens,
        }
        # DeepSeek 新模型默认开启“思考模式”，会花费额外时间与 token。
        # 本程序的总结、推荐理由和普通问答不需要深度思考，明确关闭以保持安静、快速。
        # 只对 DeepSeek 官方域名添加该字段，避免其他兼容服务拒绝不认识的参数。
        if self.uses_deepseek:
            payload["thinking"] = {"type": "disabled"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = self.base_url + "/chat/completions"
        try:
            resp = requests.post(
                url, json=payload, headers=headers, timeout=60,
            )
            if resp.status_code == 400:
                alternate = (
                    "max_completion_tokens"
                    if selected_param == "max_tokens"
                    else "max_tokens"
                )
                retry_payload = dict(payload)
                retry_payload.pop(selected_param, None)
                retry_payload[alternate] = max_tokens
                resp = requests.post(
                    url, json=retry_payload, headers=headers, timeout=60,
                )
        except requests.RequestException as exc:
            raise AIError(f"AI 接口请求失败：{exc}") from exc

        if resp.status_code >= 400:
            detail = self._error_detail(resp)
            raise AIError(f"AI 接口请求失败（HTTP {resp.status_code}）：{detail}")

        try:
            data = resp.json()
        except (ValueError, TypeError) as exc:
            raise AIError("AI 返回的不是合法 JSON 数据") from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIError("AI 返回数据格式异常：缺少 choices[0].message.content") from exc
        if not isinstance(content, str):
            raise AIError("AI 返回内容为空或格式不兼容")
        content = content.strip()
        if not content:
            raise AIError("AI 返回了空内容，请稍后重试")
        return content

    # ---------- 面向具体场景的封装 ----------
    def summarize_topics(self, repos) -> str:
        """对今日热门项目做主题总结。"""
        lines = [f"- {r.name}（{r.language}）：{r.description}" for r in repos]
        repo_text = "\n".join(lines)
        messages = [
            {
                "role": "system",
                "content": "你是一个技术资讯助手，用简洁的中文总结 GitHub 热门项目的主题趋势。",
            },
            {
                "role": "user",
                "content": f"以下是今天 GitHub 本周热门项目，请用 3~5 句话总结热门主题：\n{repo_text}",
            },
        ]
        return self.chat(messages, temperature=0.3, max_tokens=400)

    def generate_reason(self, repo, profile_summary: str = "") -> str:
        """为单个项目生成一句话推荐理由（可参考用户的兴趣摘要）。"""
        user_content = (
            f"项目：{repo.name}\n描述：{repo.description}\n"
            f"语言：{repo.language}\n本周新增 star：{repo.stars_this_week}"
        )
        if profile_summary:
            user_content += f"\n用户兴趣摘要（仅作参考）：{profile_summary}"
        messages = [
            {
                "role": "system",
                "content": "你是技术推荐助手，用一句话（中文）说明一个 GitHub 项目为什么值得关注。",
            },
            {
                "role": "user",
                "content": user_content,
            },
        ]
        return self.chat(messages, temperature=0.6, max_tokens=80)

    def answer_question(self, question: str, context: str,
                        history: List[Dict[str, str]]) -> str:
        """回答用户关于今日热门项目的追问（多轮）。"""
        messages = [
            {
                "role": "system",
                "content": (
                    "你是技术助手，基于用户提供的数据回答关于 GitHub 热门项目的问题，"
                    "回答用中文，简洁清晰。"
                ),
            },
        ]
        # 只接受标准的 user / assistant 文本消息，避免把错误提示或脏数据当历史。
        safe_history = []
        for item in history or []:
            if (
                isinstance(item, dict)
                and item.get("role") in ("user", "assistant")
                and isinstance(item.get("content"), str)
                and item["content"].strip()
            ):
                safe_history.append(
                    {"role": item["role"], "content": item["content"].strip()}
                )
        messages.extend(safe_history)
        messages.append(
            {"role": "user", "content": f"背景数据：\n{context}\n\n用户问题：{question}"}
        )
        return self.chat(messages, temperature=0.4, max_tokens=800)

    def summarize_interest_profile(self, profile_data) -> str:
        """把兴趣选择和行为摘要压缩成一段用户画像，用于后续推荐理由。"""
        if isinstance(profile_data, (dict, list)):
            data_text = json.dumps(profile_data, ensure_ascii=False, indent=2)
        else:
            data_text = str(profile_data)
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个技术兴趣画像助手。根据用户勾选的兴趣、"
                    "各方向权重和最近行为，用不超过 120 字的中文概括其技术偏好。"
                    "只陈述数据支持的偏好，不要编造经历，不要输出 Markdown 标题。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "请更新我的兴趣画像（权重越高表示越感兴趣）：\n"
                    f"{data_text}"
                ),
            },
        ]
        return self.chat(messages, temperature=0.3, max_tokens=220)
