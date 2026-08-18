#!/usr/bin/env bash
set -Eeuo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash deploy/bootstrap-amazon-linux.sh" >&2
  exit 1
fi

readonly source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly app_dir="/opt/smartcharging"

dnf install -y docker
systemctl enable --now docker
mkdir -p "$app_dir"
install -m 0644 "$source_dir/Caddyfile" "$app_dir/Caddyfile"
install -m 0644 "$source_dir/docker-compose.ec2.yml" "$app_dir/docker-compose.ec2.yml"
install -m 0750 "$source_dir/deploy.sh" "$app_dir/deploy.sh"

if [ ! -e "$app_dir/.env" ]; then
  install -m 0600 "$source_dir/.env.ec2.example" "$app_dir/.env"
  echo "Created $app_dir/.env. Replace every placeholder before deploying."
fi

echo "Bootstrap complete. Verify Docker with: sudo docker version"

