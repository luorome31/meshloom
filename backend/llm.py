"""Unified OpenAI-compatible / Anthropic tool-use client with a mock test driver."""

from __future__ import annotations

import ipaddress
import json
import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from . import config

_TRUTHY = ("1", "true", "yes", "on")


def _llm_client_kwargs(url: str) -> dict[str, Any]:
    host = (urlparse(url).hostname or "").strip().lower().strip("[]")
    if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.endswith(".local"):
        return {"trust_env": False}
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_loopback or addr.is_private or addr.is_link_local:
            return {"trust_env": False}
    except ValueError:
        pass
    return {}


class LLMError(RuntimeError):
    """Raised when an LLM request fails."""


def is_mock() -> bool:
    return str(os.environ.get("STUDIO_MOCK_LLM", "")).strip().lower() in _TRUTHY


def _openai_url(base_url: str) -> str:
    base = str(base_url or config.DEFAULT_SETTINGS["llm_base_url"]).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _anthropic_url(base_url: str) -> str:
    base = str(base_url or "https://api.anthropic.com").strip().rstrip("/")
    if base.endswith(("/v1/messages", "/messages")):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _parse_image(ref: Any) -> tuple[str, str]:
    if isinstance(ref, dict):
        media_type = str(ref.get("media_type") or "image/png")
        data = str(ref.get("data") or "")
    else:
        text = str(ref or "").strip()
        if text.startswith("data:") and ";base64," in text:
            header, data = text.split(";base64,", 1)
            media_type = header[len("data:") :] or "image/png"
        else:
            media_type = "image/png"
            data = text
    if data.startswith("data:") and ";base64," in data:
        data = data.split(";base64,", 1)[1]
    return media_type, data


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if raw is None:
        return {}
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except ValueError:
            return {"_raw_arguments": text}
        if isinstance(parsed, dict):
            return parsed
        return {"value": parsed}
    return {"value": raw}


def _extract_system(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    system_parts: list[str] = []
    rest: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") == "system":
            content = str(message.get("content") or "").strip()
            if content:
                system_parts.append(content)
        else:
            rest.append(message)
    return "\n\n".join(system_parts), rest


def _to_openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "user":
            text = str(message.get("content") or "")
            images = message.get("images") or []
            if images:
                content: list[dict[str, Any]] = []
                if text:
                    content.append({"type": "text", "text": text})
                for ref in images:
                    media_type, data = _parse_image(ref)
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{media_type};base64,{data}"},
                        }
                    )
                converted.append({"role": "user", "content": content})
            else:
                converted.append({"role": "user", "content": text})
        elif role == "assistant":
            text = str(message.get("content") or "")
            tool_calls = message.get("tool_calls") or []
            item: dict[str, Any] = {"role": "assistant", "content": text}
            if message.get("reasoning_content"):
                item["reasoning_content"] = str(message["reasoning_content"])
            if tool_calls:
                item["tool_calls"] = [
                    {
                        "id": str(call.get("id") or f"call_{index}"),
                        "type": "function",
                        "function": {
                            "name": str(call.get("name") or ""),
                            "arguments": json.dumps(
                                call.get("arguments") if isinstance(call.get("arguments"), dict) else {},
                                ensure_ascii=False,
                            ),
                        },
                    }
                    for index, call in enumerate(tool_calls)
                ]
                if not text:
                    item["content"] = None
            converted.append(item)
        elif role == "tool":
            converted.append(
                {
                    "role": "tool",
                    "tool_call_id": str(message.get("tool_call_id") or ""),
                    "content": str(message.get("content") or ""),
                }
            )
    return converted


def _to_openai_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for tool in tools or []:
        result.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description") or "",
                    "parameters": tool.get("parameters") or {"type": "object", "properties": {}},
                },
            }
        )
    return result


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []

    def append_blocks(role: str, blocks: list[dict[str, Any]]) -> None:
        if not blocks:
            return
        if converted and converted[-1]["role"] == role:
            converted[-1]["content"].extend(blocks)
        else:
            converted.append({"role": role, "content": list(blocks)})

    for message in messages:
        role = message.get("role")
        if role == "user":
            text = str(message.get("content") or "")
            images = message.get("images") or []
            blocks: list[dict[str, Any]] = []
            if text:
                blocks.append({"type": "text", "text": text})
            for ref in images:
                media_type, data = _parse_image(ref)
                blocks.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": media_type, "data": data},
                    }
                )
            if not blocks:
                blocks.append({"type": "text", "text": " "})
            append_blocks("user", blocks)
        elif role == "assistant":
            text = str(message.get("content") or "")
            tool_calls = message.get("tool_calls") or []
            blocks = []
            if text:
                blocks.append({"type": "text", "text": text})
            for index, call in enumerate(tool_calls):
                arguments = call.get("arguments")
                if not isinstance(arguments, dict):
                    arguments = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": str(call.get("id") or f"toolu_{index}"),
                        "name": str(call.get("name") or ""),
                        "input": arguments,
                    }
                )
            if not blocks:
                blocks.append({"type": "text", "text": " "})
            append_blocks("assistant", blocks)
        elif role == "tool":
            block: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": str(message.get("tool_call_id") or ""),
                "content": str(message.get("content") or ""),
            }
            if message.get("is_error"):
                block["is_error"] = True
            append_blocks("user", [block])
    if converted and converted[0]["role"] != "user":
        converted.insert(0, {"role": "user", "content": [{"type": "text", "text": " "}]})
    return converted


def _to_anthropic_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for tool in tools or []:
        result.append(
            {
                "name": tool["name"],
                "description": tool.get("description") or "",
                "input_schema": tool.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return result


def _usage_dict(prompt_tokens: Any, completion_tokens: Any, total_tokens: Any = None) -> dict[str, int]:
    try:
        prompt = int(prompt_tokens or 0)
    except (TypeError, ValueError):
        prompt = 0
    try:
        completion = int(completion_tokens or 0)
    except (TypeError, ValueError):
        completion = 0
    if total_tokens is None:
        total = prompt + completion
    else:
        try:
            total = int(total_tokens or 0)
        except (TypeError, ValueError):
            total = prompt + completion
        if total <= 0:
            total = prompt + completion
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def _parse_openai(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise LLMError("LLM 响应格式无效")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMError("LLM 未返回 choices")
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    raw_content = message.get("content")
    if isinstance(raw_content, list):
        text = "".join(
            str(part.get("text") or "")
            for part in raw_content
            if isinstance(part, dict) and part.get("type") in ("text", "output_text", None)
        )
    else:
        text = str(raw_content or "")
    tool_calls: list[dict[str, Any]] = []
    for index, call in enumerate(message.get("tool_calls") or []):
        if not isinstance(call, dict):
            continue
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        name = str(function.get("name") or call.get("name") or "")
        if not name:
            continue
        tool_calls.append(
            {
                "id": str(call.get("id") or f"call_{index + 1}"),
                "name": name,
                "arguments": _parse_arguments(function.get("arguments", call.get("arguments"))),
            }
        )
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    out: dict[str, Any] = {
        "text": text,
        "tool_calls": tool_calls,
        "usage": _usage_dict(
            usage.get("prompt_tokens", usage.get("input_tokens")),
            usage.get("completion_tokens", usage.get("output_tokens")),
            usage.get("total_tokens"),
        ),
        "stop_reason": str(first.get("finish_reason") or ""),
    }
    if message.get("reasoning_content"):
        out["reasoning_content"] = str(message["reasoning_content"])
    return out


def _parse_openai_sse_lines(lines: Any) -> dict[str, Any]:
    """Assemble text, reasoning_content, tool_calls, usage and stop_reason from OpenAI SSE stream lines."""
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    tcs_acc: dict[int, dict[str, Any]] = {}
    usage_raw: dict[str, Any] = {}
    stop_reason = ""
    for raw_line in lines:
        line = str(raw_line or "").strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            obj = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if isinstance(obj.get("usage"), dict):
            usage_raw = obj["usage"]
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices:
            continue
        first = choices[0] if isinstance(choices[0], dict) else {}
        if first.get("finish_reason"):
            stop_reason = str(first["finish_reason"])
        delta = first.get("delta") if isinstance(first.get("delta"), dict) else {}
        r_piece = delta.get("reasoning_content")
        if isinstance(r_piece, str) and r_piece:
            reasoning_parts.append(r_piece)
        piece = delta.get("content")
        if isinstance(piece, str) and piece:
            text_parts.append(piece)
        for tc in delta.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            idx = int(tc.get("index") or 0)
            entry = tcs_acc.setdefault(idx, {"id": "", "name": "", "args": []})
            if tc.get("id"):
                entry["id"] = str(tc["id"])
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
            if fn.get("name"):
                entry["name"] += str(fn["name"])
            if fn.get("arguments"):
                entry["args"].append(str(fn["arguments"]))
    tool_calls: list[dict[str, Any]] = []
    for idx, entry in sorted(tcs_acc.items()):
        name = entry["name"].strip()
        if not name:
            continue
        tool_calls.append(
            {
                "id": entry["id"] or f"call_{idx + 1}",
                "name": name,
                "arguments": _parse_arguments("".join(entry["args"])),
            }
        )
    out: dict[str, Any] = {
        "text": "".join(text_parts),
        "tool_calls": tool_calls,
        "usage": _usage_dict(
            usage_raw.get("prompt_tokens", usage_raw.get("input_tokens")),
            usage_raw.get("completion_tokens", usage_raw.get("output_tokens")),
            usage_raw.get("total_tokens"),
        ),
        "stop_reason": stop_reason,
    }
    if reasoning_parts:
        out["reasoning_content"] = "".join(reasoning_parts)
    return out


def _parse_anthropic(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise LLMError("LLM 响应格式无效")
    blocks = data.get("content")
    if not isinstance(blocks, list):
        raise LLMError("Anthropic 响应缺少 content")
    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text_parts.append(str(block.get("text") or ""))
        elif block_type == "tool_use":
            arguments = block.get("input")
            if not isinstance(arguments, dict):
                arguments = {}
            tool_calls.append(
                {
                    "id": str(block.get("id") or f"toolu_{index + 1}"),
                    "name": str(block.get("name") or ""),
                    "arguments": arguments,
                }
            )
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return {
        "text": "".join(text_parts),
        "tool_calls": tool_calls,
        "usage": _usage_dict(usage.get("input_tokens"), usage.get("output_tokens")),
        "stop_reason": str(data.get("stop_reason") or ""),
    }


def estimate_usd(usage: dict[str, Any], model: str = "") -> float:
    """Rough USD estimate for cost tracking (not billing)."""
    prompt = float(usage.get("prompt_tokens") or 0)
    completion = float(usage.get("completion_tokens") or 0)
    lowered = str(model or "").lower()
    if "deepseek" in lowered:
        in_price, out_price = 0.27, 1.10
    elif "claude" in lowered:
        in_price, out_price = 3.0, 15.0
    elif "mini" in lowered or "haiku" in lowered or "flash" in lowered:
        in_price, out_price = 0.2, 0.8
    else:
        in_price, out_price = 2.5, 10.0
    return round((prompt * in_price + completion * out_price) / 1_000_000, 6)


_MOCK_QA_PREFIX = "以下是最新构建的截图与验证结果"


def _mock_tool_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls: dict[str, str] = {}
    results: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                if isinstance(call, dict):
                    calls[str(call.get("id") or "")] = str(call.get("name") or "")
        elif message.get("role") == "tool":
            name = str(message.get("name") or calls.get(str(message.get("tool_call_id") or ""), ""))
            content = message.get("content")
            parsed: dict[str, Any] = {}
            if isinstance(content, str):
                try:
                    candidate = json.loads(content)
                    if isinstance(candidate, dict):
                        parsed = candidate
                except ValueError:
                    parsed = {}
            elif isinstance(content, dict):
                parsed = content
            results.append({"name": name, "result": parsed})
    return results


_MOCK_SYNONYMS: tuple[tuple[str, str], ...] = (
    ("驾驶", "汽车"),
    ("开车", "汽车"),
    ("赛车", "汽车"),
    ("竞速", "汽车"),
    ("警车", "警车"),
    ("太空", "太空"),
    ("星际", "太空"),
    ("宇宙", "太空"),
    ("飞船", "飞船"),
    ("地牢", "地牢"),
    ("地下城", "地牢"),
    ("冒险", "冒险"),
    ("骑士", "骑士"),
    ("怪物", "enemy"),
    ("敌人", "enemy"),
    ("萌宠", "萌宠"),
    ("宠物", "萌宠"),
    ("可爱", "萌宠"),
)


def _extract_attached_asset_ids(text: str) -> list[str]:
    match = re.search(r"\[用户引用了素材[^:\]]*[:：]\s*([^\]]+)\]", text)
    if not match:
        return []
    ids: list[str] = []
    for part in re.split(r"[、,，]", match.group(1)):
        aid = re.split(r"[（(]", part.strip(), maxsplit=1)[0].strip()
        if aid and aid not in ids:
            ids.append(aid)
    return ids


def _extract_search_query(text: str) -> str:
    cleaned = text.split("\n\n[用户引用了素材")[0].strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    matches: list[tuple[int, int, str]] = []
    try:
        from . import assets as assets_mod

        items = assets_mod._builtin_items()
    except Exception:  # noqa: BLE001 - mock search must never fail on catalog issues
        items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in ("zh_name", "id", "name"):
            term = str(item.get(key) or "").strip()
            if len(term) >= 2 and term.lower() in lowered:
                matches.append((len(term), 3, term))
        tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        for tag in tags:
            term = str(tag or "").strip()
            if len(term) >= 2 and term.lower() in lowered:
                matches.append((len(term), 1, term))
    for trigger, term in _MOCK_SYNONYMS:
        if trigger in cleaned:
            matches.append((len(trigger), 2, term))
    if matches:
        matches.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
        return matches[0][2]
    tokens = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+", cleaned)
    prefixes = (
        "请帮我做一个",
        "帮我做一个",
        "帮我设计一个",
        "请设计一个",
        "做一个",
        "设计一个",
        "创建一个",
        "生成一个",
        "请",
        "帮我",
    )
    for token in tokens:
        candidate = token
        for prefix in prefixes:
            if candidate.startswith(prefix):
                candidate = candidate[len(prefix) :]
                break
        for suffix in ("小游戏", "游戏", "场景", "的"):
            if candidate.endswith(suffix) and len(candidate) > len(suffix):
                candidate = candidate[: -len(suffix)]
        candidate = candidate.strip()
        if candidate:
            return candidate[:12]
    return cleaned[:12]


def _mock_chat(messages: list[dict[str, Any]]) -> dict[str, Any]:
    from . import skills as skills_mod

    system_text = "\n".join(
        str(message.get("content") or "")
        for message in messages
        if message.get("role") == "system"
    )
    turn_start = -1
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") == "user":
            text = str(message.get("content") or "")
            if not text.startswith(_MOCK_QA_PREFIX):
                turn_start = index
                break
    if turn_start < 0:
        user_text = ""
        turn: list[dict[str, Any]] = []
        user_message: dict[str, Any] = {}
    else:
        user_message = messages[turn_start] if isinstance(messages[turn_start], dict) else {}
        user_text = str(user_message.get("content") or "")
        turn = messages[turn_start + 1 :]
    results = _mock_tool_results(turn)
    result_by_name: dict[str, list[dict[str, Any]]] = {}
    for item in results:
        result_by_name.setdefault(item["name"], []).append(item["result"])

    text = ""
    tool_calls: list[dict[str, Any]] = []
    compact = " ".join(user_text.split("\n\n[用户引用了素材")[0].split())
    attached_asset_ids = _extract_attached_asset_ids(user_text)
    has_reference_image = bool(user_message.get("images")) or (
        "用户为本项目提供了参考图" in system_text
    )

    plan_results = result_by_name.get("propose_plan") or []
    if plan_results:
        plan_result = plan_results[-1]
        plan_data = plan_result.get("data") if isinstance(plan_result.get("data"), dict) else {}
        feedback = str(plan_data.get("feedback") or "").strip()
        action = str(plan_data.get("action") or "")
        if plan_result.get("ok") is False and plan_data.get("cancelled"):
            text = "任务已停止。"
        elif plan_data.get("approved") is False and (action == "revise" or feedback):
            prev_title = str(plan_data.get("title") or compact[:18] or "新游戏方案").strip()
            prev_pitch = str(
                plan_data.get("pitch")
                or compact[:240]
                or "一个可在浏览器直接试玩的 3D 小游戏。"
            ).strip()
            prev_hero = plan_data.get("hero") or "knight"
            raw_kit = plan_data.get("kit")
            prev_kit = [str(item) for item in raw_kit] if isinstance(raw_kit, list) else []
            raw_flavors = plan_data.get("flavors")
            prev_flavors = (
                [str(item) for item in raw_flavors]
                if isinstance(raw_flavors, list) and raw_flavors
                else ["经典冒险", "极速竞速", "太空探索"]
            )
            try:
                prev_credits = int(plan_data.get("estimated_credits") or 0)
            except (TypeError, ValueError):
                prev_credits = 0
            revised_title = f"{prev_title} · {feedback[:18]}"[:80]
            revised_pitch = f"根据你的反馈「{feedback}」调整：{prev_pitch}"
            text = "好的，已根据你的反馈调整方案，请确认修订版。"
            tool_calls = [
                {
                    "id": f"mock_plan_revise_{len(plan_results) + 1}",
                    "name": "propose_plan",
                    "arguments": {
                        "title": revised_title,
                        "pitch": revised_pitch,
                        "hero": prev_hero,
                        "kit": prev_kit,
                        "flavors": prev_flavors,
                        "estimated_credits": prev_credits,
                    },
                }
            ]
        elif plan_data.get("approved") is False:
            text = "好的，已取消这个方案。你可以告诉我新的方向或风格，我再重新规划。"
        else:
            build_results = result_by_name.get("build_and_verify") or []
            if build_results:
                last_build = build_results[-1]
                build_data = last_build.get("data") if isinstance(last_build.get("data"), dict) else {}
                if last_build.get("ok"):
                    text = (
                        "已完成构建并通过验证，Web 预览已更新，可以在右侧 3D 舞台试玩。"
                        "如果还想调整玩法、镜头或素材，直接告诉我即可。"
                    )
                else:
                    errors = build_data.get("errors") or []
                    detail = "；".join(str(err) for err in errors[:2]) or "未知错误"
                    text = f"构建验证未通过：{detail}。请检查工程文件后重试。"
            elif result_by_name.get("write_project_file") or result_by_name.get("patch_project_file"):
                text = "工程文件已更新，现在开始构建并验证。"
                tool_calls = [
                    {
                        "id": "mock_build_1",
                        "name": "build_and_verify",
                        "arguments": {"export_web": True},
                    }
                ]
            else:
                text = "方案已确认，开始写入工程改动。"
                tool_calls = [
                    {
                        "id": "mock_write_1",
                        "name": "write_project_file",
                        "arguments": {
                            "path": "agent_note.txt",
                            "content": "Generated by Meshloom mock agent.\n",
                        },
                    }
                ]
    else:
        if not results:
            text = "我先加载相关技能并检索可用的 3D 素材库。"
            available = skills_mod.list_skills()
            if available:
                tool_calls.append(
                    {
                        "id": "mock_skill_1",
                        "name": "load_skill",
                        "arguments": {"name": available[0]["name"]},
                    }
                )
            search_query = _extract_search_query(user_text) or compact[:40]
            tool_calls.append(
                {
                    "id": "mock_search_1",
                    "name": "search_assets",
                    "arguments": {"query": search_query},
                }
            )
        else:
            hero = "knight"
            kit: list[str] = []
            search_results = result_by_name.get("search_assets") or []
            for search_result in reversed(search_results):
                data = search_result.get("data") if isinstance(search_result.get("data"), dict) else {}
                assets = data.get("assets") if isinstance(data.get("assets"), list) else []
                if assets:
                    hero = str(assets[0].get("id") or hero)
                    kit = [str(item.get("id")) for item in assets[:3] if isinstance(item, dict)]
                    break
            if attached_asset_ids:
                hero = attached_asset_ids[0]
                kit = attached_asset_ids + [item for item in kit if item not in attached_asset_ids]
            elif has_reference_image:
                hero = "参考图 → Meshy 3D"
            title = compact[:18] if compact else "星际冒险"
            pitch = compact[:240] or "一个可在浏览器直接试玩的 3D 小游戏。"
            if has_reference_image and not attached_asset_ids:
                if compact in ("", "请参考这张图片。"):
                    title = "参考图定制 3D 方案"
                pitch = (pitch + "（将基于参考图生成专属 3D 模型）")[:240]
            text = "根据你的需求，我整理了一个初步方案，请确认方向。"
            tool_calls = [
                {
                    "id": "mock_plan_1",
                    "name": "propose_plan",
                    "arguments": {
                        "title": title,
                        "pitch": pitch,
                        "hero": hero,
                        "kit": kit,
                        "flavors": ["经典冒险", "极速竞速", "太空探索"],
                        "estimated_credits": 0,
                    },
                }
            ]
    total_chars = sum(len(str(message.get("content") or "")) for message in messages)
    prompt_tokens = max(20, total_chars // 4)
    completion_tokens = max(20, len(text) // 2 + 20 * len(tool_calls))
    return {
        "text": text,
        "tool_calls": tool_calls,
        "usage": _usage_dict(prompt_tokens, completion_tokens),
        "stop_reason": "tool_use" if tool_calls else "end_turn",
    }


class LLMClient:
    """Synchronous + async tool-use client for OpenAI-compatible and Anthropic APIs."""

    def __init__(self, settings: dict[str, Any], timeout: float = 180.0) -> None:
        self.settings = dict(settings)
        self.timeout = timeout
        protocol = str(self.settings.get("llm_protocol") or "openai").lower()
        self.protocol = "mock" if is_mock() else protocol

    @classmethod
    def from_data_dir(cls, data_dir: Any, timeout: float = 180.0) -> LLMClient:
        return cls(config.get_settings(data_dir, redact=False), timeout=timeout)

    def _build_request(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, max_tokens: int
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        system_text, rest = _extract_system(messages)
        model = str(self.settings.get("llm_model") or config.DEFAULT_SETTINGS["llm_model"])
        base_url = str(self.settings.get("llm_base_url") or config.DEFAULT_SETTINGS["llm_base_url"])
        api_key = str(self.settings.get("llm_api_key") or "")
        if not api_key:
            raise LLMError("尚未配置 LLM API Key，请先在设置中填写")
        if self.protocol == "anthropic":
            url = _anthropic_url(base_url)
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            payload: dict[str, Any] = {
                "model": model,
                "max_tokens": int(max_tokens),
                "messages": _to_anthropic_messages(rest),
            }
            if system_text:
                payload["system"] = system_text
            anthropic_tools = _to_anthropic_tools(tools)
            if anthropic_tools:
                payload["tools"] = anthropic_tools
            return url, headers, payload
        url = _openai_url(base_url)
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        converted = _to_openai_messages(rest)
        if system_text:
            converted.insert(0, {"role": "system", "content": system_text})
        payload = {
            "model": model,
            "messages": converted,
            "max_tokens": int(max_tokens),
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools:
            payload["tools"] = openai_tools
        return url, headers, payload

    def _parse(self, data: Any) -> dict[str, Any]:
        if self.protocol == "anthropic":
            return _parse_anthropic(data)
        return _parse_openai(data)

    def _check_error(self, status_code: int, text: str) -> None:
        if status_code >= 400:
            detail = (text or "").strip()[:500]
            raise LLMError(f"LLM 请求失败（{status_code}）：{detail}")

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 32768,
    ) -> dict[str, Any]:
        if self.protocol == "mock":
            return _mock_chat(messages)
        url, headers, payload = self._build_request(messages, tools, max_tokens)
        if self.protocol == "openai":
            stream_payload = {**payload, "stream": True}
            timeout_cfg = httpx.Timeout(connect=15.0, write=30.0, read=75.0, pool=15.0)
            client_opts = _llm_client_kwargs(url)
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    with httpx.Client(timeout=timeout_cfg, **client_opts) as client:
                        with client.stream("POST", url, headers=headers, json=stream_payload) as response:
                            if response.status_code >= 400:
                                body_text = response.read().decode("utf-8", errors="replace")
                                self._check_error(response.status_code, body_text)
                            ctype = (response.headers.get("content-type") or "").lower()
                            if "text/event-stream" in ctype:
                                return _parse_openai_sse_lines(response.iter_lines())
                            body_bytes = response.read()
                    try:
                        data = json.loads(body_bytes.decode("utf-8"))
                    except ValueError:
                        raise LLMError("LLM 返回了无法解析的响应") from None
                    return self._parse(data)
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt == 0:
                        continue
                    raise LLMError(f"无法连接 LLM 服务：{last_exc}") from None
            raise LLMError(f"无法连接 LLM 服务：{last_exc}")
        try:
            with httpx.Client(timeout=self.timeout, **_llm_client_kwargs(url)) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"无法连接 LLM 服务：{exc}") from None
        self._check_error(response.status_code, response.text)
        try:
            data = response.json()
        except ValueError:
            raise LLMError("LLM 返回了无法解析的响应") from None
        return self._parse(data)

    async def achat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 16384,
    ) -> dict[str, Any]:
        if self.protocol == "mock":
            return _mock_chat(messages)
        url, headers, payload = self._build_request(messages, tools, max_tokens)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, **_llm_client_kwargs(url)) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"无法连接 LLM 服务：{exc}") from None
        self._check_error(response.status_code, response.text)
        try:
            data = response.json()
        except ValueError:
            raise LLMError("LLM 返回了无法解析的响应") from None
        return self._parse(data)
