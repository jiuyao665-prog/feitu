# -*- coding: utf-8 -*-
"""ai_client.py —— AI 调用层（协议移植自 Operit）

来源：https://github.com/AAswordman/Operit (LGPL-3.0)
移植文件：
  · api/chat/llmprovider/EndpointCompleter.kt   —— URL 补全逻辑（核心）
  · api/chat/llmprovider/ClaudeProvider.kt     —— Anthropic 协议
  · api/chat/llmprovider/GeminiProvider.kt     —— Gemini 协议
  · data/model/ModelConfigData.kt              —— ApiProviderType 枚举

四条通用协议，各自完全不同的调用方式：
  · OpenAI 通用            POST {base}/chat/completions      Bearer 头
  · OpenAI Responses 通用  POST {base}/responses             Bearer 头
  · Anthropic 通用         POST {base}/messages              x-api-key 头 + anthropic-version
  · Gemini 通用            POST {base}/models/{m}:generateContent?key=

【关键】不要试图把四种协议统一成 OpenAI 格式 —— 这是之前的错误来源。
"""
import time
import requests

DEFAULT_TIMEOUT = 60
ANTHROPIC_VERSION = "2023-06-01"   # 来自 ClaudeProvider.kt


# ============================================================
# 服务商类型（只保留 4 个通用协议，与用户要求一致）
# ============================================================
PROVIDER_TYPES = {
    "OPENAI_GENERIC": {
        "name": "OpenAI 通用",
        "base": "https://api.openai.com/v1",
        "desc": "标准 OpenAI 格式，绝大多数兼容接口都适用",
    },
    "OPENAI_RESPONSES_GENERIC": {
        "name": "OpenAI Responses 通用",
        "base": "https://api.openai.com/v1",
        "desc": "Responses API 格式，部分新模型专用",
    },
    "ANTHROPIC_GENERIC": {
        "name": "Anthropic 通用",
        "base": "https://api.anthropic.com",
        "desc": "Claude 系列，使用 /v1/messages 协议",
    },
    "GEMINI_GENERIC": {
        "name": "Gemini 通用",
        "base": "https://generativelanguage.googleapis.com",
        "desc": "Google Gemini，使用 generateContent 协议",
    },
}


class AIError(Exception):
    pass


def list_presets():
    """给前端用的服务商列表。"""
    out = []
    for k, v in PROVIDER_TYPES.items():
        out.append({"id": k, "name": v["name"], "base": v["base"],
                    "hint": v["desc"]})
    return out


# ============================================================
# EndpointCompleter —— 照着 Kotlin 原版逐行移植
# ============================================================
def _split_url(endpoint):
    """拆出 scheme://host 和 path。模仿 java.net.URL 的行为。"""
    s = endpoint.strip()
    # 手动解析，避免 urllib 对奇怪输入抛异常
    if "://" not in s:
        return None, None
    scheme, rest = s.split("://", 1)
    if "/" in rest:
        host, path = rest.split("/", 1)
        path = "/" + path
    else:
        host, path = rest, ""
    return "%s://%s" % (scheme, host), path


def complete_openai_endpoint(endpoint):
    """OpenAI 风格的 endpoint 补全。

    - https://api.example.com            -> https://api.example.com/v1/chat/completions
    - https://my-proxy/custom/v1         -> https://my-proxy/custom/v1/chat/completions
    - 末尾加 # 可禁用补全
    """
    trimmed = (endpoint or "").strip()
    if trimmed.endswith("#"):
        return trimmed[:-1]

    no_slash = trimmed[:-1] if trimmed.endswith("/") else trimmed

    try:
        scheme_host, path = _split_url(trimmed)
        if scheme_host is None:
            return endpoint
        path = (path or "").rstrip("/")

        # 1) 路径为空 -> 补全完整路径
        if not path:
            return no_slash + "/v1/chat/completions"

        # 2) 以 /v1 结尾 -> 只补后续
        if path.lower().endswith("/v1"):
            return no_slash + "/chat/completions"
    except Exception:
        pass

    return endpoint


def complete_responses_endpoint(endpoint):
    """OpenAI Responses API 的补全。"""
    trimmed = (endpoint or "").strip()
    if trimmed.endswith("#"):
        return trimmed[:-1]
    no_slash = trimmed[:-1] if trimmed.endswith("/") else trimmed

    try:
        scheme_host, path = _split_url(trimmed)
        if scheme_host is None:
            return endpoint
        path = (path or "").rstrip("/")

        if not path:
            return no_slash + "/v1/responses"
        if path.lower().endswith("/v1"):
            return no_slash + "/responses"
    except Exception:
        pass
    return endpoint


def complete_anthropic_endpoint(endpoint):
    """Anthropic 的补全：以 /anthropic 结尾时补 /v1/messages。"""
    trimmed = (endpoint or "").strip()
    if trimmed.endswith("#"):
        return trimmed[:-1]
    no_slash = trimmed[:-1] if trimmed.endswith("/") else trimmed

    try:
        scheme_host, path = _split_url(trimmed)
        if scheme_host is None:
            return endpoint
        path = (path or "").rstrip("/")

        if not path:
            return no_slash + "/v1/messages"
        if path.lower().endswith("/anthropic"):
            return no_slash + "/v1/messages"
        if path.lower().endswith("/v1"):
            return no_slash + "/messages"
    except Exception:
        pass
    return endpoint


def complete_gemini_endpoint(endpoint):
    """Gemini 不补全基础路径 —— 它的 URL 结构是 /v1beta/models/{model}:generateContent
    由调用处自行拼接，这里只做去尾斜杠。
    """
    t = (endpoint or "").strip()
    if t.endswith("#"):
        t = t[:-1]
    return t.rstrip("/")


def complete_endpoint(endpoint, provider_type):
    """按服务商类型分发补全逻辑（对齐 Kotlin 的 when 分支）。"""
    p = (provider_type or "OPENAI_GENERIC").upper()

    if p in ("OPENAI_RESPONSES", "OPENAI_RESPONSES_GENERIC"):
        return complete_responses_endpoint(endpoint)
    if p in ("ANTHROPIC", "ANTHROPIC_GENERIC"):
        return complete_anthropic_endpoint(endpoint)
    if p in ("GOOGLE", "GEMINI_GENERIC", "OPENCODE", "MNN"):
        return complete_gemini_endpoint(endpoint)
    return complete_openai_endpoint(endpoint)


# ============================================================
# 各协议调用实现
# ============================================================
def _err_from_response(r, tag):
    """把 HTTP 错误翻成用户能看懂的话。"""
    body = (r.text or "")[:300]
    if r.status_code == 401:
        return AIError("%s: Key 无效或未授权（401）" % tag)
    if r.status_code == 403:
        return AIError("%s: 无权限访问（403）" % tag)
    if r.status_code == 404:
        return AIError("%s: 地址或模型不存在（404），检查 base_url 与模型名" % tag)
    if r.status_code == 429:
        return AIError("%s: 请求过于频繁（429）" % tag)
    if r.status_code >= 500:
        return AIError("%s: 服务端错误（%d）" % (tag, r.status_code))
    return AIError("%s: HTTP %d %s" % (tag, r.status_code, body))


def _post(url, headers, payload, timeout, tag):
    """统一 POST + 重试。"""
    last = None
    for attempt in range(3):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except requests.exceptions.Timeout:
            last = AIError("%s: 请求超时（%ss）" % (tag, timeout))
            time.sleep(1.5)
            continue
        except requests.exceptions.ConnectionError:
            last = AIError("%s: 连不上接口，检查地址是否正确" % tag)
            time.sleep(1.5)
            continue
        except Exception as e:
            raise AIError("%s: 请求异常 %s" % (tag, e))

        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                raise AIError("%s: 返回不是合法 JSON" % tag)

        if r.status_code == 429 or r.status_code >= 500:
            last = _err_from_response(r, tag)
            time.sleep(2)
            continue

        raise _err_from_response(r, tag)

    raise last or AIError("%s: 调用失败" % tag)


def _call_openai(base, key, model, messages, temperature, max_tokens, timeout):
    url = complete_openai_endpoint(base)
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + (key or ""),
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "stream": False,
    }
    d = _post(url, headers, payload, timeout, "OpenAI")
    try:
        text = (d.get("choices") or [{}])[0].get("message", {}).get("content", "")
        usage = d.get("usage") or {}
        tokens = int(usage.get("total_tokens") or 0)
    except Exception as e:
        raise AIError("OpenAI: 返回解析失败 %s" % e)
    return {"text": (text or "").strip(), "tokens": tokens}


def _call_openai_responses(base, key, model, messages, temperature, max_tokens, timeout):
    """Responses API：输入是 input 数组，不是 messages。"""
    url = complete_responses_endpoint(base)
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + (key or ""),
    }

    # Responses API 用 input 字段；system 放 instructions
    instructions = ""
    inputs = []
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if role == "system":
            instructions += content + "\n"
        else:
            inputs.append({
                "role": "user" if role == "user" else "assistant",
                "content": content,
            })

    payload = {
        "model": model,
        "input": inputs,
        "max_output_tokens": int(max_tokens),
        "stream": False,
    }
    if instructions.strip():
        payload["instructions"] = instructions.strip()

    d = _post(url, headers, payload, timeout, "Responses")

    # 解析 output：可能是 output_text，也可能要遍历 output[].content[].text
    text = ""
    if isinstance(d.get("output_text"), str):
        text = d["output_text"]
    else:
        try:
            for item in (d.get("output") or []):
                for c in (item.get("content") or []):
                    if c.get("type") in ("output_text", "text"):
                        text += c.get("text") or ""
        except Exception:
            pass

    usage = d.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return {"text": (text or "").strip(), "tokens": tokens}


def _call_anthropic(base, key, model, messages, temperature, max_tokens, timeout):
    """Anthropic：x-api-key 头，system 单独字段，messages 只放 user/assistant。"""
    url = complete_anthropic_endpoint(base)
    headers = {
        "Content-Type": "application/json",
        "x-api-key": key or "",
        "anthropic-version": ANTHROPIC_VERSION,
    }

    system_parts = []
    msg_list = []
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if role == "system":
            system_parts.append(content)
        else:
            msg_list.append({
                "role": "user" if role == "user" else "assistant",
                "content": content,
            })

    payload = {
        "model": model,
        "messages": msg_list,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
    }
    if system_parts:
        payload["system"] = "\n".join(system_parts)

    d = _post(url, headers, payload, timeout, "Anthropic")

    text = ""
    try:
        for blk in (d.get("content") or []):
            if blk.get("type") == "text":
                text += blk.get("text") or ""
    except Exception:
        pass
    usage = d.get("usage") or {}
    tokens = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    return {"text": (text or "").strip(), "tokens": tokens}


def _call_gemini(base, key, model, messages, temperature, max_tokens, timeout):
    """Gemini：URL 带 ?key=，body 用 contents/parts，system 用 systemInstruction。"""
    b = complete_gemini_endpoint(base)
    # 补 /v1beta（Gemini 的标准版本前缀）
    if "/v1beta" not in b and "/v1" not in b:
        b = b + "/v1beta"

    m = model
    if m.startswith("models/"):
        m = m[len("models/"):]

    url = "%s/models/%s:generateContent?key=%s" % (b, m, key or "")

    system_text = ""
    contents = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content") or ""
        if role == "system":
            system_text += content + "\n"
        else:
            contents.append({
                "role": "user" if role == "user" else "model",
                "parts": [{"text": content}],
            })

    payload = {
        "contents": contents,
        "generationConfig": {
            "temperature": float(temperature),
            "maxOutputTokens": int(max_tokens),
        },
    }
    if system_text.strip():
        payload["systemInstruction"] = {"parts": [{"text": system_text.strip()}]}

    headers = {"Content-Type": "application/json"}
    d = _post(url, headers, payload, timeout, "Gemini")

    text = ""
    try:
        for cand in (d.get("candidates") or []):
            for part in ((cand.get("content") or {}).get("parts") or []):
                text += part.get("text") or ""
    except Exception:
        pass

    usage = d.get("usageMetadata") or {}
    tokens = int(usage.get("totalTokenCount") or 0)
    return {"text": (text or "").strip(), "tokens": tokens}


# ============================================================
# 对外统一入口
# ============================================================
def chat(base, key, model, messages, temperature=0.9, max_tokens=80,
         timeout=DEFAULT_TIMEOUT, provider_type=None):
    """调用一次 chat completion，按 provider_type 分派到对应协议。

    返回 {"text": str, "tokens": int}
    """
    pt = (provider_type or "OPENAI_GENERIC").upper()

    if not model:
        raise AIError("未选择模型")
    if not key:
        raise AIError("未填写 API Key")
    if not base:
        raise AIError("未填写接口地址")

    if pt in ("ANTHROPIC", "ANTHROPIC_GENERIC"):
        return _call_anthropic(base, key, model, messages, temperature, max_tokens, timeout)
    if pt in ("GOOGLE", "GEMINI_GENERIC"):
        return _call_gemini(base, key, model, messages, temperature, max_tokens, timeout)
    if pt in ("OPENAI_RESPONSES", "OPENAI_RESPONSES_GENERIC"):
        return _call_openai_responses(base, key, model, messages, temperature, max_tokens, timeout)

    return _call_openai(base, key, model, messages, temperature, max_tokens, timeout)


def test_key(base, key, model, provider_type=None, timeout=30):
    """连通性测试，返回 (ok, msg)。"""
    try:
        r = chat(base, key, model,
                 [{"role": "user", "content": "回复 OK"}],
                 temperature=0, max_tokens=8,
                 timeout=timeout, provider_type=provider_type)
        return True, "连接正常（返回：%s）" % ((r.get("text") or "")[:20] or "空")
    except AIError as e:
        return False, str(e)
    except Exception as e:
        return False, "未知错误: %s" % e


# ============================================================
# 拉取模型列表
# ============================================================
def list_models(base, key, provider_type=None, timeout=25):
    """拉取可用模型列表。返回 (ok, list) 或 (ok=False, 错误信息)。

    不同协议的 /models 端点行为不同：
      · OpenAI / Anthropic / 多数兼容网关：GET {base}/models  + Bearer
      · Gemini：GET {base}/v1beta/models?key=
    """
    pt = (provider_type or "OPENAI_GENERIC").upper()

    if pt in ("GOOGLE", "GEMINI_GENERIC"):
        return _list_models_gemini(base, key, timeout)
    if pt in ("ANTHROPIC", "ANTHROPIC_GENERIC"):
        return _list_models_anthropic(base, key, timeout)

    return _list_models_openai(base, key, timeout)


def _parse_model_items(items):
    """统一解析：优先用 id（可调用的真名），name 只是显示名。"""
    out = []
    for it in items or []:
        if isinstance(it, str):
            out.append(it)
        elif isinstance(it, dict):
            mid = (it.get("id") or it.get("model") or it.get("model_id")
                   or it.get("modelId") or it.get("slug") or it.get("name"))
            if mid:
                out.append(str(mid))
    return sorted(set(out))


def _list_models_openai(base, key, timeout):
    b = complete_gemini_endpoint(base)   # 只去尾斜杠
    # 补 /v1（如果用户只填了域名）
    if not b.rstrip("/").endswith("/v1") and "/v1/" not in b:
        scheme_host, path = _split_url(b)
        if scheme_host and not (path or "").strip("/"):
            b = b.rstrip("/") + "/v1"

    url = b.rstrip("/") + "/models"
    headers = {"Authorization": "Bearer " + (key or "")}

    try:
        r = requests.get(url, headers=headers, timeout=timeout)
    except requests.exceptions.Timeout:
        return False, "拉取超时（%ss）" % timeout
    except requests.exceptions.ConnectionError:
        return False, "连不上接口，检查地址"
    except Exception as e:
        return False, "请求异常: %s" % e

    if r.status_code != 200:
        return False, str(_err_from_response(r, "拉取模型"))

    try:
        d = r.json()
    except Exception:
        return False, "返回不是合法 JSON"

    items = None
    if isinstance(d, dict):
        items = d.get("data") or d.get("models") or d.get("result")
    elif isinstance(d, list):
        items = d

    if not items:
        return False, "接口没返回模型列表"

    out = _parse_model_items(items)
    if not out:
        return False, "返回里没有可识别的模型名"
    return True, out


def _list_models_anthropic(base, key, timeout):
    """Anthropic 也支持 GET /v1/models。"""
    b = complete_gemini_endpoint(base)
    if not b.rstrip("/").endswith("/v1") and "/v1/" not in b:
        b = b.rstrip("/") + "/v1"

    url = b.rstrip("/") + "/models"
    headers = {
        "x-api-key": key or "",
        "anthropic-version": ANTHROPIC_VERSION,
    }

    try:
        r = requests.get(url, headers=headers, timeout=timeout)
    except Exception as e:
        return False, "请求异常: %s" % e

    if r.status_code != 200:
        return False, "HTTP %d，该端点不支持拉取模型" % r.status_code

    try:
        d = r.json()
    except Exception:
        return False, "返回不是合法 JSON"

    items = d.get("data") if isinstance(d, dict) else d
    out = _parse_model_items(items)
    if not out:
        return False, "接口没返回模型"
    return True, out


def _list_models_gemini(base, key, timeout):
    """Gemini: GET {base}/v1beta/models?key=xxx"""
    b = complete_gemini_endpoint(base)
    if "/v1beta" not in b and "/v1" not in b:
        b = b.rstrip("/") + "/v1beta"

    url = b.rstrip("/") + "/models?key=" + (key or "")

    try:
        r = requests.get(url, timeout=timeout)
    except Exception as e:
        return False, "请求异常: %s" % e

    if r.status_code != 200:
        return False, "HTTP %d，检查 Key 是否正确" % r.status_code

    try:
        d = r.json()
    except Exception:
        return False, "返回不是合法 JSON"

    items = d.get("models") if isinstance(d, dict) else d
    out = []
    for it in (items or []):
        if isinstance(it, dict):
            name = it.get("name") or ""
            # Gemini 返回 "models/gemini-pro"，去掉前缀
            if name.startswith("models/"):
                name = name[len("models/"):]
            if name:
                out.append(name)
    out = sorted(set(out))
    if not out:
        return False, "接口没返回模型"
    return True, out


if __name__ == "__main__":
    print("=== 服务商类型 ===")
    for p in list_presets():
        print("  %-26s %s" % (p["id"], p["name"]))

    print("\n=== EndpointCompleter 移植验证 ===")
    cases = [
        ("https://api.openai.com", "OPENAI_GENERIC"),
        ("https://api.openai.com/v1", "OPENAI_GENERIC"),
        ("https://my-proxy.com/custom/v1", "OPENAI_GENERIC"),
        ("https://www.sophnet.com/api/open-apis/v1", "OPENAI_GENERIC"),
        ("https://api.anthropic.com", "ANTHROPIC_GENERIC"),
        ("https://api.anthropic.com/v1", "ANTHROPIC_GENERIC"),
        ("https://api.openai.com", "OPENAI_RESPONSES_GENERIC"),
        ("https://api.openai.com/v1", "OPENAI_RESPONSES_GENERIC"),
        ("https://generativelanguage.googleapis.com", "GEMINI_GENERIC"),
    ]
    for ep, pt in cases:
        print("  %-45s %-26s -> %s" % (ep, pt, complete_endpoint(ep, pt)))