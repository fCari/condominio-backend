# Condo Assistant API (FastAPI)

Python 3.12. Mismas rutas, respuestas y variables de entorno que la versión en Go.

Desde la carpeta `condominio-backend`, crea y activa un entorno virtual e instala
las dependencias:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

En macOS/Linux, usa estos comandos en su lugar:

```bash
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Con el entorno activado, ejecuta:

```bash
python -m pytest                 # pruebas
python -m app.main               # servidor (puerto 8080)
python -m scripts.hashpw         # hash bcrypt (lee de stdin)
sh tests/e2e.sh                  # con la API, mock-bedrock y LocalStack levantados
```

Al iniciar localmente, carga las variables de `condominio-backend/.env`; las variables
ya exportadas en el proceso tienen prioridad.

## Ejecutar con Docker

No necesitas activar el `venv`: Docker instala las dependencias de producción
al construir la imagen. Desde la carpeta `condominio-backend`, construye y ejecuta
el contenedor. El archivo `.env` no se incluye en la imagen; se pasa al iniciarla:

```powershell
docker build -t condominio-backend .
docker run --rm -p 8080:8080 --env-file .env condominio-backend
```

La API queda disponible en `http://localhost:8080`. Para detener el contenedor,
presiona `Ctrl+C`.

Obligatorias: `DOCS_BUCKET`, `BEDROCK_KB_ID`, `BEDROCK_DS_ID`, `JWT_SECRET` (32+ caracteres).

Ejecuta **un solo proceso** por contenedor: el rate limit y el lock de sincronización viven en memoria.
