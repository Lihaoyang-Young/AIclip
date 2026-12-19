"""DashScope async video generation adapter with explicit capability limits."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import requests

from core.filesystem import io_path
from server.config import Settings
from server.generation_models import ProviderCapability, ProviderCapabilityResponse
from server.services import ServiceError

_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,160}$")


@dataclass(frozen=True, slots=True)
class ProviderSubmission:
    task_id: str
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderResult:
    task_id: str
    status: str
    video_url: str | None = None
    request_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None


class DashscopeGenerationProvider:
    """Small HTTP adapter; timeout after submit is never an automatic retry."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def _allowed_endpoint(url: str, *, loopback: bool, download: bool = False) -> None:
        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower()
            production = parsed.scheme == "https" and (
                host == "dashscope.aliyuncs.com"
                or host.endswith(".maas.aliyuncs.com")
                or (download and (host == "aliyuncs.com" or host.endswith(".aliyuncs.com")))
            )
            local = loopback and parsed.scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}
            if not parsed.hostname or parsed.username or parsed.password or not (production or local):
                raise ValueError("forbidden provider endpoint")
        except (ValueError, UnicodeError) as exc:
            raise ServiceError(503, "provider_url_forbidden", "生成服务地址不在允许范围") from exc

    def _key(self, url: str) -> str:
        self._allowed_endpoint(url, loopback=self.settings.provider_allow_loopback)
        if not self.settings.dashscope_api_key:
            raise ServiceError(503, "provider_not_configured", "视频生成服务尚未配置")
        return self.settings.dashscope_api_key

    def capabilities(self) -> ProviderCapabilityResponse:
        model = self.settings.generation_model
        if model.endswith("-t2v"):
            modes = ["text_to_video"]
            transport = "not_required"
        elif model.endswith("-i2v") or model.endswith("-i2v-flash"):
            modes = ["image_to_video"]
            transport = "unavailable"
        elif "kf2v" in model:
            modes = ["first_last_frame"]
            transport = "unavailable"
        else:
            modes = []
            transport = "unavailable"
        notes = [
            "能力来自模型配置与官方接口契约，当前账号/区域仍需真实验证",
            "cancel未验证；本地取消不代表远端停止或费用已确定",
        ]
        if transport == "unavailable" and modes:
            notes.append("本地参考Asset的安全传输尚未配置，图生/首尾帧提交前拒绝")
        return ProviderCapabilityResponse(providers=[ProviderCapability(
            provider="dashscope", model=model,
            configured=bool(self.settings.dashscope_api_key), modes=modes,
            min_duration_us=2_000_000, max_duration_us=15_000_000,
            sizes=["1280*720", "720*1280", "960*960"], async_submit=True,
            query=True, cancel=False, reference_transport=transport, notes=notes,
        )])

    def submit(self, request: dict[str, Any], references: list[str]) -> ProviderSubmission:
        mode = request["mode"]
        capability = self.capabilities().providers[0]
        if mode not in capability.modes:
            raise ServiceError(422, "generation_capability_unsupported", "当前模型不支持此生成方式")
        if mode != "text_to_video" and capability.reference_transport == "unavailable":
            raise ServiceError(
                422, "generation_reference_unavailable",
                "当前Provider尚未配置受控参考图传输，未提交生成",
            )
        endpoint = self.settings.generation_api_url
        key = self._key(endpoint)
        input_data: dict[str, Any] = {"prompt": request["prompt"]}
        if request.get("negative_prompt"):
            input_data["negative_prompt"] = request["negative_prompt"]
        if mode == "image_to_video":
            input_data["img_url"] = references[0]
        elif mode == "first_last_frame":
            input_data["first_frame_url"], input_data["last_frame_url"] = references
        body = {
            "model": self.settings.generation_model,
            "input": input_data,
            "parameters": {
                "size": request["size"], "duration": request["duration_us"] // 1_000_000,
                "prompt_extend": False, "shot_type": "single", "watermark": True,
            },
        }
        try:
            response = requests.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {key}", "Content-Type": "application/json",
                    "X-DashScope-Async": "enable",
                },
                json=body, timeout=self.settings.analysis_timeout_s, allow_redirects=False,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise ServiceError(
                504, "generation_submit_unknown",
                "提交结果未知，可能已产生费用；请先核对Provider，不要重复提交",
            ) from exc
        except requests.RequestException as exc:
            raise ServiceError(502, "generation_submit_failed", "生成服务提交失败") from exc
        if response.status_code != 200:
            raise ServiceError(502, "generation_submit_failed", "生成服务拒绝了本次请求")
        try:
            payload = response.json()
            task_id = payload["output"]["task_id"]
            request_id = payload.get("request_id")
            if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
                raise ValueError("invalid task id")
            if request_id is not None and not isinstance(request_id, str):
                raise ValueError("invalid request id")
        except (ValueError, KeyError, TypeError) as exc:
            raise ServiceError(
                502, "generation_submit_unknown",
                "生成服务响应缺少有效任务ID；请先对账，不要重复提交",
            ) from exc
        return ProviderSubmission(task_id=task_id, request_id=request_id)

    def query(self, task_id: str) -> ProviderResult:
        if not _TASK_ID.fullmatch(task_id):
            raise ServiceError(422, "provider_task_invalid", "Provider任务ID无效")
        base = self.settings.generation_query_base_url.rstrip("/") + "/"
        url = base + quote(task_id, safe="")
        key = self._key(url)
        try:
            response = requests.get(
                url, headers={"Authorization": f"Bearer {key}"},
                timeout=self.settings.analysis_timeout_s, allow_redirects=False,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise ServiceError(
                504, "generation_query_unknown", "查询结果未知，请稍后对账，不会重新生成",
                retryable=True,
            ) from exc
        except requests.RequestException as exc:
            raise ServiceError(502, "generation_query_failed", "生成任务查询失败", retryable=True) from exc
        if response.status_code != 200:
            raise ServiceError(502, "generation_query_failed", "生成任务查询失败", retryable=True)
        try:
            payload = response.json()
            output = payload["output"]
            returned_id = output["task_id"]
            status = output["task_status"]
            if returned_id != task_id or not isinstance(status, str):
                raise ValueError("task mismatch")
            usage = payload.get("usage") or {}
            if not isinstance(usage, dict):
                raise ValueError("invalid usage")
            video_url = output.get("video_url")
            if video_url is not None and not isinstance(video_url, str):
                raise ValueError("invalid video url")
            code = output.get("code")
            return ProviderResult(
                task_id=task_id, status=status, video_url=video_url,
                request_id=payload.get("request_id"), usage=usage,
                error_code=str(code) if code is not None else None,
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ServiceError(502, "generation_query_invalid", "生成服务返回了无法识别的任务状态") from exc

    def download(self, url: str, target: Path) -> None:
        self._allowed_endpoint(url, loopback=self.settings.provider_allow_loopback, download=True)
        path = io_path(target)
        try:
            with requests.get(
                url, stream=True, timeout=self.settings.analysis_timeout_s,
                allow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise ServiceError(502, "generation_download_failed", "候选视频下载失败", retryable=True)
                length = response.headers.get("Content-Length")
                if length and int(length) > self.settings.max_upload_bytes:
                    raise ServiceError(413, "generation_media_too_large", "候选视频超过大小限制")
                with path.open("xb") as output:
                    size = 0
                    for chunk in response.iter_content(1024 * 1024):
                        if not chunk:
                            continue
                        size += len(chunk)
                        if size > self.settings.max_upload_bytes:
                            raise ServiceError(413, "generation_media_too_large", "候选视频超过大小限制")
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
        except ServiceError:
            path.unlink(missing_ok=True)
            raise
        except (requests.RequestException, OSError, ValueError) as exc:
            path.unlink(missing_ok=True)
            raise ServiceError(502, "generation_download_failed", "候选视频下载失败", retryable=True) from exc

    def cancel(self, task_id: str) -> None:
        raise ServiceError(409, "provider_cancel_unsupported", "当前Provider取消能力未验证，请查询远端状态")
