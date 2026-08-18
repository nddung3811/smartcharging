#!/usr/bin/env bash
set -Eeuo pipefail

if [ "$#" -ne 1 ]; then
  echo "Usage: deploy.sh <ecr-image-uri>" >&2
  exit 2
fi

readonly image_uri="$1"
readonly app_dir="/opt/smartcharging"

test -s "$app_dir/.env"
test -s "$app_dir/docker-compose.ec2.yml"
test -s "$app_dir/Caddyfile"

registry="${image_uri%%/*}"
region="${registry#*.ecr.}"
region="${region%%.*}"

aws ecr get-login-password --region "$region" \
  | docker login --username AWS --password-stdin "$registry"

export BACKEND_IMAGE="$image_uri"
docker compose --project-directory "$app_dir" \
  -f "$app_dir/docker-compose.ec2.yml" pull backend
docker compose --project-directory "$app_dir" \
  -f "$app_dir/docker-compose.ec2.yml" up -d --remove-orphans

for attempt in $(seq 1 18); do
  if docker inspect --format '{{.State.Health.Status}}' smartcharging-backend 2>/dev/null \
    | grep -qx healthy; then
    docker image prune -f --filter "until=168h"
    echo "Deployment healthy: $image_uri"
    exit 0
  fi
  sleep 10
done

docker compose --project-directory "$app_dir" \
  -f "$app_dir/docker-compose.ec2.yml" logs --tail=150 backend
exit 1

