#!/bin/sh
# Starts Sherlost on this computer. Run it again at any time: it keeps your data and your secrets.
set -eu
cd "$(dirname "$0")"

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker Desktop, or with Colima:"
  echo "  colima start --cpu 4 --memory 4"
  exit 1
fi
if ! docker compose version >/dev/null 2>&1 || ! docker buildx version >/dev/null 2>&1; then
  echo "Docker Compose or Buildx is missing. With Homebrew:"
  echo "  brew install docker-compose docker-buildx && mkdir -p ~/.docker/cli-plugins"
  # shellcheck disable=SC2016 # this line is for the reader to copy
  echo '  for p in compose buildx; do ln -sfn "$(brew --prefix)/opt/docker-$p/bin/docker-$p" ~/.docker/cli-plugins/; done'
  exit 1
fi
memory=$(docker info --format '{{.MemTotal}}')
if [ "$memory" -lt 2700000000 ]; then
  echo "Docker has only $((memory / 1000000000)) GB of memory and Sherlost needs 3. With Colima:"
  echo "  colima stop && colima start --cpu 4 --memory 4"
  exit 1
fi

free() { # the first port that nothing else is using
  for p in "$@"; do
    if ! nc -z 127.0.0.1 "$p" >/dev/null 2>&1; then echo "$p"; return; fi
  done
  echo "$1"
}
used() { # a secret from an earlier start in another folder, because the old data can only be opened with it
  docker inspect "sherlost-$1-1" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | sed -n "s/^$2=//p" | head -1
}
fresh() { od -An -tx1 -N32 /dev/urandom | tr -d ' \n'; }

if [ ! -f .env ]; then
  key=$(used api SECRET_KEY) db=$(used db POSTGRES_PASSWORD) s3=$(used photos AWS_SECRET_ACCESS_KEY)
  port=$(docker port sherlost-front-1 8080 2>/dev/null | head -1 | sed 's/.*://')
  umask 077
  cat > .env <<END
SECRET_KEY=${key:-$(fresh)}
DB_PASSWORD=${db:-$(fresh)}
S3_SECRET=${s3:-$(fresh)}
PORT=${port:-$(free 8080 8081 8090 8181 8282)}
MAILBOX_PORT=$(free 8025 8026 8027)
BIND=127.0.0.1
DEMO=1

# Signing in with Google: see docs/google.md
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

# For real people: see docs/going-live.md
DOMAIN=
MAIL_URL=
MAIL_FROM=
CONTACT=
END
  if [ -n "$db" ]; then echo "Found an earlier Sherlost. Its data stays."; else echo "Made new secrets in .env"; fi
fi

domain=$(sed -n 's/^DOMAIN=//p' .env | tail -1)
if [ -n "$domain" ]; then # on a server, see docs/going-live.md
  grep -q '^COMPOSE_FILE=' .env || echo "COMPOSE_FILE=docker-compose.yml:docker-compose.live.yml" >> .env
  parts="https worker"
else
  parts="front worker mailbox"
fi

# Making the models takes minutes and a lot of downloading, so they are taken over from an earlier start.
if [ ! -d models ] && docker image inspect sherlost/worker >/dev/null 2>&1; then
  old=$(docker create sherlost/worker)
  mkdir -p models.part && docker cp "$old:/app/models/." models.part >/dev/null 2>&1 && mv models.part models
  docker rm "$old" >/dev/null; rm -rf models.part
fi

echo "Building and starting. The first time it downloads a little over 1 GB and takes a few minutes."
# shellcheck disable=SC2086 # the parts are separate words
if ! docker compose up -d --build --wait --wait-timeout 300 $parts || ! docker compose up -d --build demo; then
  echo
  echo "Something did not start. This shows why:  docker compose ps; docker compose logs --tail 40"
  exit 1
fi
echo
if [ -n "$domain" ]; then
  echo "Sherlost is ready:  https://$domain"
else
  echo "Sherlost is ready:  http://localhost:$(docker compose port front 8080 | sed 's/.*://')"
  echo "Its test mailbox:   http://localhost:$(docker compose port mailbox 8025 | sed 's/.*://')"
fi
echo "Stop it with:       docker compose stop"
