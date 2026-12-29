# Sherlost for real people

`start.sh` makes a Sherlost that only your own computer can reach. These are the steps from there to an app that others use.

## 1. Let some friends try it, from your laptop

A tunnel gives your laptop a public https address for as long as you want. No account is needed.

```bash
brew install cloudflared
cloudflared tunnel --url http://localhost:8080 --allowed-mail 'friend@example.com,other@example.com'
```

It prints an address such as `https://some-random-words.trycloudflare.com`. Put it in `.env` and run `sh start.sh` again, so that links in mails and QR codes use it:

```
PUBLIC_URL=https://some-random-words.trycloudflare.com
```

Only the people in the list get in, after they typed a code from their mail. The address changes every time. Screens refresh every half minute instead of at once, because [this kind of tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) does not pass live messages on. Remove the line when you stop the tunnel.

## 2. Send real mail

Any mail server works. With a Gmail address, first make an [app password](https://support.google.com/accounts/answer/185833) and use that, not your own password. In the address, `@` is written as `%40`:

```
MAIL_URL=smtps://your.name%40gmail.com:the-app-password@smtp.gmail.com:465
MAIL_FROM=Sherlost <your.name@gmail.com>
```

Gmail is fine for a small place. A larger one needs a mail service and its own domain, or the mails end up as spam.

## 3. A server with its own address

You need a small server (2 processors, 4 GB of memory, Docker), and a domain name that points to it. Then:

```bash
git clone https://github.com/Amirkt20/sherlost.git && cd sherlost
sh start.sh      # makes .env
```

Fill in these lines in `.env` and run `sh start.sh` once more:

```
DOMAIN=lost.example.org
MAIL_URL=smtps://...
MAIL_FROM=Sherlost <lost@example.org>
CONTACT=lost@example.org
```

This switches the demo off, removes the demo people, and gets a certificate for https by itself. Ports 80 and 443 have to be open. Nothing else is reachable from outside.

## 4. Before you open the doors

- **Backups.** This stops Sherlost for a moment and copies everything:

  ```bash
  mkdir -p backup && docker compose stop
  for v in db queue vectors photos; do
    docker run --rm -v sherlost_$v:/from:ro -v "$PWD/backup:/to" alpine tar czf /to/$v.tgz -C /from .
  done
  docker compose start
  cp .env backup/      # without the secrets the copy cannot be read
  ```

  Keep that folder on another machine.
- **Updates.** `git pull && sh start.sh`. The database changes along by itself.
- **The law.** You keep names, addresses and photos of other people, so in Europe the GDPR applies to you. The app helps: people can download and delete their data, and photos expire. You still have to say who you are. `CONTACT` is shown on the privacy page.
- **Things of value.** Many countries have rules for found property. In the Netherlands the finder [has to report it to the municipality](https://www.rijksoverheid.nl/vraag-en-antwoord/gemeenten/wat-moet-ik-doen-met-een-gevonden-voorwerp), and the owner can come back for it during a year. Set how long things are kept under **Manage**.

## 5. More visitors than one server can handle

Then the same images run on Kubernetes, with copies that come and go by themselves: [kubernetes.md](kubernetes.md).
