#!/bin/sh
# Copies everything that Sherlost knows into one file, or puts it back. Sherlost stops for a moment while it does that.
#
#   sh backup.sh                   makes backup/sherlost-<date>.tar.gz
#   sh backup.sh restore <file>    replaces everything by what is in that file
#
# The file holds the secrets too, so keep it somewhere safe, and not on the same computer.
set -eu
cd "$(dirname "$0")"
stores="db queue vectors photos"
box() { # a small box with all disks in it. Its image is already here, because the database uses it
  set -- "$1" # only the command
  for s in $stores; do set -- "$@" -v "sherlost_$s:/all/$s"; done
  command=$1; shift
  docker run --rm -i "$@" postgres:17-alpine sh -c "$command"
}

if [ "${1:-}" = restore ]; then
  file=${2:-}
  if [ ! -f "$file" ]; then echo "Which file? For example: sh backup.sh restore backup/sherlost-2027-01-01-0400.tar.gz"; exit 1; fi
  echo "Reading $file"
  if ! tar tzf "$file" >/dev/null 2>&1 || ! (umask 077 && tar xzOf "$file" ./env > .env.new) || ! grep -q '^SECRET_KEY=.' .env.new; then
    rm -f .env.new
    echo "That is not a complete backup of Sherlost, so nothing changed."
    exit 1
  fi
  if [ -t 0 ]; then
    printf 'This replaces everything that is in Sherlost now. Type yes to go on: '
    read -r answer
    if [ "$answer" != yes ]; then rm -f .env.new; echo "Nothing changed."; exit 1; fi
  fi
  mv .env.new .env
  docker compose --profile share down
  for s in $stores; do docker volume rm -f "sherlost_$s"; done
  # shellcheck disable=SC2086 # the names are separate words
  docker compose up --no-start $stores && docker compose down # new and empty disks
  box 'tar xzf - -C /all' < "$file"
  CALLED=1 sh start.sh
  exit
fi

mkdir -p backup
file="backup/sherlost-$(date +%Y-%m-%d-%H%M).tar.gz"
echo "Sherlost stops for a moment"
docker compose stop
if ! (umask 077 && box 'cat > /all/env && tar czf - -C /all .' < .env > "$file"); then
  rm -f "$file"
  docker compose start
  echo "That did not work, so there is no backup."
  exit 1
fi
docker compose start
echo
echo "Everything is in $file ($(du -h "$file" | cut -f1)). Keep it on another computer or disk."
