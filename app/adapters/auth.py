"""Usuarios estáticos con bcrypt y JWT HS256 con claim "role"."""
import time
from dataclasses import dataclass

import bcrypt
import jwt

from ..domain import Claims, Role, UnauthorizedError

ISSUER = "condo-assistant"


@dataclass
class User:
    hash: bytes
    role: Role


def hash_password(plain: str) -> bytes:
    pw = plain.encode()
    if len(pw) > 72:
        raise ValueError("la contraseña supera los 72 bytes")
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=10, prefix=b"2a"))


def _check(password: str, hashed: bytes) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8", "replace")[:72], hashed)
    except ValueError:  # hash mal formado
        return False


class JWTAuth:
    def __init__(self, secret: str, ttl_seconds: int, users: dict[str, User], now=time.time):
        if len(secret.encode()) < 32:
            raise ValueError("secreto JWT demasiado corto")
        self.secret, self.ttl, self.users, self.now = secret, ttl_seconds, users, now
        self.dummy = hash_password("dummy")

    def login(self, username: str, password: str) -> tuple[str, Role]:
        user = self.users.get(username)
        # Tiempo constante: no revelar si el usuario existe.
        ok = _check(password, user.hash if user else self.dummy)
        if not ok or user is None:
            raise UnauthorizedError()
        now = int(self.now())
        token = jwt.encode({"role": user.role.value, "sub": username, "iat": now,
                            "exp": now + self.ttl, "iss": ISSUER},
                           self.secret, algorithm="HS256")
        return token, user.role

    def verify(self, token: str) -> Claims:
        try:
            # La expiración se comprueba a mano para poder inyectar el reloj en pruebas.
            c = jwt.decode(token, self.secret, algorithms=["HS256"], issuer=ISSUER,
                           options={"require": ["exp", "iss"], "verify_exp": False,
                                    "verify_iat": False})
            if self.now() >= float(c["exp"]):
                raise UnauthorizedError()
            return Claims(subject=c.get("sub", ""), role=Role(c.get("role")))
        except (jwt.PyJWTError, ValueError, TypeError) as e:
            raise UnauthorizedError() from e
