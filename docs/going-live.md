# Sherlost for real people

`start.sh` makes a Sherlost that only your own computer can reach. These are the steps from there to an app that others use.

## 1. Let some friends try it, from your laptop

```bash
sh share.sh
```

After half a minute you have a public https address, such as `https://some-random-words.trycloudflare.com`, and a page with a code for the camera of your phone. It is free and needs no account. `sh share.sh stop` ends it.

- Everybody with the address can come in, as long as your computer is awake. Nobody can guess it.
- It is another address every time, so do not print posters with it.
- Google cannot be used through this address, because it wants to know addresses beforehand. On your own computer it still works.
- The test mailbox stays on your computer, so nobody has to confirm an e-mail address while you share. With real mail from step 2, they do.
- New things appear after a few seconds instead of at once, because [this kind of tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) does not pass live messages on.

## 2. Google and real mail

```bash
sh setup.sh
```

It asks for a key from Google ([how to get one](google.md)) and for an e-mail address to send from. For Gmail you need an [app password](https://myaccount.google.com/apppasswords), not your own password. It sends you a mail to see whether it works, and only then saves it.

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

- **Backups.** `sh backup.sh` stops Sherlost for a moment and copies everything into one file, with the secrets that open it. Keep it on another machine. To do it every night at four, add this line with `crontab -e`:

  ```
  0 4 * * * cd /path/to/sherlost && sh backup.sh
  ```

  `sh backup.sh restore <file>` puts it back, also on a new server.
- **Updates.** `git pull && sh start.sh`. The database changes along by itself.
- **The law.** You keep names, addresses and photos of other people, so in Europe the GDPR applies to you. The app helps: people can download and delete their data, and photos expire. You still have to say who you are. `CONTACT` is shown on the privacy page.
- **Things of value.** Many countries have rules for found property. In the Netherlands the finder [has to report it to the municipality](https://www.rijksoverheid.nl/vraag-en-antwoord/gemeenten/wat-moet-ik-doen-met-een-gevonden-voorwerp), and the owner can come back for it during a year. Set how long things are kept under **Manage**.

## 5. More visitors than one server can handle

Then the same images run on Kubernetes, with copies that come and go by themselves: [kubernetes.md](kubernetes.md).
