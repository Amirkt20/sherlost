# What is new

## 1.0.1

- `sh share.sh` waits until the internet knows the new address. Before, a phone could ask too early and hear that it does not exist.
- The code has the MIT licence, and the README explains Sherlost to everybody.

To start it, download `sherlost.zip`, unpack it, and type `sh start.sh` in its folder. An earlier Sherlost keeps its data and its settings.

## 1.0.0

The first version for real use.

**For people who lost or found something**

- One photo is enough. Sherlost cuts the thing out, reads what is printed on it, and hides those words from everybody else.
- A match shows why it is the same thing, and asks a question that only the owner can answer.
- A mail follows when something turns up later.

**For the place**

- Open your own lost and found in two minutes. A guide walks you through the first time.
- Clear cases arrange themselves. The desk decides about the others and hands things over with a code.
- Invite colleagues, choose who may report and claim, and hang up a poster with a QR code.

**To run it yourself**

- `sh start.sh` starts everything on one computer.
- `sh share.sh` opens it on phones, `sh setup.sh` adds Google and real mail, and `sh backup.sh` keeps a copy.
- With a domain name, it gets its own certificate and runs on a small server. On Kubernetes, copies come and go by themselves.

**How to start**

Download `sherlost.zip` from the release and unpack it. You need Docker with 3 GB of memory. Then:

```
cd sherlost && sh start.sh
```

A newer version finds the data and the settings of an older one by itself.
