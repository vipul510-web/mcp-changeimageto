# mcp-changeimageto

[Model Context Protocol](https://modelcontextprotocol.io/) server that exposes **[ChangeImageTo](https://www.changeimageto.com/)** image APIs: background removal, blur/grayscale background, color adjustments, format conversion, upscaling, enhancement, OCR, PDF export, Gemini text edits, watermark cleanup, inpainting, and bulk resize/convert/quality checks.

The MCP talks to the **HTTP API** (`/api/...`) — use the hosted site or point `CHANGEIMAGETO_API_BASE` at your own deployment of the same FastAPI routes.

## Install

```bash
git clone https://github.com/vipul510-web/mcp-changeimageto.git
cd mcp-changeimageto
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install .
```

## Cursor / Claude Desktop

Add to your MCP config (adjust paths):

```json
{
  "mcpServers": {
    "changeimageto": {
      "command": "/full/path/to/mcp-changeimageto/.venv/bin/python",
      "args": ["/full/path/to/mcp-changeimageto/server.py"],
      "env": {
        "CHANGEIMAGETO_API_BASE": "https://bgremover-backend-121350814881.us-central1.run.app"
      }
    }
  }
}
```

Or run the installed entrypoint:

```json
"command": "/full/path/to/.venv/bin/mcp-changeimageto"
```

With no `args` (the script runs `server:main` → `mcp.run()`).

## Environment

| Variable | Default | Meaning |
|----------|---------|---------|
| `CHANGEIMAGETO_API_BASE` | `https://bgremover-backend-121350814881.us-central1.run.app` | API origin (no trailing slash). Same backend the [site](https://www.changeimageto.com/) uses. |
| `CHANGEIMAGETO_HTTP_TIMEOUT` | `180` | HTTP timeout in seconds. |
| `CHANGEIMAGETO_API_TOKEN` | — | Optional `Authorization: Bearer` header if your backend requires it. |

## Image inputs

Every tool accepts `image` (or a list for bulk tools) as one of:

- **HTTPS URL** to an image
- **Local file path**
- **Data URL**: `data:image/png;base64,...`

Binary responses (PNG, JPEG, PDF, ZIP) are returned as JSON with `data_base64` when under ~12 MB; larger responses omit base64 and include a short notice (use a local API or smaller batches).

## Tools

| Tool | API |
|------|-----|
| `remove_background` | `POST /api/remove-bg` |
| `blur_background` | `POST /api/blur-background` |
| `grayscale_background` | `POST /api/grayscale-background` |
| `change_image_color` | `POST /api/change-color` |
| `convert_image_format` | `POST /api/convert-format` |
| `upscale_image` | `POST /api/upscale-image` |
| `enhance_image` | `POST /api/enhance-image` |
| `remove_text_from_image` | `POST /api/remove-text` |
| `remove_gemini_watermark` | `POST /api/remove-gemini-watermark` |
| `edit_text_in_image` | `POST /api/edit-text-in-image` |
| `image_to_pdf` | `POST /api/image-to-pdf` |
| `image_to_text_ocr` | `POST /api/image-to-text` |
| `remove_painted_areas` | `POST /api/remove-painted-areas` |
| `bulk_resize_images` | `POST /api/bulk-resize` |
| `bulk_convert_images` | `POST /api/bulk-convert-format` |
| `bulk_quality_check` | `POST /api/bulk-quality-check` |

## Publish to GitHub

From this folder (as its own repo):

```bash
git init
git add README.md pyproject.toml server.py .gitignore
git commit -m "Initial ChangeImageTo MCP server"
git branch -M main
git remote add origin https://github.com/vipul510-web/mcp-changeimageto.git
git push -u origin main
```

## License

MIT
