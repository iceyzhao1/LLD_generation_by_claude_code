"""
agent/core/llm.py — LLM 客户端

复用 Huawei DeepSeek-R1 网关，与 backend/main.py 使用相同的配置。
"""
import re
import httpx

# ── 网关配置（与 backend/main.py 保持一致）────────────────────────
# X_HW_ID     = "com.huawei.gtsdata.datalinkpro"
# X_HW_APPKEY = "uk1X3CPJfs4zkdK9mB0qSw=="
Authorization = "Bearer sk-fsgdsfwkreysbgvdttiwqtpgtrwbggxugfncxdksndkfefhf"
BASE_URL    = (
    # "https://apigw-dgg-b0.huawei.com/api/prod/pangu_s_maas"
    # "/deepseek-r1/v1/chat/completions"
    "https://api.siliconflow.cn/v1/chat/completions"
)
# MODEL = "DeepSeek-R1"
MODEL = "Pro/deepseek-ai/DeepSeek-R1"

HEADERS = {
    "Authorization": Authorization,
    "Content-Type": "application/json",
}


def call_llm(
    messages: list[dict],
    tools: list[dict] = None,
    temperature: float = 0.3,
    timeout: float = 300.0,
) -> dict:
    """
    调用 LLM，返回 choices[0].message dict。
    包含 content 字段，以及可选的 tool_calls 字段。
    """
    payload: dict = {
        "model":       MODEL,
        "messages":    messages,
        "temperature": temperature,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if tools:
        payload["tools"]       = tools
        payload["tool_choice"] = "auto"

    try:
        resp = httpx.post(
            BASE_URL, headers=HEADERS, json=payload,
            timeout=timeout, trust_env=False,
        )
        resp.raise_for_status()
    except httpx.HTTPStatusError as e:
        raise RuntimeError(
            f"LLM 接口调用失败: status={e.response.status_code}, "
            f"body={e.response.text[:200]}"
        ) from e

    data = resp.json()
    return data["choices"][0]["message"]


def strip_thinking(text: str) -> str:
    """移除 DeepSeek-R1 的 <think>...</think> 推理过程"""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def build_messages_with_system(
    history: list[dict], system_prompt: str
) -> list[dict]:
    """
    构造 messages 列表，将系统提示嵌入第一条 user 消息。
    华为网关不支持 system role，需要用此方式传递系统提示。
    """
    messages = []
    for i, msg in enumerate(history):
        if i == 0 and msg["role"] == "user":
            messages.append({
                "role":    "user",
                "content": (
                    f"[系统背景]\n{system_prompt}\n\n"
                    f"[用户消息]\n{msg['content']}"
                ),
            })
        else:
            messages.append(msg)
    return messages
