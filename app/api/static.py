"""Estáticos de Angular con fallback a index.html.

Los assets con hash se cachean un año; index.html nunca.
"""
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse

from .respond import error


def spa(directory: str):
    root = Path(directory).resolve()

    def handle(request: Request):
        url_path = request.url.path
        not_found = error(404, "not_found", "ruta no encontrada")
        if url_path.startswith("/api/"):
            return not_found
        if url_path.endswith("/index.html"):
            return RedirectResponse("./", 301, headers={"Cache-Control": "no-cache"})
        try:
            target = (root / url_path.lstrip("/")).resolve()
            if target.is_relative_to(root) and target.is_file():
                return FileResponse(target, headers={
                    "Cache-Control": "public, max-age=31536000, immutable"
                    if target != root / "index.html" else "no-cache"})
        except (OSError, ValueError):
            pass
        index = root / "index.html"
        if not index.is_file():
            return not_found
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return handle
