# Sherlost

**Lost and found that recognises things by looking at them.**

[![Check](https://github.com/Amirkt20/sherlost/actions/workflows/check.yml/badge.svg)](https://github.com/Amirkt20/sherlost/actions/workflows/check.yml) [![Kubernetes](https://github.com/Amirkt20/sherlost/actions/workflows/kubernetes.yml/badge.svg)](https://github.com/Amirkt20/sherlost/actions/workflows/kubernetes.yml)

<img src="docs/phone.webp" align="right" width="250" alt="On a phone: an old photo of a blue backpack, the same backpack on the shelf with lines between equal details, and the code to collect it">

Somebody finds a backpack and takes one photo. You lost a backpack and show an old picture of it. Sherlost compares the two, shows you *why* it thinks they are the same, asks a question that only the owner can answer, and gives you a code to collect it.

- **For somebody who lost something:** one old photo or a description is enough. A mail follows when it turns up, today or in three weeks.
- **For somebody who found something:** take one photo. Sherlost cuts the thing out, names it, and hides the printed words and the room behind it.
- **For the desk:** clear cases arrange themselves. People only decide about the doubtful ones, and hand things over with a code.
- **For a station, school, gym or festival:** open your own place in two minutes, invite your colleagues, and hang up the poster with the QR code.

Everybody signs in with an e-mail address and a password, or with Google.

<br clear="right">

| The shelf of a station | Why it is the same backpack |
| --- | --- |
| ![The shelf](docs/shelf.jpg) | ![A match with the details that both photos share](docs/match.jpg) |

## Start it

You need a Mac or Linux, and Docker with 3 GB of memory (Docker Desktop, or `colima start --cpu 4 --memory 4`).

```bash
git clone https://github.com/Amirkt20/sherlost.git
cd sherlost
sh start.sh
```

Without Git, download `sherlost.zip` from the [latest release](https://github.com/Amirkt20/sherlost/releases/latest), unpack it, and type `sh start.sh` in its folder.

Then open <http://localhost:8080>. On a Mac it opens by itself. The first start downloads a little over 1 GB, half of it for the vision models, and takes a few minutes. After that it takes seconds.

Make an account, open your own place, and a guide walks you through it once: somebody finds a backpack, you prove that it is yours, and the desk gives it back.

## Make it yours

| Type this | And then |
| --- | --- |
| `sh share.sh` | Phones and friends can open it too. You get a public https address and a code to scan, for as long as you want. `sh share.sh stop` ends it. |
| `sh setup.sh` | People can sign in with Google, and mails really go out. It asks for the keys, sends you a mail to see whether that works, and saves them. |
| `sh backup.sh` | Everything is in one file. `sh backup.sh restore <file>` puts it back. |
| `docker compose stop` | It rests. `sh start.sh` wakes it up again, with everything as it was. |
| `docker compose down -v` | Everything in it is gone, and `sh start.sh` begins with an empty shelf. |

Until you set up real mail, every mail stays on your computer, in the test mailbox at <http://localhost:8025>.

For a place that is open every day, Sherlost needs a server and an address of its own: [docs/going-live.md](docs/going-live.md). For many places, it runs on Kubernetes with copies that come and go by themselves: [docs/kubernetes.md](docs/kubernetes.md).

### Five minutes with the demo

1. Choose **Sign in** and then *Mila*. Go to **Riverside Station**, open **My things** and choose **My blue school backpack**. Type the brand that you can read in your own photo, and you get a code. It is also in the test mailbox.
2. Sign in as *Joris*, who works at the desk. Open **Desk** and type that code. The backpack is back with its owner.
3. As *Mila*, choose **I lost something** and add a photo from `demo/lost`. The same things lie on the shelf, photographed from another side.
4. Make your own account, open your own place, and look at its poster under **Manage**.
5. As *Ada*, open **Numbers**. Then start more machines and watch them appear:

```bash
docker compose up -d --no-recreate --scale api=4 --scale worker=3 api worker
```

## How it works

```mermaid
flowchart LR
  phone([Phone or laptop]) --> front[Front door<br/>load balancer and cache]
  front --> api1[Web app copy 1] & api2[Web app copy 2]
  api1 & api2 --> db[(PostgreSQL<br/>people, items, claims)]
  api1 & api2 --> s3[(Photo storage<br/>S3)]
  api1 & api2 --> line[[Waiting lines<br/>Redis streams]]
  api1 & api2 -.-> google([Google or a<br/>university])
  line --> w1[Worker 1] & w2[Worker 2]
  w1 & w2 --> s3 & db & vec[(Vector search<br/>Qdrant)] & mail([Mail server])
```

The web app only saves the photo and puts a job in the line, so it answers in milliseconds. The workers do the heavy part:

1. **Find the object** and cut it out. The room behind it is never shown to anyone.
2. **Look at it** in four directions and turn that into one list of 512 numbers. Photos of the same thing get similar numbers.
3. **Read** the words printed on it, name its kind and colours, and blur the words in the public picture. They become the question for the owner.
4. **Search** the numbers of everything on the shelf. This takes milliseconds and stays fast when the shelf grows. When no other photo is waiting, the first answer appears two or three seconds after the upload.
5. **Take a second look** at the best three only, point by point. This takes a few seconds and makes the answer more certain. Those are the lines in the picture above.

A clear match with the right answer is approved without anybody at the desk, as long as the owner's own photo shows the words that we blurred. Everything else goes to a person.

In a test with 20 things hidden among 3,000 other photos, the right one came first in 93 of 100 searches. [docs/matching.md](docs/matching.md) shows how that was measured, and which things are hard.

## What happens when it grows

| When | Then |
| --- | --- |
| twice as many people visit | More copies of the web app start. They are [stateless](docs/scaling.md#the-web-app-copies-that-remember-nothing), so the load balancer can send anybody to any copy. |
| a thousand photos arrive at once | They wait in a [queue](docs/scaling.md#the-photos-a-waiting-line-and-as-many-workers-as-needed), and more workers start. The line gets longer, but the website does not get slower. |
| the shelf gets ten times as full | A [vector index](docs/scaling.md#searching-not-everything-with-everything) finds the closest few without looking at the rest. |
| one database is not enough | The tables are [partitioned by month and sharded by place](docs/scaling.md#the-data-each-kind-in-the-place-that-suits-it), and read-only replicas answer the questions that may be a second old. |
| a machine breaks | Nothing is stored in it. Another copy [takes over](docs/scaling.md#tested-by-breaking-it), and a job that was half done starts again. |
| a university joins | Its people sign in with the [account they already have](docs/scaling.md#signing-in-trust-instead-of-another-password). |
| the desk gets busy | Clear cases [arrange themselves](docs/scaling.md#the-process-people-only-see-the-exceptions), so people only see the doubtful ones. |
| it has to move to other machines | Everything that should run is [written down](docs/scaling.md#the-machines-replaceable-and-written-down), from the containers to the cluster. |

On Kubernetes, copies and workers come and go by themselves. On one computer you start them with one line, as in step 5 of the demo. [docs/scaling.md](docs/scaling.md) explains each of these decisions, and where it ends.

## Safety and privacy

- **Passwords** are stored as Argon2id hashes. Guessing stops after ten tries, and a new password signs out every other device.
- **Keys, cards, passports and medicine** are never shown to others, only drawn. A clear photo of a key is enough to copy it.
- **A copy of our own picture proves nothing.** Somebody could save it from the shelf and send it in as "my photo". The words are blurred in it, so that claim always goes to the desk.
- **Two identical things** look identical to any camera. That is why a match alone never hands anything over.
- Photos lose their position, are deleted after a time that the place chooses, and go at once when somebody deletes their account. In the account you can also download everything that is known about you.

Descriptions work in English only. The people in the demo share one public password. `sh setup.sh` takes them away before you use Sherlost for real.

## Working on it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r server/requirements/dev.txt && pip install --no-deps rapidocr-onnxruntime==1.2.3
pip install onnx && python tools/build_models.py      # or copy models/ out of the worker image
cd server && SECRET_KEY=$(openssl rand -hex 32) python -m pytest
```

The tests need PostgreSQL, Redis and Qdrant on their usual ports. The tests with the real models are skipped when the models are missing.

GitHub does this after every change. It also starts the whole app like on a laptop, plays the story from signing up to collecting in a real browser, kills parts of it while people are clicking, loses all data and puts a backup back, and does most of it once more on a Kubernetes cluster.

For a new version, raise the number in `server/pyproject.toml`, `web/package.json` and `deploy/chart/Chart.yaml`, write in `CHANGELOG.md` what is new, and [publish a release](https://github.com/Amirkt20/sherlost/releases/new) with that number as its tag, such as `v1.0.0`. GitHub adds the notes, a file to download, and images for Intel and Arm.

| Folder | What is in it |
| --- | --- |
| `server/sherlost/core` | The business: words, states and decisions. No database, no network |
| `server/sherlost/app` | What happens to a photo after the upload, and the mails |
| `server/sherlost/infra` | PostgreSQL, Redis, Qdrant, S3, mail and signing in |
| `server/sherlost/api` | The web addresses, one per step of the process |
| `server/sherlost/vision` | The models |
| `web` | The screens (React) and the front door (nginx) |
| `deploy` | The chart for Kubernetes, and OpenTofu for the cluster itself |
| `tools` | Building the models, measuring, playing the story in a browser, breaking things on purpose |
| `demo` | The demo people, places and photos, with [their sources](demo/CREDITS.md) |

## Built with

OpenCLIP ViT-B/16 (MIT), U²-Net (Apache 2.0), DISK and LightGlue (Apache 2.0), RapidOCR (Apache 2.0), PostgreSQL, Valkey, Qdrant, SeaweedFS, nginx, FastAPI and React. The font is Sofia Sans (OFL), the icons are Phosphor (MIT).

## Licence

The code is free to use under the [MIT licence](LICENSE). The demo photos and the vision models are not part of that. The photos have the licences in [demo/CREDITS.md](demo/CREDITS.md), and the models have the ones named above.
