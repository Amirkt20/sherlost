#!/bin/sh
# Asks for the things that Sherlost cannot make up by itself, and saves them in .env. Run it again to change something.
set -eu
cd "$(dirname "$0")"
. tools/settings.sh
if [ ! -f .env ] || ! docker image inspect sherlost/api >/dev/null 2>&1; then CALLED=1 sh start.sh; fi

ask() { printf '   %s: ' "$1"; read -r answer || true; }
ask_secret() { # what you type or paste stays invisible
  printf '   %s (you will not see it while you type): ' "$1"
  if [ -t 0 ]; then trap 'stty echo; exit 1' INT; stty -echo; fi
  read -r answer || true
  if [ -t 0 ]; then stty echo; trap - INT; fi
  echo
}

domain=$(value DOMAIN)
echo
echo "Press Enter to skip a question."
echo
echo "1. An address of its own"
echo "   Only for a server that is always on, with a domain name that points to it. On your own computer, press Enter."
ask "Domain name${domain:+, now $domain}"
answer=$(echo "$answer" | sed 's#^[a-z]*://##; s#/.*##')
case $answer in
  "") ;;
  *.*) domain=$answer ;;
  *) echo "   That is not a domain name. It looks like lost.example.org, so nothing changed." ;;
esac

echo
echo "2. Google, so people can sign in with their Gmail account"
echo "   Make a key at https://console.cloud.google.com/auth/clients (docs/google.md shows how)."
if [ -n "$domain" ]; then here="https://$domain"; else here="http://localhost:$(value PORT)"; fi
echo "   Redirect address for the key: $here/v1/signin/google/back"
ask "Client ID"
case $answer in
  "") ;;
  *.apps.googleusercontent.com)
    id=$answer
    ask_secret "Client secret"
    if [ -n "$answer" ]; then keep GOOGLE_CLIENT_ID "$id"; keep GOOGLE_CLIENT_SECRET "$answer"; echo "   Saved."; fi ;;
  *) echo "   That does not look like one. It ends with .apps.googleusercontent.com, so nothing changed." ;;
esac

echo
echo "3. Real mail, sent from your own address"
echo "   With Gmail, first make an app password at https://myaccount.google.com/apppasswords"
ask "Your e-mail address"
if [ -n "$answer" ]; then
  address=$answer
  case $address in *@gmail.com | *@googlemail.com) server=smtp.gmail.com:465 ;; *) ask "Mail server, like smtp.example.org:465"; server=$answer ;; esac
  ask_secret "Password"
  docker compose build -q api
  echo "   Sending a mail to $address"
  if url=$(printf '%s\n%s\n%s\n' "$server" "$address" "$answer" | docker compose run --rm -T --no-deps api python -m sherlost.setup); then
    keep MAIL_URL "$url"
    keep MAIL_FROM "Sherlost <$address>"
    if [ -z "$(value CONTACT)" ]; then keep CONTACT "$address"; fi
    echo "   It is on its way, so real mail works."
  else
    echo "   Nothing changed."
  fi
fi

if [ -n "$domain" ]; then # there the demo is always off
  case $(value MAIL_URL) in
    "" | off) echo; echo "On its own address Sherlost needs real mail, or nobody can choose a new password. So the address is not saved yet." ;;
    *) keep DOMAIN "$domain" ;;
  esac
elif [ "$(value DEMO)" != 0 ]; then
  echo
  echo "4. The demo"
  echo "   Its people have a public password. For real use, they and their things have to go."
  ask "Take the demo away? Type yes or no"
  case $answer in y | Y | yes | Yes | YES) keep DEMO 0; echo "   It goes away now." ;; esac
fi

echo
CALLED=1 sh start.sh
