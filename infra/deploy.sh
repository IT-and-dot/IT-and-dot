#!/usr/bin/env bash
set -euo pipefail
umask 077

# Installed on the VPS as a root-owned SSH forced command.
if [[ ! ${SSH_ORIGINAL_COMMAND:-} =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
  echo 'Expected a deployment revision.' >&2
  exit 1
fi
requested=${BASH_REMATCH[1]}
if ! IFS= read -rt 15 github_token || [[ ! $github_token =~ ^[A-Za-z0-9_]+$ ]]; then
  echo 'Expected a GitHub Actions token on standard input.' >&2
  exit 1
fi

base=/opt/it-and-dot
state=/var/lib/it-and-dot-deploy
source_repo="$state/source.git"
install -d -m 0700 "$state" "$state/releases"
exec 9>/run/lock/it-and-dot-deploy.lock
flock -w 120 9

if [[ ! -d $source_repo ]]; then
  git init --quiet --bare "$source_repo"
fi

GIT_TERMINAL_PROMPT=0 DEPLOY_GITHUB_TOKEN="$github_token" git -C "$source_repo" \
  -c credential.helper= \
  -c 'credential.helper=!f() { if [ "$1" = get ]; then printf "username=x-access-token\npassword=%s\n" "$DEPLOY_GITHUB_TOKEN"; fi; }; f' \
  -c http.followRedirects=false fetch --quiet --no-tags --depth=1 \
  https://github.com/IT-and-dot/IT-and-dot.git +refs/heads/main:refs/heads/main
unset github_token

if [[ $(git -C "$source_repo" rev-parse refs/heads/main) != "$requested" ]]; then
  echo 'A newer revision is on main. Skipping this deployment.'
  exit 0
fi

release="$state/releases/$requested"
if [[ ! -d $release ]]; then
  staging=$(mktemp -d "$state/releases/.staging.XXXXXX")
  trap 'rm -rf -- "$staging"' EXIT
  git -C "$source_repo" archive "$requested" | tar --no-same-owner --touch -xf - -C "$staging"
  mv "$staging" "$release"
fi

compose=(docker compose --project-name it-and-dot
  --env-file "$base/infra/.env" --env-file "$base/infra/.env.deploy"
  -f "$release/infra/compose.yaml" -f "$release/infra/compose.https.yaml")

"${compose[@]}" config --quiet
"${compose[@]}" build backend web
"${compose[@]}" up -d --no-build --wait --wait-timeout 120
curl --fail --silent --show-error --retry 5 --retry-all-errors --retry-delay 2 \
  --max-time 8 --resolve it-and-dot.ru:443:127.0.0.1 https://it-and-dot.ru/api/health
printf '\n'
printf '%s\n' "$requested" > "$state/deployed-revision"
printf 'Deployed %s\n' "$requested"
