# How it scales, and where that ends

**Growing** means twice the visitors need twice the machines and twice the staff. **Scaling** means they need less than that. Each part below says what was done for that and what its limit is.

## The process: people only see the exceptions

A desk that checks every item by hand is the real bottleneck. When a match is clear, the owner knows what is printed on the item and their own photo shows it too, the claim is approved without the desk. The manager sets how sure is sure enough, without a new release.

A new place needs nobody from us either: its manager opens it, invites the team with a link and prints the poster.

*Limit:* handing something over still takes a person. That is on purpose.

## The words: one language for the desk and the code

The code uses the words of a lost property desk: *item, report, match, claim, hand over*. Each step of the process is one address of the web app, guarded by the role that takes it:

| Role | May |
| --- | --- |
| Finder | hand in an item, and correct what the app made of it |
| Owner | report a loss, and claim an item |
| Desk | decide about the doubtful claims, and hand over |
| Manager | set the rules, invite the team, close the place |

The rules themselves are plain functions in `server/sherlost/core`. They know nothing about databases or networks, so they can be tested in milliseconds and stay the same when the technology around them changes.

## The web app: copies that remember nothing

A signed token travels with each request, and everything else is in the database, so any copy can answer any request. The front door finds new copies by itself and skips broken ones. The phone makes the id of a new item (UUIDv7), so no copy has to ask another one for a number, and sending a form twice creates one item.

Who you are and what you may do is asked on every request. That answer is kept for half a minute in a memory that *all* copies share. When a copy changes it, it is gone for all of them at once. A memory inside each copy would be faster still, but then you could be a manager on one copy and a visitor on the next.

*Limit:* all copies share one database.

## Signing in: trust instead of another password

Sherlost has its own accounts, and also trusts others to say who somebody is: Google, or the provider of a university. That is a *federation*. The standard is OpenID Connect, and the code is the same for every provider.

A place chooses whom it trusts. A university can say that only confirmed addresses of its own domain may report and claim. New students can start at once, without an administrator who makes accounts for them.

*Limit:* a confirmed address stays confirmed, also after somebody left the university. And who works at which desk is decided in Sherlost, not by the provider.

## The photos: a waiting line and as many workers as needed

Looking at a photo takes one or two seconds of calculating, saving it takes milliseconds. So the web app only puts a job in the line. A busy hour makes the line longer, not the website slower.

- There are three lines. Work that somebody is waiting for goes first, and the slow second look comes after it. Mail has its own line, so a slow mail server never holds up a photo.
- A worker shows a sign of life every 20 seconds. When it stops halfway, another one takes over its job after a minute. Every step can be repeated without harm.
- The job is written to the database together with the item (the *outbox*). When the queue is down, the work waits there.
- A job that fails four times is put aside, so it cannot block the rest.
- On Kubernetes the length of the line decides how many workers there are.
- When no worker is there at all, photos wait and searching goes on in a simpler way, by kind and colour.

*Limit:* one photo is always looked at by one worker, so the first answer never comes faster than that.

## Searching: not everything with everything

Comparing each lost thing with each found thing means 100 times the work when both grow ten times. Two steps avoid that. The vector index finds the closest few without looking at the rest, and the expensive comparison only sees the best three. The index is divided by place, so a busy station does not slow down a small gym.

## The data: each kind in the place that suits it

| Data | Where | Why |
| --- | --- | --- |
| People, items, reports, claims | PostgreSQL | Needs transactions |
| Photos | S3 storage | Large, never changed, cheap |
| Vectors | Qdrant | Searches by likeness |
| Jobs, live messages, limits, shared memory | Redis | Fast and short-lived |

- **Strict where it matters (ACID).** One item can be promised to one person only. The database itself guards that with a unique index, so it also holds when two desks press *Approve* at the same moment on two different machines.
- **Relaxed where it does not (BASE).** A new photo may appear in the search a few seconds later. The index is never trusted: PostgreSQL has the last word on what is still on the shelf.
- **Partitions by month.** The ids start with the time, so the tables are cut at the first id of each month. A lookup by id goes straight to one month.
- **Shards by place.** Every address contains the place, so each request needs one shard for its things. `DATABASE_URLS` takes several databases, and a column in `orgs` says where each place lives. People and teams stay together on the first shard, because they are small and belong to every place.
- **Read-only copies.** Lists and numbers can come from a replica (`DATABASE_REPLICA_URLS`). Anything you just changed is always read from the original.

*Limit:* moving a place to another shard is not automated. One very large place would still need to be split.

## The machines: replaceable, and written down

Nothing is stored inside the web app or a worker. Stop one, start another: they are cattle, not pets. What should run is a text file in Git, and a machine makes it so:

| File | What it describes |
| --- | --- |
| `server/Dockerfile`, `web/Dockerfile` | what is inside each container |
| `docker-compose.yml` | everything on one computer |
| `deploy/chart` | the same on Kubernetes, with automatic scaling |
| `deploy/tofu` | the cluster itself, with OpenTofu |
| `.github/workflows` | tests, building the images for Intel and Arm, and a rehearsal of all of the above |

## Tested by breaking it

`tools/rehearsal.py` lets twenty people click around while photos come in. Meanwhile a web copy and a worker are killed and the waiting line disappears for four seconds. GitHub does that after every change:

| | Clicks | Without an answer | Photos on the shelf | 95% of the answers within |
| --- | --- | --- | --- | --- |
| One computer with Docker (Arm, 2 processors) | 5,531 | 0 | 20 of 20 | 45 ms |
| Kubernetes, also with an update to a new version (Intel, 2 processors) | 4,677 | 0 | 20 of 20 | 130 ms |

## Beyond technology

- **Privacy.** The position in the photo is removed, the room is cut away, printed words are blurred, and pictures of keys, cards and medicine are not shown. All photos, of found and of lost things, are deleted after a period that the place chooses.
- **Trust.** The app shows why it thinks that two things are the same, and the doubtful cases always go to a person.
- **Cost and energy.** The models are shrunk to 8 bits and run on an ordinary processor. A worker needs 0.7 GB of memory and no graphics card.
