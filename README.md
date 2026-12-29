# Sherlost

**Lost and found that recognises things by looking at them.**

Somebody finds a backpack and takes one photo. You lost a backpack and show an old picture of it. Sherlost compares the two, shows you *why* it thinks they are the same, asks a question that only the owner can answer, and gives you a code to collect it.

![The start page](docs/start.jpg)

| The shelf of a station | Why it is the same backpack |
| --- | --- |
| ![The shelf](docs/shelf.jpg) | ![A match with the details that both photos share](docs/match.jpg) |

## What it does

- **For somebody who lost something:** one old photo or a description is enough. A mail follows when it turns up, today or in three weeks.
- **For somebody who found something:** take one photo. Sherlost cuts the thing out, names it, and hides the printed words and the room behind it.
- **For the desk:** clear cases arrange themselves. People only decide about the doubtful ones, and hand things over with a code.
- **For a station, school, gym or festival:** open your own place in two minutes, invite your colleagues, and hang up the poster with the QR code.

Everybody signs in with an e-mail address and a password, or with Google.

## Start it

You need Docker with 3 GB of memory (Docker Desktop, or `colima start --cpu 4 --memory 4`).

```bash
sh start.sh
```

Then open <http://localhost:8080>. The first start downloads a little over 1 GB, half of it for the vision models, and takes a few minutes. After that it takes seconds.

- **Mails** do not leave your computer. Read them in the test mailbox at <http://localhost:8025>.
- **Google** needs a key of your own before it lets people in. The button on the sign-in page tells you how to get one in five minutes, and so does [docs/google.md](docs/google.md).
- **For real people**, with your own domain and real mail: [docs/going-live.md](docs/going-live.md).
- **On Kubernetes**, with copies that come and go by themselves: [docs/kubernetes.md](docs/kubernetes.md).
- **Start over** with an empty shelf: `docker compose down -v`, then `sh start.sh`.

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

[docs/scaling.md](docs/scaling.md) explains each scaling decision and where it ends. [docs/matching.md](docs/matching.md) has the measurements.

## Safety and privacy

- **Passwords** are stored as Argon2id hashes. Guessing stops after ten tries, and a new password signs out every other device.
- **Keys, cards, passports and medicine** are never shown to others, only drawn. A clear photo of a key is enough to copy it.
- **A copy of our own picture proves nothing.** Somebody could save it from the shelf and send it in as "my photo". The words are blurred in it, so that claim always goes to the desk.
- **Two identical things** look identical to any camera. That is why a match alone never hands anything over.
- Photos lose their position, are deleted after a time that the place chooses, and go at once when somebody deletes their account. In the account you can also download everything that is known about you.

Descriptions work in English only. The people in the demo share one public password: set `DEMO=0` before anyone else can reach your Sherlost.

## Working on it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r server/requirements/dev.txt && pip install --no-deps rapidocr-onnxruntime==1.2.3
pip install onnx && python tools/build_models.py      # or copy models/ out of the worker image
cd server && SECRET_KEY=$(openssl rand -hex 32) python -m pytest
```

The tests need PostgreSQL, Redis and Qdrant on their usual ports. The tests with the real models are skipped when the models are missing.

GitHub does this after every change. It also starts the whole app like on a laptop, plays the story from signing up to collecting in a real browser, kills parts of it while people are clicking, and does the same once more on a Kubernetes cluster.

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
