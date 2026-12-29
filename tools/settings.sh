# shellcheck shell=sh
# Reads and writes the settings in .env, one line for each. The scripts in the main folder use this.

value() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }

keep() { # keep NAME VALUE
  (umask 077 && V=$2 awk -v name="$1" '
    index($0, name "=") == 1 { if (!done) print name "=" ENVIRON["V"]; done = 1; next }
    { print }
    END { if (!done) print name "=" ENVIRON["V"] }' .env > .env.new) && mv .env.new .env
}

only_here() { # forgets the public address of share.sh
  keep PUBLIC_URL ""
  keep TRUSTED_PROXY ""
  if [ "$(value MAIL_URL)" = off ]; then keep MAIL_URL ""; fi
}

show() { # opens a page in the browser of a Mac, when somebody is at the keyboard
  if [ -t 1 ] && command -v open >/dev/null 2>&1; then open "$1"; fi
}
