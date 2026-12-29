#!/bin/sh
# Gives the Sherlost on this computer a public https address, so phones and friends can use it too.
#
#   sh share.sh         start sharing. The address is another one every time
#   sh share.sh stop    only this computer again
#
# The address comes from Cloudflare, for free and without an account. For an address that stays, see docs/going-live.md
set -eu
cd "$(dirname "$0")"
. tools/settings.sh

if [ -n "$(value DOMAIN)" ]; then
  echo "This Sherlost already has its own address: https://$(value DOMAIN)"
  exit
fi

if [ "${1:-}" = stop ]; then
  docker compose --profile share rm -sf tunnel
  only_here
  docker compose up -d --wait front worker
  echo
  echo "Only this computer can open Sherlost now: http://localhost:$(value PORT)"
  exit
fi

if ! docker compose ps --status running -q front 2>/dev/null | grep -q .; then CALLED=1 sh start.sh; fi

echo "Asking Cloudflare for an address"
docker compose --profile share up -d --no-deps --force-recreate tunnel
said() { docker compose --profile share logs --no-log-prefix tunnel 2>&1; }
address=""
for _ in $(seq 90); do
  if said | grep -q "Registered tunnel connection"; then
    address=$(said | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | grep -v '//api\.' | tail -1)
    break
  fi
  sleep 1
done
if [ -z "$address" ]; then
  echo
  echo "Cloudflare gave no address. Try again in a minute. This is what it said last:"
  said | tail -3
  docker compose --profile share rm -sf tunnel >/dev/null 2>&1
  exit 1
fi

# Whoever asks for the address too early hears that there is no such address, and their network remembers that for a minute.
# So this asks two name servers that this network does not use itself, and shows the address only when they know it.
known() {
  for ask in https://dns.google/resolve https://cloudflare-dns.com/dns-query; do
    if curl -fs --max-time 5 -H "accept: application/dns-json" "$ask?name=${address#https://}&type=A" 2>/dev/null | grep -q '"Answer"'; then return 0; fi
  done
  return 1
}
printf "Waiting until the internet knows it. That takes one to five minutes "
for n in $(seq 150); do
  if known; then break; fi
  if [ $((n % 5)) = 0 ]; then printf .; fi
  sleep 4
done
echo

echo "Telling Sherlost about it"
keep PUBLIC_URL "$address"
keep TRUSTED_PROXY "$(docker network inspect sherlost_default --format '{{(index .IPAM.Config 0).Subnet}}')" # so it still knows one visitor from another
if [ -z "$(value MAIL_URL)" ]; then
  keep MAIL_URL off # others cannot open the test mailbox, so nobody has to confirm an address while you share
fi
docker compose up -d --wait front worker

works=""
for _ in $(seq 20); do
  if curl -fs --max-time 5 "$address/healthz" >/dev/null 2>&1; then works=yes; break; fi
  sleep 3
done
echo
if [ -z "$works" ]; then
  echo "This network does not know the address yet. It may still come. Try it again in some minutes."
  echo
fi
echo "Everybody with this address can open your Sherlost while this computer is awake:"
echo
echo "  $address"
echo
echo "Scan it with your phone:  http://localhost:$(value PORT)/phone"
echo "Stop sharing with:        sh share.sh stop"
show "http://localhost:$(value PORT)/phone"
