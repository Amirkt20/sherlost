#!/bin/sh
# Starts Sherlost on this computer. Run it again at any time: it keeps your data and your secrets.
set -eu
cd "$(dirname "$0")"
. tools/settings.sh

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
port_of() { docker port "sherlost-$1-1" "$2" 2>/dev/null | head -1 | sed 's/.*://'; }
used() { # a setting from an earlier start in another folder. The old data can only be opened with the old secrets
  docker inspect "sherlost-$1-1" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null | sed -n "s/^$2=//p" | head -1
}
fresh() { od -An -tx1 -N32 /dev/urandom | tr -d ' \n'; }

if [ ! -f .env ]; then
  key=$(used api SECRET_KEY) db=$(used db POSTGRES_PASSWORD) s3=$(used photos AWS_SECRET_ACCESS_KEY)
  port=$(port_of front 8080) mailbox=$(port_of mailbox 8025) demo=$(used api DEMO) mail=$(used api MAIL_URL)
  case $mail in *//mailbox:1025 | off) mail="" ;; esac # the test mailbox, or a time of sharing that is over
  if [ -z "$db" ] && docker volume inspect sherlost_db >/dev/null 2>&1; then
    echo "An earlier Sherlost left its data behind, and only its own .env can open it."
    echo "Copy that file from the old folder to this one. Or start empty, and lose the old data:"
    echo "  docker volume rm sherlost_db sherlost_queue sherlost_vectors sherlost_photos"
    exit 1
  fi
  umask 077
  cat > .env <<END
SECRET_KEY=${key:-$(fresh)}
DB_PASSWORD=${db:-$(fresh)}
S3_SECRET=${s3:-$(fresh)}
PORT=${port:-$(free 8080 8081 8090 8181 8282)}
MAILBOX_PORT=${mailbox:-$(free 8025 8026 8027)}
BIND=127.0.0.1
DEMO=${demo:-1}

# Signing in with Google: see docs/google.md
GOOGLE_CLIENT_ID=$(used api GOOGLE_CLIENT_ID)
GOOGLE_CLIENT_SECRET=$(used api GOOGLE_CLIENT_SECRET)

# For real people: see docs/going-live.md
DOMAIN=
MAIL_URL=$mail
MAIL_FROM=${mail:+$(used api MAIL_FROM)}
CONTACT=$(used api CONTACT)
END
  if [ -n "$db" ]; then echo "Found an earlier Sherlost. Its data stays."; else echo "Made new secrets in .env"; fi
fi

# The address from share.sh is gone as soon as the tunnel is, and a tunnel from another folder has an address that this one does not know.
tunnel=$(docker compose --profile share ps --status running -q tunnel 2>/dev/null || true)
case $(value PUBLIC_URL) in
  *.trycloudflare.com) if [ -z "$tunnel" ]; then only_here; fi ;;
  *) if [ -n "$tunnel" ]; then docker compose --profile share rm -sf tunnel; fi ;;
esac

domain=$(value DOMAIN)
if [ -n "$domain" ]; then # on a server, see docs/going-live.md
  if ! grep -q '^COMPOSE_FILE=' .env; then
    docker compose --profile share down # the network changes too. The data stays
    echo "COMPOSE_FILE=docker-compose.yml:docker-compose.live.yml" >> .env
  fi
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
echo "Sherlost $(sed -n 's/^version = "\(.*\)"/\1/p' server/pyproject.toml) is ready."
if [ -n "$domain" ]; then
  echo "Open it at:         https://$domain"
else
  here="http://localhost:$(docker compose port front 8080 | sed 's/.*://')"
  echo "Open it at:         $here"
  if [ -n "$(value PUBLIC_URL)" ]; then echo "For others:         $(value PUBLIC_URL)"; fi
  if [ -z "$(value MAIL_URL)" ]; then echo "Its test mailbox:   http://localhost:$(docker compose port mailbox 8025 | sed 's/.*://')"; fi
  echo
  echo "What you can do next:"
  echo "  sh share.sh      open it on your phone, and let friends try it"
  echo "  sh setup.sh      sign in with Google, and send real mail"
  echo "  sh backup.sh     keep a copy of everything"
  if [ -z "${CALLED:-}" ]; then show "$here"; fi
fi
echo "Stop it with:  docker compose stop"
