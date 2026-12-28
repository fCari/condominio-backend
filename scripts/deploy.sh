#!/usr/bin/env bash
# Despliega una imagen en ECS: nueva revisión de task definition con la imagen del commit → update-service → espera estabilidad → verifica salud.
# Requiere aws cli v2 + jq (runners de GitHub los traen). Falla (exit != 0) ante cualquier problema → bloquea el pipeline.
set -euo pipefail
: "${CLUSTER:?}" "${SERVICE:?}" "${IMAGE:?imagen completa repo:tag}"
REGION="${AWS_REGION:-us-east-1}"

CURRENT=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" --query 'services[0].taskDefinition' --output text)
aws ecs describe-task-definition --task-definition "$CURRENT" --query taskDefinition > /tmp/td.json
jq --arg img "$IMAGE" 'del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy)
  | .containerDefinitions[0].image=$img' /tmp/td.json > /tmp/td-new.json
NEW=$(aws ecs register-task-definition --cli-input-json file:///tmp/td-new.json --query taskDefinition.taskDefinitionArn --output text)
echo "Nueva task definition: $NEW  (imagen $IMAGE)"

aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$NEW" --desired-count 1 >/dev/null
echo "Esperando estabilidad del servicio…"
aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"

# El circuit breaker revierte solo si falla: confirmar que lo que corre ES la revisión nueva.
RUNNING=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" --query 'services[0].deployments[?status==`PRIMARY`].taskDefinition | [0]' --output text)
[ "$RUNNING" = "$NEW" ] || { echo "✗ el despliegue fue revertido (PRIMARY=$RUNNING)"; exit 1; }

echo "Verificando /health (healthStatus del contenedor en ECS)…"
for i in $(seq 1 30); do
  TASK=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SERVICE" --desired-status RUNNING --query 'taskArns[0]' --output text)
  H=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" --query 'tasks[0].healthStatus' --output text)
  [ "$H" = "HEALTHY" ] && break
  sleep 10
done
[ "$H" = "HEALTHY" ] || { echo "✗ la tarea no está HEALTHY (estado: $H)"; exit 1; }

# Verificación externa opcional (solo si el CIDR permitido incluye al runner): HEALTH_PUBLIC=true
if [ "${HEALTH_PUBLIC:-false}" = "true" ]; then
  ENI=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value | [0]" --output text)
  IP=$(aws ec2 describe-network-interfaces --network-interface-ids "$ENI" --query 'NetworkInterfaces[0].Association.PublicIp' --output text)
  curl -ksf --retry 10 --retry-delay 5 "https://$IP:8080/health" && echo "✓ /health OK en https://$IP:8080"
fi
echo "✓ Despliegue verificado: $IMAGE"
