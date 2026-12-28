#!/bin/sh
# Test funcional: consultar → subir norma nueva → sincronizar → repetir pregunta → pregunta no documentada.
# Corre contra la API real (api-e2e) con mock-bedrock + LocalStack:  make test-e2e
set -eu
API="${API:-http://localhost:8080}"
fail() { echo "✗ $*" >&2; exit 1; }
ok()   { echo "✓ $*"; }

login() { curl -fsS -X POST "$API/api/auth/login" -H 'Content-Type: application/json' -d "{\"username\":\"$1\",\"password\":\"$2\"}" | jq -r .token; }
ask()   { curl -fsS -X POST "$API/api/chat" -H "Authorization: Bearer $RES" -H 'Content-Type: application/json' -d "{\"question\":\"$1\"}"; }

ADMIN=$(login admin admin123); RES=$(login resident resident123)
[ -n "$ADMIN" ] && [ -n "$RES" ] || fail "login"
ok "login admin y residente"

# 0. Autorización
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API/api/admin/sync" -H "Authorization: Bearer $RES")
[ "$code" = 403 ] || fail "residente debía recibir 403 en /admin/sync (recibió $code)"
ok "residente bloqueado en endpoints admin (403)"

# 1. Consultar norma vigente
A1=$(ask "¿Puedo mudarme el domingo?")
echo "$A1" | jq -r .answer | grep -qi "no se permiten mudanzas los domingos" || { echo "$A1"; fail "respuesta inicial inesperada"; }
echo "$A1" | jq -e '.sources[] | select(.file=="mudanzas.txt")' >/dev/null || fail "falta fuente mudanzas.txt"
ok "1) norma vigente: no se permiten mudanzas los domingos (fuente mudanzas.txt)"

# 2. Subir nueva versión de mudanzas.txt
printf 'NORMATIVA DE MUDANZAS - VERSION 2\n\nPor acuerdo de la junta, las mudanzas se permiten también los domingos entre las 09:00 y las 13:00.\n' > /tmp/mudanzas.txt
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API/api/admin/documents" -H "Authorization: Bearer $ADMIN" -F "file=@/tmp/mudanzas.txt")
[ "$code" = 201 ] || fail "upload devolvió $code"
VERS=$(curl -fsS "$API/api/admin/documents/mudanzas.txt/versions" -H "Authorization: Bearer $ADMIN" | jq '.versions|length')
[ "$VERS" -ge 1 ] || fail "la versión anterior no se archivó en histórico"
ST=$(curl -fsS "$API/api/admin/documents" -H "Authorization: Bearer $ADMIN" | jq -r '.documents[]|select(.name=="mudanzas.txt")|.status')
[ "$ST" = PENDING ] || fail "estado esperado PENDING, es $ST"
ok "2) documento subido, versión previa archivada, estado PENDING"

# Antes de sincronizar, la respuesta NO cambia (el índice es una foto)
A2=$(ask "¿Puedo mudarme el domingo?")
echo "$A2" | jq -r .answer | grep -qi "no se permiten mudanzas los domingos" || fail "la respuesta cambió antes de sincronizar"
ok "   sin sincronizar, el asistente sigue con la versión indexada"

# 3. Sincronizar y esperar
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API/api/admin/sync" -H "Authorization: Bearer $ADMIN")
[ "$code" = 202 ] || fail "sync devolvió $code"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API/api/admin/sync" -H "Authorization: Bearer $ADMIN")
[ "$code" = 409 ] || fail "segundo sync simultáneo debía dar 409 (dio $code)"
ok "3) sincronización iniciada; ejecución simultánea rechazada (409)"
for i in $(seq 1 60); do
  S=$(curl -fsS "$API/api/admin/sync/status" -H "Authorization: Bearer $ADMIN" | jq -r .job.status)
  [ "$S" = COMPLETE ] && break
  [ "$S" = FAILED ] && fail "sync FAILED"
  sleep 1
done
[ "$S" = COMPLETE ] || fail "sync no terminó (último estado $S)"
ok "   job COMPLETE"

# 4. Repetir pregunta: debe reflejar el cambio
A3=$(ask "¿Puedo mudarme el domingo?")
echo "$A3" | jq -r .answer | grep -q "09:00" || { echo "$A3"; fail "la respuesta no refleja la nueva norma"; }
ok "4) tras sincronizar, la respuesta refleja la versión vigente"

# 5. Pregunta no documentada
A4=$(ask "¿Cuál es la contraseña del wifi de la piscina?")
echo "$A4" | jq -r .answer | grep -qi "no tengo información" || { echo "$A4"; fail "debía reconocer que no tiene información"; }
[ "$(echo "$A4" | jq '.sources|length')" = 0 ] || fail "no debía citar fuentes"
ok "5) pregunta no documentada: el asistente reconoce que no tiene información"

echo "TODOS LOS PASOS OK"
