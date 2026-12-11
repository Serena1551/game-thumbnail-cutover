"""Game image migration path: upload, resize, and serve one player asset."""

from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    """A business response from Infrai."""

    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class PlayerAsset:
    asset_id: str
    filename: str
    content: bytes


@dataclass(frozen=True)
class LiveEvent:
    event_id: str
    thumbnail_key: str


@dataclass(frozen=True)
class ModerationQueue:
    queue_id: str


@dataclass(frozen=True)
class ThumbnailRequest:
    asset: PlayerAsset
    event: LiveEvent
    queue: ModerationQueue


def thumbnail_dimensions(width: int, height: int) -> tuple[int, int, str]:
    """Choose the stable game-card target and crop policy."""
    if width <= 0 or height <= 0:
        raise ValueError("asset dimensions must be positive")
    return 320, 180, "cover"


class InfraiClient:
    def __init__(self, key: str, base_url: str, opener=urlopen):
        self.key = key
        self.base_url = base_url.rstrip("/")
        self.opener = opener

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            f"{self.base_url}{path}",
            data=payload,
            method=method,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
        )
        for attempt in range(4):
            try:
                with self.opener(request) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                envelope = json.loads(error.read().decode("utf-8"))
            except URLError as error:
                raise InfraiError("transport", str(error.reason), 0) from error

            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                if status == 429 and attempt < 3:
                    retry_after = response.headers.get("Retry-After", "") if "response" in locals() else ""
                    delay = float(retry_after) if retry_after.isdigit() else 2**attempt
                    time.sleep(delay)
                    continue
                raise InfraiError(error.get("code", "request_rejected"), error, status)
            return envelope
        raise InfraiError("rate_limited", "retry budget exhausted", 429)


def create_thumbnail(client: InfraiClient, request: ThumbnailRequest) -> str:
    uploaded = client.request(
        "POST",
        "/v1/image/upload",
        {"file": base64.b64encode(request.asset.content).decode("ascii"), "filename": request.asset.filename},
    )
    image = {"image_id": uploaded["data"]["image_id"]}
    try:
        width, height, fit = thumbnail_dimensions(640, 360)
        resized = client.request(
            "POST",
            "/v1/image/resize",
            {"image": image, "width": width, "height": height, "fit": fit, "enlarge": False, "format": "webp", "store": False},
        )
    finally:
        client.request("DELETE", f"/v1/image/delete/{image['image_id']}")
    client.request("POST", "/v1/storage/bucket/create", {"name": "game-thumbnails"})
    object_path = f"/v1/storage/object/presign/game-thumbnails/{request.event.thumbnail_key}"
    if not resized.get("data"):
        raise InfraiError("missing_thumbnail", resized, 200)
    with client.opener(resized["data"]["url"]) as response:
        thumbnail = response.read()
    upload = client.request(
        "POST", object_path,
        {"op": "put", "content_type": "image/webp", "expires_seconds": 300},
    )["data"]
    with client.opener(Request(
        upload["url"], data=thumbnail, method=upload["method"],
        headers=upload.get("headers") or {},
    )) as response:
        response.read()
    signed = client.request(
        "POST",
        object_path,
        {"op": "get", "expires_seconds": 900, "response_disposition": "inline"},
    )
    return signed["data"]["url"]


def main() -> None:
    key = os.environ["INFRAI_API_KEY"]
    base_url = os.environ.get("INFRAI_BASE_URL", "https://api.infrai.cc")
    request = ThumbnailRequest(
        PlayerAsset(
            "player-42",
            "avatar.png",
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
            ),
        ),
        LiveEvent("spring-finals", "player-42.webp"),
        ModerationQueue("new-player-assets"),
    )
    print(create_thumbnail(InfraiClient(key, base_url), request))


if __name__ == "__main__":
    main()
