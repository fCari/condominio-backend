"""Lee una contraseña por stdin e imprime su hash bcrypt.  Uso: python -m scripts.hashpw"""
import sys

from app.adapters.auth import hash_password

password = sys.stdin.readline().rstrip("\r\n")
if len(password.encode()) < 8:
    sys.exit("la contraseña debe tener al menos 8 caracteres")
try:
    print(hash_password(password).decode())
except ValueError as e:
    sys.exit(f"error: {e}")
