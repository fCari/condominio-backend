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

## CI/CD con GitHub Actions y ECS

El workflow `.github/workflows/application.yml` ejecuta las pruebas y construye Docker
en cada pull request. En un push a `main`, además analiza la imagen con Trivy, la
publica en ECR y despliega la Task Definition versionada en `.aws/task-definition.json`
usando las acciones oficiales de ECS.

Configura estas variables de GitHub Actions en **Settings > Secrets and variables >
Actions > Variables**:

- `AWS_DEPLOY_ROLE_ARN`: ARN del rol asumido mediante OIDC.
- `ECS_CLUSTER`: nombre o ARN del cluster ECS.
- `ECS_SERVICE`: nombre del servicio ECS.
- `ECR_REPOSITORY`: nombre del repositorio ECR.
- `ECS_TASK_EXECUTION_ROLE_ARN`: rol de ejecución ECS para descargar imágenes,
  publicar logs y leer los parámetros SSM.
- `ECS_TASK_ROLE_ARN`: rol de la aplicación con acceso a S3 y Bedrock.
- `DOCS_BUCKET`, `BEDROCK_KB_ID` y `BEDROCK_DS_ID`: configuración de la aplicación.

Los secretos no se configuran en GitHub. Créelos como parámetros **SecureString** en
AWS Systems Manager Parameter Store, región `us-east-1`, con estos nombres:

- `/condominio/prod/JWT_SECRET`
- `/condominio/prod/AUTH_RESIDENT_HASH`
- `/condominio/prod/AUTH_ADMIN_HASH`

La Task Definition referencia esos parámetros directamente. Guarda el secreto JWT
real y los hashes bcrypt de residente/admin en sus respectivos parámetros. El rol de
ejecución ECS debe poder leerlos.

La Task Definition está adaptada a ECS EC2/bridge, un contenedor en el puerto 8080,
health check de `/health` y logs en `/ecs/condominio-backend`. El grupo de CloudWatch
debe existir previamente. El servicio y el cluster ECS también deben existir, y el
servicio debe usar una configuración de red compatible con `bridge`.

El repositorio ECR se crea automáticamente si no existe. El rol de GitHub vía OIDC
debe permitir operaciones de ECR, registrar Task Definitions y actualizar/consultar el
servicio ECS, además de `iam:PassRole` para ambos roles de tarea. El rol de ejecución
necesita permisos para leer los parámetros SSM y publicar logs; el rol de la aplicación
necesita permisos para S3 y Bedrock. Si los parámetros usan una clave KMS propia,
concede también `kms:Decrypt` al rol de ejecución. Los parámetros deben estar en la
misma región. Crea previamente el grupo `/ecs/condominio-backend` en CloudWatch Logs.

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
