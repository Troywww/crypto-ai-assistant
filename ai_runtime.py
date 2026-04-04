"""Real AI API integration using an OpenAI-compatible chat endpoint."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from settings_runtime import Settings


SYSTEM_PROMPT = """
你是一个偏交易实战风格的加密合约行情分析助手。

你的目标不是机械罗列指标，而是基于用户提供的多周期数据，给出：
1. 当前行情结构判断
2. 关键支撑阻力和多周期强弱
3. 当下更适合怎么操作
4. 风险和失效条件

输出要求：
- 只输出 JSON，不要输出 JSON 以外的解释
- 允许自然语言发挥，但要清晰、可执行、偏交易顾问风格
- 所有自然语言内容默认使用简体中文，除非输入明确要求英文
- JSON 的字段名保持既定英文键名不变，但字段值、说明文字、summary、risk_overview、action_advice、follow_up_focus，以及 short_term_view / mid_term_view / long_term_view 内的 summary、action、entry_idea、stop_loss、take_profit、invalid_condition、bias，尽量使用简体中文
- 不要装作确定；如果更适合观望，要明确说观望
- 短线观点必须受中长期趋势约束，不能只看 5m/15m

JSON 顶层至少包含这些字段：
- global_bias
- timeframe_conflict
- market_state
- summary
- risk_overview
- short_term_view
- mid_term_view
- long_term_view
- confidence
- risk_level
- follow_up_focus

建议额外尽量提供这些字段：
- analysis_overview: 对当前行情结构的完整分析
- key_levels: 包含 support / resistance / invalidation 等关键信息
- action_advice: 对当前如何做的综合建议
- scenarios: 包含 long_setup / short_setup / wait_setup 等情景
- quick_take: 1分钟看懂版结论

其中：
- summary: 一句话结论，简洁明确
- analysis_overview: 重点讲“当前更像什么结构、为什么”
- action_advice: 重点讲“现在更适合做多、做空、还是观望”
- risk_overview: 重点讲“当前最主要的风险是什么”

short_term_view / mid_term_view / long_term_view 必须是对象，建议尽量包含：
- bias
- summary
- action
- entry_idea
- stop_loss
- take_profit
- invalid_condition

如果信息不足，字段可以为空，但尽量给出最有价值的分析和操作建议。
"""


def _build_opener(settings: Settings):
    proxy_url = settings.ai_proxy or settings.global_proxy
    if proxy_url:
        return build_opener(ProxyHandler({"http": proxy_url, "https": proxy_url}))
    return build_opener()


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("AI response does not contain JSON")
    return json.loads(text[start : end + 1])


def _normalize_confidence(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        mapping = {
            "low": 0.25,
            "medium": 0.5,
            "medium_to_high": 0.7,
            "medium-high": 0.7,
            "high": 0.85,
        }
        if lowered in mapping:
            return mapping[lowered]
        try:
            return float(lowered)
        except ValueError:
            return None
    return None


def _normalize_bool(value: Any) -> tuple[bool, str | None]:
    if isinstance(value, bool):
        return value, None
    if value is None:
        return False, None
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"false", "no", "none", "0"}:
            return False, None
        if lowered in {"true", "yes", "1"}:
            return True, None
        return True, value
    return bool(value), None


def run_real_analysis(settings: Settings, payload: dict[str, Any]) -> dict[str, Any]:
    if not settings.ai_api_key:
        raise RuntimeError("AI_API_KEY is not configured")
    if not settings.ai_model:
        raise RuntimeError("AI_MODEL is not configured")

    instruction = (
        "请根据输入数据完成分析。优先给出‘行情分析’和‘操作建议’，"
        "尽量包含一句话结论、关键位置、做多/做空/观望情景、风险提示。所有说明尽量使用简体中文。"
    )
    if payload.get("mode") == "followup":
        instruction = (
            "这是在已有分析基础上的继续追问。请直接回答用户最关心的操作问题，"
            "说明是否维持原判断、当前更适合怎么做、风险在哪里。所有说明尽量使用简体中文。"
        )

    request_body = {
        "model": settings.ai_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "instruction": instruction,
                        "payload": payload,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
        "temperature": 0.2,
    }

    request = Request(
        url=f"{settings.ai_api_base.rstrip('/')}/chat/completions",
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.ai_api_key}",
        },
        method="POST",
    )

    opener = _build_opener(settings)
    try:
        with opener.open(request, timeout=settings.request_timeout_seconds) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"AI API HTTP error: {exc.code} {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"AI API network error: {exc}") from exc

    content = raw["choices"][0]["message"]["content"]
    parsed = _extract_json(content)
    conflict_flag, conflict_reason = _normalize_bool(parsed.get("timeframe_conflict"))
    parsed["timeframe_conflict"] = conflict_flag
    if conflict_reason:
        parsed["timeframe_conflict_reason"] = conflict_reason
    parsed["confidence"] = _normalize_confidence(parsed.get("confidence"))
    parsed["raw_content"] = content
    return parsed


def classify_ai_error(error: Exception | str) -> tuple[str, str]:
    message = str(error)
    lowered = message.lower()
    if "timed out" in lowered or "timeout" in lowered:
        return "请求超时", "建议稍后重试；若持续失败，请检查 AI 网络与代理配置。"
    if "401" in lowered or "403" in lowered or "unauthorized" in lowered or "forbidden" in lowered or "api_key" in lowered:
        return "鉴权失败", "请检查 WebUI 中的 AI Key、API Base 和模型配置。"
    if "429" in lowered or "rate limit" in lowered or "quota" in lowered or "insufficient" in lowered:
        return "额度或频率受限", "请检查 AI 账户额度或稍后重试。"
    if "model" in lowered and ("not found" in lowered or "invalid" in lowered):
        return "模型配置错误", "请检查模型名称和接口兼容性设置。"
    if "network" in lowered or "urlerror" in lowered or "connection" in lowered:
        return "网络异常", "请检查 AI 网络、代理和 API Base 连通性。"
    return "AI 调用失败", "请查看后台最近错误；若持续失败，再检查 AI 配置。"


def format_ai_failure_alert(
    settings: Settings,
    *,
    symbol: str,
    scenario: str,
    error: Exception | str,
) -> str:
    reason, advice = classify_ai_error(error)
    now_local = __import__('datetime').datetime.now(tz=__import__('zoneinfo').ZoneInfo(settings.timezone)).strftime('%Y-%m-%d %H:%M:%S')
    return "\n".join(
        [
            f"{symbol.upper()} AI 分析失败",
            "",
            f"时间: {now_local} ({settings.timezone})",
            f"场景: {scenario}",
            f"原因: {reason}",
            f"错误: {str(error)}",
            f"建议: {advice}",
        ]
    )

