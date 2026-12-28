import re

from ..domain import ValidationError

UNSAFE_CHARS = re.compile(r"[^a-zA-Z0-9._-]+")

ALLOWED = {
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".pdf": "application/pdf",
}


def _ext(name: str) -> str:
    """Igual que filepath.Ext de Go: '.txt' tiene extensión '.txt'."""
    i = name.rfind(".")
    return name[i:] if i >= 0 else ""


def sanitize_name(raw: str) -> str:
    """Neutraliza path traversal y caracteres peligrosos."""
    name = raw.replace("\\", "/").rstrip("/").split("/")[-1]  # elimina directorios
    name = UNSAFE_CHARS.sub("_", name.replace(" ", "-")).lstrip(".-_")
    if len(name) > 100:
        ext = _ext(name)
        name = name[:100 - len(ext)] + ext if len(ext) < 100 else ""
    if name in ("", ".", ".."):
        raise ValidationError("nombre de archivo inválido")
    return name


def validate_upload(filename: str, data: bytes, max_bytes: int) -> tuple[str, str]:
    """Valida extensión, tamaño, contenido y codificación. Devuelve (nombre, content_type)."""
    name = sanitize_name(filename)
    ext = _ext(name).lower()
    if ext not in ALLOWED:
        raise ValidationError("formato no permitido: use .txt, .md o .pdf", 415)
    if not data:
        raise ValidationError("el archivo está vacío")
    if len(data) > max_bytes:
        raise ValidationError("el archivo supera el máximo de 5 MB", 413)
    is_pdf = data.startswith(b"%PDF-")
    if ext == ".pdf":
        if not is_pdf:
            raise ValidationError("el contenido no es un PDF válido", 415)
    else:
        if is_pdf:
            raise ValidationError("el contenido es un PDF pero la extensión no coincide", 415)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("el archivo debe estar codificado en UTF-8") from None
        if b"\x00" in data:
            raise ValidationError("el archivo contiene datos binarios", 415)
    return name, ALLOWED[ext]
