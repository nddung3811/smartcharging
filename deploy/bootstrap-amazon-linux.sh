#!/usr/bin/env bash
set -Eeuo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash deploy/bootstrap-amazon-linux.sh" >&2
  exit 1
fi

readonly source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly app_dir="/opt/smartcharging"
readonly compose_version="v5.1.2"

dnf install -y docker
systemctl enable --now docker

case "$(uname -m)" in
  aarch64) compose_arch="aarch64" ;;
  x86_64) compose_arch="x86_64" ;;
  *)
    echo "Unsupported architecture for Docker Compose: $(uname -m)" >&2
    exit 1
    ;;
esac

mkdir -p /usr/local/lib/docker/cli-plugins
curl --fail --show-error --location \
  "https://github.com/docker/compose/releases/download/${compose_version}/docker-compose-linux-${compose_arch}" \
  --output /usr/local/lib/docker/cli-plugins/docker-compose
chmod 0755 /usr/local/lib/docker/cli-plugins/docker-compose
docker compose version

mkdir -p "$app_dir"
install -m 0644 "$source_dir/Caddyfile" "$app_dir/Caddyfile"
install -m 0644 "$source_dir/docker-compose.ec2.yml" "$app_dir/docker-compose.ec2.yml"
install -m 0750 "$source_dir/deploy.sh" "$app_dir/deploy.sh"

if [ ! -e "$app_dir/.env" ]; then
  install -m 0600 "$source_dir/.env.ec2.example" "$app_dir/.env"
  echo "Created $app_dir/.env. Replace every placeholder before deploying."
fi

echo "Bootstrap complete. Verify Docker with: sudo docker version"
