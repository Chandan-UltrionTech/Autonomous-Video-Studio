"""Capability-driven adapters for direct AI video generation (Gemini Omni, Veo, Runway)."""

from __future__ import annotations

import base64
import ipaddress
import socket
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from studio import spending

from .http import GEMINI, ProviderError, path_segment, request

RUNWAY_ORIGIN = "https://api.dev.runwayml.com/v1"
RUNWAY_VERSION = "2024-11-06"
_MAX_VIDEO_DOWNLOAD_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True)
class VideoModelCapabilities:
    model_id: str
    label: str
    operations: tuple[str, ...]
    durations_seconds: tuple[int, ...]
    aspect_ratios: tuple[str, ...]
    resolutions: tuple[str, ...]
    fps: int
    max_references: int
    supports_audio: bool
    cost_per_second_usd: float | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "label": self.label,
            "operations": list(self.operations),
            "durations_seconds": list(self.durations_seconds),
            "aspect_ratios": list(self.aspect_ratios),
            "resolutions": list(self.resolutions),
            "fps": self.fps,
            "max_references": self.max_references,
            "supports_audio": self.supports_audio,
            "cost_per_second_usd": self.cost_per_second_usd,
            "notes": self.notes,
        }


def _video_http_client(provider_id: str, credentials: dict) -> httpx.Client:
    key = credentials.get("api_key")
    if not isinstance(key, str) or not key.strip():
        raise ProviderError("Configure the video provider API key in Connections.", "AUTH_REQUIRED")
    if not key.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in key):
        raise ProviderError("The configured API key is malformed.", "AUTH_REQUIRED")
    if provider_id in {"gemini_omni", "veo"}:
        return spending.http_client(
            base_url=GEMINI,
            headers={"x-goog-api-key": key},
            timeout=httpx.Timeout(120, connect=10),
            follow_redirects=False,
            trust_env=False,
        )
    if provider_id == "runway":
        return spending.http_client(
            base_url=RUNWAY_ORIGIN,
            headers={"Authorization": f"Bearer {key}", "X-Runway-Version": RUNWAY_VERSION},
            timeout=httpx.Timeout(120, connect=10),
            follow_redirects=False,
            trust_env=False,
        )
    raise ProviderError(f"Unsupported video generation provider: {provider_id}", "UNSUPPORTED_CAPABILITY")


def _validate_download_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ProviderError("Refused non-HTTPS media output URL.", "UNSAFE_PROVIDER_CONFIGURATION")
    host = parsed.hostname.strip().lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
        raise ProviderError("Refused local/internal media download URL.", "UNSAFE_PROVIDER_CONFIGURATION")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return
    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ProviderError("Refused private-network media download URL.", "UNSAFE_PROVIDER_CONFIGURATION")


def _download_bytes(url: str, *, headers: dict[str, str] | None = None, http: httpx.Client | None = None) -> bytes:
    _validate_download_url(url)
    owns = http is None
    client_inst = http or spending.http_client(timeout=httpx.Timeout(120, connect=10), follow_redirects=False, trust_env=False)
    try:
        with client_inst.stream("GET", url, headers=headers or {}) as response:
            if not response.is_success:
                raise ProviderError(f"Media download failed (HTTP {response.status_code}).", "PROVIDER_UNAVAILABLE", True)
            chunks = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                chunks.extend(chunk)
                if len(chunks) > _MAX_VIDEO_DOWNLOAD_BYTES:
                    raise ProviderError("Generated media exceeds 128 MiB limit.", "ARTIFACT_TOO_LARGE")
            return bytes(chunks)
    except httpx.RequestError as exc:
        raise ProviderError(f"Media download error: {exc}", "PROVIDER_UNAVAILABLE", True) from None
    finally:
        if owns:
            client_inst.close()


class VideoGenerationProvider(Protocol):
    provider_id: str
    label: str
    documentation_url: str
    models: dict[str, VideoModelCapabilities]

    def probe(self, credentials: dict) -> dict[str, Any]: ...

    def validate_request(self, model_id: str, operation_type: str, params: dict[str, Any]) -> VideoModelCapabilities: ...

    def estimate_cost(self, model_id: str, duration_seconds: int) -> tuple[float | None, str]: ...

    def submit(
        self,
        credentials: dict,
        model_id: str,
        operation_type: str,
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]: ...

    def poll(self, credentials: dict, remote_operation_id: str, model_id: str) -> dict[str, Any]: ...

    def download_output(self, credentials: dict, poll_result: dict[str, Any]) -> bytes: ...

    def cancel(self, credentials: dict, remote_operation_id: str) -> bool: ...


@dataclass
class _BaseVideoAdapter:
    provider_id: str
    label: str
    documentation_url: str
    models: dict[str, VideoModelCapabilities] = field(default_factory=dict)

    def validate_request(self, model_id: str, operation_type: str, params: dict[str, Any]) -> VideoModelCapabilities:
        cap = self.models.get(model_id)
        if cap is None:
            raise ProviderError(f"Model '{model_id}' is not supported on {self.label}.", "UNSUPPORTED_CAPABILITY")
        if operation_type not in cap.operations:
            raise ProviderError(
                f"Operation '{operation_type}' is not supported by {model_id}.",
                "UNSUPPORTED_CAPABILITY",
            )
        duration = int(params.get("duration_seconds") or cap.durations_seconds[0])
        if duration not in cap.durations_seconds:
            raise ProviderError(
                f"Duration {duration}s is not supported by {model_id}. Supported: {list(cap.durations_seconds)}.",
                "UNSUPPORTED_MODEL_SETTING",
            )
        aspect = str(params.get("aspect_ratio") or "9:16")
        if aspect not in cap.aspect_ratios:
            raise ProviderError(
                f"Aspect ratio {aspect} is not supported by {model_id}.",
                "UNSUPPORTED_MODEL_SETTING",
            )
        resolution = str(params.get("resolution") or cap.resolutions[0])
        if resolution not in cap.resolutions:
            raise ProviderError(
                f"Resolution {resolution} is not supported by {model_id}.",
                "UNSUPPORTED_MODEL_SETTING",
            )
        refs = params.get("reference_images") or []
        if len(refs) > cap.max_references:
            raise ProviderError(
                f"{model_id} supports at most {cap.max_references} reference image(s).",
                "UNSUPPORTED_MODEL_SETTING",
            )
        return cap

    def estimate_cost(self, model_id: str, duration_seconds: int) -> tuple[float | None, str]:
        cap = self.models.get(model_id)
        if not cap or cap.cost_per_second_usd is None:
            return None, "unavailable"
        return round(cap.cost_per_second_usd * duration_seconds, 6), "estimated"


class GeminiOmniAdapter(_BaseVideoAdapter):
    def __init__(self):
        super().__init__(
            provider_id="gemini_omni",
            label="Google Gemini Omni",
            documentation_url="https://docs.cloud.google.com/gemini/platform/models/gemini/omni-1-2-flash",
            models={
                "gemini-omni-1.2-flash": VideoModelCapabilities(
                    model_id="gemini-omni-1.2-flash",
                    label="Gemini Omni 1.2 Flash",
                    operations=("text_to_video", "image_to_video", "reference_to_video", "video_edit", "video_extend", "upscale"),
                    durations_seconds=(4, 5, 6, 8, 10, 12, 15),
                    aspect_ratios=("9:16", "16:9", "1:1"),
                    resolutions=("720p", "1080p"),
                    fps=24,
                    max_references=3,
                    supports_audio=True,
                    cost_per_second_usd=0.05,
                    notes="Interactions API v1beta asynchronous generation & conversational video editing.",
                ),
            },
        )

    def probe(self, credentials: dict) -> dict[str, Any]:
        with _video_http_client(self.provider_id, credentials) as http:
            model_id = path_segment(credentials.get("model") or "gemini-omni-1.2-flash", "model")
            info, _ = request(http, "GET", f"models/{model_id}")
            name = str(info.get("name") or model_id).removeprefix("models/")
        return {"models": [name], "entitled": True}

    def submit(
        self,
        credentials: dict,
        model_id: str,
        operation_type: str,
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self.validate_request(model_id, operation_type, params)
        prompt = str(params.get("prompt") or "").strip()
        if not prompt:
            raise ProviderError("A text prompt or edit instruction is required.", "SPEC_INVALID")
        parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for ref in params.get("reference_images") or []:
            parts.append({"type": "image", "mime_type": ref.get("mime", "image/png"), "data": ref["base64"]})
        if params.get("source_video_base64"):
            parts.append({"type": "video", "mime_type": "video/mp4", "data": params["source_video_base64"]})
        payload: dict[str, Any] = {
            "model": model_id,
            "input": parts,
            "background": True,
            "store": True,
            "generation_config": {
                "aspect_ratio": params.get("aspect_ratio", "9:16"),
                "duration_seconds": int(params.get("duration_seconds") or 6),
                "resolution": params.get("resolution", "720p"),
                "operation": operation_type,
            },
        }
        if params.get("previous_interaction_id"):
            payload["previous_interaction_id"] = path_segment(params["previous_interaction_id"], "interaction ID")
        with _video_http_client(self.provider_id, credentials) as http:
            resp, req_id = request(
                http,
                "POST",
                "interactions",
                json=payload,
                headers={"X-Client-Request-Id": idempotency_key},
                ambiguous=True,
            )
        remote_id = resp.get("id") or resp.get("name")
        if not remote_id:
            raise ProviderError("Gemini Omni did not return an interaction ID.", "REMOTE_SUBMISSION_UNKNOWN")
        return {"remote_operation_id": str(remote_id), "request_id": req_id, "raw_status": resp.get("status", "in_progress")}

    def poll(self, credentials: dict, remote_operation_id: str, model_id: str) -> dict[str, Any]:
        clean = remote_operation_id.lstrip("/")
        path = clean if clean.startswith("interactions/") else f"interactions/{path_segment(clean, 'interaction ID')}"
        with _video_http_client(self.provider_id, credentials) as http:
            resp, _ = request(http, "GET", path)
        raw_status = str(resp.get("status") or "in_progress").lower()
        if raw_status in {"failed", "error"}:
            err = (resp.get("error") or {}).get("message") or "Gemini Omni interaction failed."
            return {"state": "failed", "error": str(err)}
        if raw_status in {"cancelled", "canceled"}:
            return {"state": "canceled"}
        if raw_status not in {"completed", "succeeded", "done"}:
            return {"state": "running", "raw_status": raw_status}

        usage_meta = resp.get("usage") or {}
        cost = usage_meta.get("total_cost_usd")
        return {
            "state": "completed_externally",
            "output_video_base64": (resp.get("output_video") or {}).get("data") or resp.get("video_base64"),
            "output_url": (resp.get("output_video") or {}).get("uri") or resp.get("output_uri"),
            "provider_cost_usd": float(cost) if isinstance(cost, (int, float)) else None,
            "usage": usage_meta,
        }

    def download_output(self, credentials: dict, poll_result: dict[str, Any]) -> bytes:
        b64 = poll_result.get("output_video_base64")
        if isinstance(b64, str) and b64:
            return base64.b64decode(b64)
        url = poll_result.get("output_url")
        if isinstance(url, str) and url:
            if url.startswith(GEMINI):
                rel = url[len(GEMINI):].lstrip("/")
                with _video_http_client(self.provider_id, credentials) as http:
                    raw, _ = request(http, "GET", rel, binary=True, limit=_MAX_VIDEO_DOWNLOAD_BYTES)
                    return raw
            return _download_bytes(url, headers={"x-goog-api-key": credentials["api_key"]})
        raise ProviderError("Gemini Omni completed without a downloadable video output.", "ARTIFACT_MISSING")

    def cancel(self, credentials: dict, remote_operation_id: str) -> bool:
        clean = remote_operation_id.lstrip("/")
        path = clean if clean.startswith("interactions/") else f"interactions/{path_segment(clean, 'interaction ID')}"
        try:
            with _video_http_client(self.provider_id, credentials) as http:
                request(http, "DELETE", path)
            return True
        except ProviderError:
            return False


class VeoAdapter(_BaseVideoAdapter):
    def __init__(self):
        super().__init__(
            provider_id="veo",
            label="Google Veo",
            documentation_url="https://docs.cloud.google.com/gemini/platform/models/veo/3-1-generate",
            models={
                "veo-3.1-generate-preview": VideoModelCapabilities(
                    model_id="veo-3.1-generate-preview",
                    label="Veo 3.1 Generate",
                    operations=("text_to_video", "image_to_video", "reference_to_video"),
                    durations_seconds=(4, 6, 8),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p", "1080p", "4k"),
                    fps=24,
                    max_references=3,
                    supports_audio=True,
                    cost_per_second_usd=0.20,
                    notes="Supports 4s, 6s, or 8s clips at 24 fps with synchronized audio.",
                ),
                "veo-3.1-fast-generate-preview": VideoModelCapabilities(
                    model_id="veo-3.1-fast-generate-preview",
                    label="Veo 3.1 Fast",
                    operations=("text_to_video", "image_to_video"),
                    durations_seconds=(4, 6, 8),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p", "1080p", "4k"),
                    fps=24,
                    max_references=1,
                    supports_audio=True,
                    cost_per_second_usd=0.10,
                    notes="Fast 4s, 6s, or 8s generation at 24 fps.",
                ),
                "veo-3.1-lite-generate-preview": VideoModelCapabilities(
                    model_id="veo-3.1-lite-generate-preview",
                    label="Veo 3.1 Lite",
                    operations=("text_to_video", "image_to_video"),
                    durations_seconds=(4, 6, 8),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p", "1080p"),
                    fps=24,
                    max_references=1,
                    supports_audio=False,
                    cost_per_second_usd=0.04,
                    notes="Lower-cost 720p/1080p 24 fps clip generation.",
                ),
            },
        )

    def probe(self, credentials: dict) -> dict[str, Any]:
        with _video_http_client(self.provider_id, credentials) as http:
            resp, _ = request(http, "GET", "models")
            names = [
                str(m.get("name") or "").removeprefix("models/")
                for m in resp.get("models", [])
                if "veo" in str(m.get("name") or "").lower()
            ]
        if not names:
            raise ProviderError("API key lacks Veo model entitlement.", "API_PERMISSION_DENIED")
        return {"models": names, "entitled": True}

    def submit(
        self,
        credentials: dict,
        model_id: str,
        operation_type: str,
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self.validate_request(model_id, operation_type, params)
        prompt = str(params.get("prompt") or "").strip()
        if not prompt:
            raise ProviderError("A prompt is required for Veo generation.", "SPEC_INVALID")
        instance: dict[str, Any] = {"prompt": prompt}
        refs = params.get("reference_images") or []
        if refs:
            instance["image"] = {"bytesBase64Encoded": refs[0]["base64"], "mimeType": refs[0].get("mime", "image/png")}
        parameters = {
            "aspectRatio": params.get("aspect_ratio", "9:16"),
            "durationSeconds": int(params.get("duration_seconds") or 6),
            "resolution": params.get("resolution", "720p"),
        }
        with _video_http_client(self.provider_id, credentials) as http:
            resp, req_id = request(
                http,
                "POST",
                f"models/{path_segment(model_id, 'model')}:predictLongRunning",
                json={"instances": [instance], "parameters": parameters},
                headers={"X-Client-Request-Id": idempotency_key},
                ambiguous=True,
            )
        op_name = resp.get("name")
        if not op_name:
            raise ProviderError("Veo did not return an operation name.", "REMOTE_SUBMISSION_UNKNOWN")
        return {"remote_operation_id": str(op_name), "request_id": req_id, "raw_status": "running"}

    def poll(self, credentials: dict, remote_operation_id: str, model_id: str) -> dict[str, Any]:
        op_path = remote_operation_id.lstrip("/")
        with _video_http_client(self.provider_id, credentials) as http:
            resp, _ = request(http, "GET", op_path)
        if not resp.get("done"):
            return {"state": "running"}
        if resp.get("error"):
            return {"state": "failed", "error": str((resp["error"] or {}).get("message") or "Veo operation failed.")}
        videos = (resp.get("response") or {}).get("generatedVideos") or (resp.get("response") or {}).get("videos") or []
        first = videos[0] if videos else {}
        video_obj = first.get("video") or first
        return {
            "state": "completed_externally",
            "output_url": video_obj.get("uri"),
            "output_video_base64": video_obj.get("bytesBase64Encoded"),
            "provider_cost_usd": None,
        }

    def download_output(self, credentials: dict, poll_result: dict[str, Any]) -> bytes:
        b64 = poll_result.get("output_video_base64")
        if isinstance(b64, str) and b64:
            return base64.b64decode(b64)
        url = poll_result.get("output_url")
        if isinstance(url, str) and url:
            return _download_bytes(url, headers={"x-goog-api-key": credentials["api_key"]})
        raise ProviderError("Veo completed without a downloadable video URI.", "ARTIFACT_MISSING")

    def cancel(self, credentials: dict, remote_operation_id: str) -> bool:
        try:
            with _video_http_client(self.provider_id, credentials) as http:
                request(http, "POST", f"{remote_operation_id.lstrip('/')}:cancel", json={})
            return True
        except ProviderError:
            return False


class RunwayAdapter(_BaseVideoAdapter):
    def __init__(self):
        super().__init__(
            provider_id="runway",
            label="Runway",
            documentation_url="https://docs.dev.runwayml.com/guides/models/",
            models={
                "gen4_5": VideoModelCapabilities(
                    model_id="gen4_5",
                    label="Runway Gen-4.5",
                    operations=("text_to_video", "image_to_video"),
                    durations_seconds=(5, 10),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p", "1080p"),
                    fps=24,
                    max_references=1,
                    supports_audio=False,
                    cost_per_second_usd=0.12,
                    notes="Task outputs expire within 24-48h and are ingested immediately to durable storage.",
                ),
                "gen4_turbo": VideoModelCapabilities(
                    model_id="gen4_turbo",
                    label="Runway Gen-4 Turbo",
                    operations=("image_to_video",),
                    durations_seconds=(5, 10),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p",),
                    fps=24,
                    max_references=1,
                    supports_audio=False,
                    cost_per_second_usd=0.05,
                    notes="Image-to-video generation; requires an initial reference frame.",
                ),
                "aleph_2": VideoModelCapabilities(
                    model_id="aleph_2",
                    label="Runway Aleph 2.0",
                    operations=("video_to_video", "video_edit"),
                    durations_seconds=(5, 10),
                    aspect_ratios=("9:16", "16:9"),
                    resolutions=("720p", "1080p"),
                    fps=24,
                    max_references=1,
                    supports_audio=False,
                    cost_per_second_usd=0.15,
                    notes="Video-to-video transformation and generative editing.",
                ),
            },
        )

    def probe(self, credentials: dict) -> dict[str, Any]:
        with _video_http_client(self.provider_id, credentials) as http:
            resp, _ = request(http, "GET", "organization")
        return {"models": list(self.models), "entitled": True, "tier": resp.get("tier")}

    def submit(
        self,
        credentials: dict,
        model_id: str,
        operation_type: str,
        params: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self.validate_request(model_id, operation_type, params)
        prompt = str(params.get("prompt") or "").strip()
        if not prompt:
            raise ProviderError("A prompt is required for Runway generation.", "SPEC_INVALID")
        ratio = "720:1280" if params.get("aspect_ratio", "9:16") == "9:16" else "1280:720"
        if params.get("resolution") == "1080p":
            ratio = "1080:1920" if params.get("aspect_ratio", "9:16") == "9:16" else "1920:1080"
        payload: dict[str, Any] = {
            "model": model_id,
            "promptText": prompt,
            "duration": int(params.get("duration_seconds") or 5),
            "ratio": ratio,
        }
        endpoint = "text_to_video"
        refs = params.get("reference_images") or []
        if operation_type == "image_to_video":
            if not refs:
                raise ProviderError("Runway image_to_video requires a reference image.", "SPEC_INVALID")
            endpoint = "image_to_video"
            payload["promptImage"] = f"data:{refs[0].get('mime', 'image/png')};base64,{refs[0]['base64']}"
        elif operation_type in {"video_to_video", "video_edit"}:
            endpoint = "video_to_video"
            if not params.get("source_video_base64"):
                raise ProviderError("Runway video editing requires a source video.", "SPEC_INVALID")
            payload["videoUri"] = f"data:video/mp4;base64,{params['source_video_base64']}"
        with _video_http_client(self.provider_id, credentials) as http:
            resp, req_id = request(
                http,
                "POST",
                endpoint,
                json=payload,
                headers={"Idempotency-Key": idempotency_key},
                ambiguous=True,
            )
        task_id = resp.get("id")
        if not task_id:
            raise ProviderError("Runway did not return a task ID.", "REMOTE_SUBMISSION_UNKNOWN")
        return {"remote_operation_id": str(task_id), "request_id": req_id, "raw_status": "PENDING"}

    def poll(self, credentials: dict, remote_operation_id: str, model_id: str) -> dict[str, Any]:
        with _video_http_client(self.provider_id, credentials) as http:
            resp, _ = request(http, "GET", f"tasks/{path_segment(remote_operation_id, 'task ID')}")
        status = str(resp.get("status") or "PENDING").upper()
        if status == "FAILED":
            return {"state": "failed", "error": str(resp.get("failure") or "Runway task failed.")}
        if status in {"CANCELLED", "CANCELED"}:
            return {"state": "canceled"}
        if status != "SUCCEEDED":
            return {"state": "running", "raw_status": status}
        outputs = resp.get("output") or []
        return {
            "state": "completed_externally",
            "output_url": outputs[0] if outputs else None,
            "ephemeral_output": True,
            "provider_cost_usd": None,
        }

    def download_output(self, credentials: dict, poll_result: dict[str, Any]) -> bytes:
        url = poll_result.get("output_url")
        if not isinstance(url, str) or not url:
            raise ProviderError("Runway task succeeded without an output URL.", "ARTIFACT_MISSING")
        return _download_bytes(url)

    def cancel(self, credentials: dict, remote_operation_id: str) -> bool:
        try:
            with _video_http_client(self.provider_id, credentials) as http:
                request(http, "DELETE", f"tasks/{path_segment(remote_operation_id, 'task ID')}")
            return True
        except ProviderError:
            return False


VIDEO_GEN_ADAPTERS: dict[str, VideoGenerationProvider] = {
    "gemini_omni": GeminiOmniAdapter(),
    "veo": VeoAdapter(),
    "runway": RunwayAdapter(),
}


def get_video_gen_adapter(provider_id: str) -> VideoGenerationProvider:
    adapter = VIDEO_GEN_ADAPTERS.get(provider_id)
    if adapter is None:
        raise ProviderError(f"Unsupported video generation provider: {provider_id}", "UNSUPPORTED_CAPABILITY")
    return adapter
