#!/usr/bin/env python3
"""
ChangeImageTo MCP — wraps the public ChangeImageTo / self-hosted FastAPI image endpoints.

Set CHANGEIMAGETO_API_BASE to your origin (default: ChangeImageTo Cloud Run API URL).
Images can be: HTTPS URL, local file path, or data URL (data:image/...;base64,...).
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("changeimageto")

DEFAULT_BASE = "https://bgremover-backend-121350814881.us-central1.run.app"
USER_AGENT = (
    "ChangeImageTo-MCP/0.1 (+https://www.changeimageto.com; Model Context Protocol client)"
)


def _api_base() -> str:
    base = (os.environ.get("CHANGEIMAGETO_API_BASE") or DEFAULT_BASE).rstrip("/")
    return base


def _timeout() -> float:
    return float(os.environ.get("CHANGEIMAGETO_HTTP_TIMEOUT", "180"))


def _client() -> httpx.Client:
    headers = {"User-Agent": USER_AGENT}
    tok = os.environ.get("CHANGEIMAGETO_API_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return httpx.Client(
        timeout=_timeout(),
        headers=headers,
        follow_redirects=True,
    )


def _guess_filename(image_ref: str, default: str = "image.png") -> str:
    if image_ref.startswith("http://") or image_ref.startswith("https://"):
        path = urlparse(image_ref).path
        name = Path(path).name
        return name if name else default
    if image_ref.startswith("data:"):
        return default
    p = Path(image_ref)
    return p.name if p.name else default


def _guess_content_type(filename: str, body: bytes) -> str:
    ct, _ = mimetypes.guess_type(filename)
    if ct and ct.startswith("image/"):
        return ct
    if body.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG"):
        return "image/png"
    if body.startswith(b"GIF8"):
        return "image/gif"
    if body.startswith(b"RIFF") and b"WEBP" in body[:16]:
        return "image/webp"
    return "application/octet-stream"


def load_image_bytes(image: str) -> tuple[bytes, str, str]:
    """
    Load image from URL, file path, or data URL.
    Returns (raw_bytes, filename, content_type).
    """
    s = image.strip()
    if s.startswith("data:"):
        header, _, b64part = s.partition(",")
        if "base64" not in header:
            raise ValueError("Data URL must be base64-encoded")
        raw = base64.b64decode(b64part)
        name = "image.png"
        if ";" in header:
            mime = header[5:].split(";")[0].strip()
        else:
            mime = "image/png"
        return raw, name, mime
    if s.startswith("http://") or s.startswith("https://"):
        with _client() as client:
            r = client.get(s)
            r.raise_for_status()
            body = r.content
        fn = _guess_filename(s)
        return body, fn, _guess_content_type(fn, body)
    path = Path(s).expanduser()
    if not path.is_file():
        raise ValueError(f"Not a file: {s}")
    body = path.read_bytes()
    fn = path.name
    return body, fn, _guess_content_type(fn, body)


def _result_payload(
    content: bytes,
    media_type: str,
    max_b64_mb: float = 12.0,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "media_type": media_type,
        "byte_length": len(content),
    }
    limit = int(max_b64_mb * 1024 * 1024)
    if len(content) <= limit:
        b64 = base64.b64encode(content).decode("ascii")
        out["data_base64"] = b64
    else:
        out["data_base64"] = None
        out["notice"] = (
            f"Response is {len(content)} bytes (over {max_b64_mb} MB); "
            "data_base64 omitted. Call the same tool via a local CHANGEIMAGETO_API_BASE "
            "or use smaller inputs / non-bulk endpoints."
        )
    return out


def _post_multipart(
    path: str,
    data: dict[str, str | int | float | bool] | None = None,
    files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
) -> dict[str, Any]:
    url = f"{_api_base()}{path}"
    clean_data: dict[str, str] = {}
    for k, v in (data or {}).items():
        if v is None:
            continue
        if isinstance(v, bool):
            clean_data[k] = "true" if v else "false"
        else:
            clean_data[k] = str(v)
    try:
        with _client() as client:
            r = client.post(url, data=clean_data, files=files)
    except httpx.HTTPError as e:
        return {"ok": False, "error": str(e), "url": url}

    ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if r.status_code >= 400:
        detail = r.text
        try:
            if "json" in ct:
                detail = json.dumps(r.json(), indent=2)
        except Exception:
            pass
        return {
            "ok": False,
            "status_code": r.status_code,
            "detail": detail[:8000],
            "url": url,
        }

    if "json" in ct:
        try:
            return {"ok": True, "json": r.json(), "url": url}
        except Exception:
            return {"ok": True, "json": None, "raw_text": r.text[:8000], "url": url}

    return {
        "ok": True,
        "url": url,
        **_result_payload(r.content, r.headers.get("content-type") or "application/octet-stream"),
    }


def _file_part(field: str, image: str) -> tuple[str, tuple[str, bytes, str]]:
    raw, fn, mime = load_image_bytes(image)
    return (field, (fn, raw, mime))


@mcp.tool()
def remove_background(
    image: str,
    category: str = "product",
    bg_color: str | None = None,
    background_image: str | None = None,
    foreground_x: float | None = None,
    foreground_y: float | None = None,
    foreground_scale: float | None = None,
    background_blur: float | None = None,
) -> str:
    """
    Remove background (or replace with solid color / composite on a background image).
    Uses the ChangeImageTo /api/remove-bg U-2-Net / rembg pipeline.

    Args:
        image: Image URL, local path, or data URL.
        category: 'product' or 'portrait' (model selection).
        bg_color: Optional hex color for solid background (e.g. #ffffff).
        background_image: Optional second image (URL/path/data URL) used as new background.
        foreground_x, foreground_y, foreground_scale, background_blur: Optional composition tuning.
    """
    files = [_file_part("file", image)]
    if background_image:
        files.append(_file_part("background_image", background_image))
    data: dict[str, Any] = {"category": category}
    if bg_color is not None:
        data["bg_color"] = bg_color
    for key, val in (
        ("foreground_x", foreground_x),
        ("foreground_y", foreground_y),
        ("foreground_scale", foreground_scale),
        ("background_blur", background_blur),
    ):
        if val is not None:
            data[key] = val
    return json.dumps(_post_multipart("/api/remove-bg", data=data, files=files), indent=2)


@mcp.tool()
def blur_background(image: str, blur_radius: float = 12.0, category: str = "portrait") -> str:
    """Blur the background while keeping the subject sharp (/api/blur-background)."""
    return json.dumps(
        _post_multipart(
            "/api/blur-background",
            {"blur_radius": blur_radius, "category": category},
            [_file_part("file", image)],
        ),
        indent=2,
    )


@mcp.tool()
def grayscale_background(image: str, category: str = "portrait") -> str:
    """Desaturate background only; foreground stays in color (/api/grayscale-background)."""
    return json.dumps(
        _post_multipart("/api/grayscale-background", {"category": category}, [_file_part("file", image)]),
        indent=2,
    )


@mcp.tool()
def change_image_color(
    image: str,
    color_type: str = "hue",
    hue_shift: float = 0,
    saturation: float = 100,
    brightness: float = 100,
    contrast: float = 100,
) -> str:
    """
    Adjust hue / saturation / brightness / contrast, or grayscale the whole image (color_type='grayscale').
    """
    return json.dumps(
        _post_multipart(
            "/api/change-color",
            {
                "color_type": color_type,
                "hue_shift": hue_shift,
                "saturation": saturation,
                "brightness": brightness,
                "contrast": contrast,
            },
            [_file_part("file", image)],
        ),
        indent=2,
    )


@mcp.tool()
def convert_image_format(
    image: str,
    target_format: str = "png",
    transparent: bool = False,
    quality: int = 90,
) -> str:
    """
    Convert format: png, jpg, webp, bmp, gif, tiff, ico, ppm, pgm.
    """
    return json.dumps(
        _post_multipart(
            "/api/convert-format",
            {
                "target_format": target_format,
                "transparent": transparent,
                "quality": quality,
            },
            [_file_part("file", image)],
        ),
        indent=2,
    )


@mcp.tool()
def upscale_image(image: str, scale_factor: int = 2, method: str = "lanczos") -> str:
    """
    Upscale image by 2, 3, or 4. Methods: lanczos, cubic, nearest, area.
    """
    return json.dumps(
        _post_multipart(
            "/api/upscale-image",
            {"scale_factor": scale_factor, "method": method},
            [_file_part("file", image)],
        ),
        indent=2,
    )


@mcp.tool()
def enhance_image(
    image: str,
    sharpen: float = 1.0,
    contrast: float = 105.0,
    brightness: float = 100.0,
    deblur: bool = True,
    denoise: bool = True,
    deblur_strength: float = 1.5,
    denoise_strength: float = 1.0,
) -> str:
    """Sharpen, denoise, deblur (unsharp), contrast and brightness (/api/enhance-image)."""
    return json.dumps(
        _post_multipart(
            "/api/enhance-image",
            {
                "sharpen": sharpen,
                "contrast": contrast,
                "brightness": brightness,
                "deblur": deblur,
                "denoise": denoise,
                "deblur_strength": deblur_strength,
                "denoise_strength": denoise_strength,
            },
            [_file_part("file", image)],
        ),
        indent=2,
    )


@mcp.tool()
def remove_text_from_image(image: str) -> str:
    """Detect text (Tesseract) and inpaint it out (/api/remove-text)."""
    return json.dumps(_post_multipart("/api/remove-text", {}, [_file_part("file", image)]), indent=2)


@mcp.tool()
def remove_gemini_watermark(image: str) -> str:
    """Inpaint typical Gemini watermark region (bottom-right) (/api/remove-gemini-watermark)."""
    return json.dumps(
        _post_multipart("/api/remove-gemini-watermark", {}, [_file_part("file", image)]),
        indent=2,
    )


@mcp.tool()
def edit_text_in_image(
    image: str,
    text_to_find: str,
    text_to_replace: str,
    payment_session_id: str | None = None,
) -> str:
    """
    AI text replacement using Gemini image model (/api/edit-text-in-image).
    Optional payment_session_id if your deployment requires it.
    """
    data: dict[str, Any] = {
        "text_to_find": text_to_find,
        "text_to_replace": text_to_replace,
    }
    if payment_session_id:
        data["payment_session_id"] = payment_session_id
    return json.dumps(_post_multipart("/api/edit-text-in-image", data, [_file_part("file", image)]), indent=2)


@mcp.tool()
def image_to_pdf(image: str) -> str:
    """Raster image to single-page PDF (/api/image-to-pdf)."""
    return json.dumps(_post_multipart("/api/image-to-pdf", {}, [_file_part("file", image)]), indent=2)


@mcp.tool()
def image_to_text_ocr(image: str) -> str:
    """Extract English text with Tesseract (/api/image-to-text). Returns JSON with a \"text\" field."""
    return json.dumps(_post_multipart("/api/image-to-text", {}, [_file_part("file", image)]), indent=2)


@mcp.tool()
def remove_painted_areas(image: str, mask_png_base64: str) -> str:
    """
    Inpaint user-supplied regions. mask_png_base64: PNG mask as base64 or full data URL.
    White/opaque regions are inpainted (/api/remove-painted-areas).
    """
    mask = mask_png_base64.strip()
    return json.dumps(
        _post_multipart(
            "/api/remove-painted-areas",
            {"mask_data": mask},
            [_file_part("file", image)],
        ),
        indent=2,
    )


def _bulk_files_field(images: list[str]) -> list[tuple[str, tuple[str, bytes, str]]]:
    out: list[tuple[str, tuple[str, bytes, str]]] = []
    for ref in images:
        raw, fn, mime = load_image_bytes(ref)
        out.append(("files", (fn, raw, mime)))
    return out


@mcp.tool()
def bulk_resize_images(
    paths_or_urls: list[str],
    width: int = 800,
    height: int = 600,
    maintain_aspect: bool = True,
    quality: int = 90,
) -> str:
    """
    Resize up to 50 images; response is a ZIP (returned as data_base64 when under size limit).
    """
    if len(paths_or_urls) > 50:
        return json.dumps({"ok": False, "error": "Maximum 50 images"}, indent=2)
    return json.dumps(
        _post_multipart(
            "/api/bulk-resize",
            {
                "width": width,
                "height": height,
                "maintain_aspect": maintain_aspect,
                "quality": quality,
            },
            _bulk_files_field(paths_or_urls),
        ),
        indent=2,
    )


@mcp.tool()
def bulk_convert_images(
    paths_or_urls: list[str],
    target_format: str = "png",
    transparent: bool = False,
    quality: int = 90,
) -> str:
    """Convert up to 50 images to one format; returns ZIP."""
    if len(paths_or_urls) > 50:
        return json.dumps({"ok": False, "error": "Maximum 50 images"}, indent=2)
    return json.dumps(
        _post_multipart(
            "/api/bulk-convert-format",
            {
                "target_format": target_format,
                "transparent": transparent,
                "quality": quality,
            },
            _bulk_files_field(paths_or_urls),
        ),
        indent=2,
    )


@mcp.tool()
def bulk_quality_check(paths_or_urls: list[str]) -> str:
    """
    Score up to 50 images (blur, noise, resolution, etc.). Returns JSON report from API.
    """
    if len(paths_or_urls) > 50:
        return json.dumps({"ok": False, "error": "Maximum 50 images"}, indent=2)
    return json.dumps(
        _post_multipart("/api/bulk-quality-check", {}, _bulk_files_field(paths_or_urls)),
        indent=2,
    )


def main():
    mcp.run()


if __name__ == "__main__":
    main()
