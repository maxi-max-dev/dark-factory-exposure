# Exposure — stage 1: how to build and run it

Python 3.12, standard library only. Nothing is installed and nothing is fetched at run
time: the image needs no outbound network.

## Build

From this folder (`stage-1/`):

```sh
docker build -t exposure-stage-1 .
```

## Run

```sh
docker run --rm -p 8080:8080 -e PORT=8080 exposure-stage-1
```

The service answers on `http://127.0.0.1:8080`. `GET /health` answers `200` as soon as
the container is up, well inside the 60 s the spec allows.

To publish on another port, map it and keep `PORT` in step with it:

```sh
docker run --rm -p 9090:9090 -e PORT=9090 exposure-stage-1
```

## Running it from source

The service is the package `exposure/`, so it starts with `python3 -m exposure` from
this folder. `PORT` is the port it answers on and `EXPOSURE_STATE_DIR` is where it keeps
the state:

```sh
EXPOSURE_STATE_DIR=/tmp/exposure PORT=8231 python3 -m exposure
```

It needs nothing installed and nothing fetched: Python 3.12 and the standard library
are enough. The same two variables work in the container, where `PORT` comes from the
environment and the state lives in `/data`.

## Where the state is kept

The state lives in `/data/state.log` inside the container: an append-only log of the
changes, one JSON record per line, of which the state is the fold. Every accepted change
appends a record and flushes it to disk before the answer goes out, so the state — and
every answer the service has sent — survives a restart of the container, including one
that gives the process no chance to shut down:

```sh
docker run --rm -p 8080:8080 -e PORT=8080 exposure-stage-1   # write some state
docker restart <container>                                    # the state is still there
```

Set `EXPOSURE_STATE_DIR` to keep the state somewhere else (a mounted volume, say):

```sh
docker run --rm -p 8080:8080 -e PORT=8080 -e EXPOSURE_STATE_DIR=/state exposure-stage-1
```

## What it answers

| Endpoint | Who | What |
|---|---|---|
| `GET /health` | anyone | `200` once the service is ready |
| `POST /_test/reset` | anyone | replaces all state with the body given, answers `204` |
| `GET /deployments/{deployment_id}` | the owning team, ops | the deployment as it is now |
| `POST /tokens` | ops | gives the feed, the scanner or a team a new token |

Every other endpoint of the stage comes with the work items that follow this one.

## Trying it

With the container running, reset a small fleet and read it back:

```sh
curl -sS -X POST http://127.0.0.1:8080/_test/reset -H 'Content-Type: application/json' -d '{
  "teams": [{"team_id": "t1", "token": "team-token-t1"}],
  "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
  "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token"
}'

curl -sS http://127.0.0.1:8080/deployments/d1 -H 'Authorization: Bearer team-token-t1'
```

`checks/selfcheck.py` exercises the whole of this stage's foundation against a running
service, with the standard library alone. Run it from this folder on the host, against
the address the service answers on:

```sh
python3 checks/selfcheck.py http://127.0.0.1:8080
```

`checks/restart.sh` checks that the state survives a container that is killed with
SIGKILL and started again:

```sh
sh checks/restart.sh exposure-stage-1 http://127.0.0.1:8080
```

## The source

| File | What it holds |
|---|---|
| `exposure/__main__.py` | the entry point: the port from `PORT`, the state from `EXPOSURE_STATE_DIR` |
| `exposure/server.py` | the HTTP server: threaded, HTTP/1.1, standard library only |
| `exposure/app.py` | the routes, the order a request is checked in, the handlers |
| `exposure/validation.py` | the checks a request body must pass |
| `exposure/state.py` | the state, and the log it is the fold of |
| `exposure/errors.py` | the refusals and their codes |
