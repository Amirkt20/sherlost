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

echo
echo "Press Enter to skip a question."
echo
echo "1. Google, so people can sign in with their Gmail account"
echo "   Make a key at https://console.cloud.google.com/auth/clients (docs/google.md shows how)."
echo "   Redirect address for the key: http://localhost:$(value PORT)/v1/signin/google/back"
ask "Client ID"
if [ -n "$answer" ]; then
  case $answer in *.apps.googleusercontent.com) ;; *) echo "   That does not look like one. It ends with .apps.googleusercontent.com, so nothing changed."; answer="" ;; esac
fi
if [ -n "$answer" ]; then
  id=$answer
  ask_secret "Client secret"
  if [ -n "$answer" ]; then keep GOOGLE_CLIENT_ID "$id"; keep GOOGLE_CLIENT_SECRET "$answer"; echo "   Saved."; fi
fi

echo
echo "2. Real mail, sent from your own address"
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

if [ "$(value DEMO)" != 0 ]; then
  echo
  echo "3. The demo"
  echo "   Its people have a public password. For real use, they and their things have to go."
  ask "Take the demo away? Type yes or no"
  case $answer in y | Y | yes | Yes | YES) keep DEMO 0; echo "   It goes away now." ;; esac
fi

echo
CALLED=1 sh start.sh
