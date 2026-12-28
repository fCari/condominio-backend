from fastapi.responses import JSONResponse


class JSON(JSONResponse):
    media_type = "application/json; charset=utf-8"


def error(status: int, code: str, message: str, headers: dict | None = None) -> JSON:
    return JSON({"error": {"code": code, "message": message}}, status_code=status, headers=headers)
