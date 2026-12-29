# Sherlost on Kubernetes

One computer is enough for one busy place. Kubernetes is for the step after that: it spreads the copies over many machines, brings dead ones back, and adds more when it gets busy. The folder `deploy/chart` describes all of it.

## Try it on your own computer

This makes a small cluster inside Docker, with everything in it. It needs about 8 GB of memory (`colima start --cpu 4 --memory 8`).

```bash
brew install kind kubectl opentofu
docker compose stop                                  # if the normal Sherlost is running, because both use port 8080
docker compose build front api worker demo
cd deploy/tofu && tofu init && tofu apply
```

Open <http://localhost:8080>. Everything is as you know it, also the test mailbox at <http://localhost:8025>.

[OpenTofu](https://opentofu.org) reads what should exist from `main.tf`, compares it with what does exist, and only changes the difference. Run `tofu apply` again and nothing happens. `tofu destroy` takes everything away.

## Watch it scale

```bash
kubectl get pods --watch
```

In a second window:

```bash
pip install httpx && python tools/rehearsal.py --kubernetes
```

Photos come in faster than one worker can look at them, and Kubernetes adds workers. Then a copy of the web app and a worker are killed, the waiting line disappears for some seconds, and a new version replaces the old one. At the end no click was without an answer and every photo is on the shelf. GitHub does the same after every change.

## Who decides how many copies there are

| Part | More copies when | Between |
| --- | --- | --- |
| Web app | the copies use more than 60% of the processor time they asked for | 2 and 10 |
| Workers | there are more than 5 photos in the line for each worker ([KEDA](https://keda.sh)) | 1 and 8 |
| Front door | fixed | 2 |

A worker is always busy when there is work, so its processor says the same for ten waiting photos as for ten thousand. That is why the length of the line decides.

## On a real cluster

1. Install [metrics-server](https://github.com/kubernetes-sigs/metrics-server) and [KEDA](https://keda.sh/docs/latest/deploy/), if they are not there yet.
2. Every release puts four images for Intel and Arm in the registry of GitHub. If the cluster may not fetch them, build them yourself with `docker compose build front api worker demo`, put them in your own registry, and use those names below. For a private registry, also give the cluster the password:

   ```bash
   kubectl create secret docker-registry sherlost-images --docker-server=ghcr.io --docker-username=<name> --docker-password=<token>
   ```

3. Write down what is different from `deploy/chart/values.yaml`:

   ```yaml
   url: https://lost.example.org
   contact: lost@example.org
   images:
     front: ghcr.io/amirkt20/sherlost/front:1.0.0
     api: ghcr.io/amirkt20/sherlost/api:1.0.0
     worker: ghcr.io/amirkt20/sherlost/worker:1.0.0
     demo: ghcr.io/amirkt20/sherlost/demo:1.0.0
     pullSecret: sherlost-images # only for a private registry
   ingress: { enabled: true, host: lost.example.org, className: nginx }
   mail: { url: "smtps://...", from: "Sherlost <lost@example.org>" }
   ```

4. `helm upgrade --install sherlost deploy/chart -f my-values.yaml`

The chart brings one PostgreSQL, one Redis, one Qdrant and one photo storage. They keep their data when they restart, but there is only one of each. For something that may never be down, use managed ones and fill in their addresses under `stores`. Several databases with a comma between them become shards, and `replicaUrls` takes their read-only copies.
