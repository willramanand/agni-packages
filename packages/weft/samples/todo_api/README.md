# todo_api: weft showcase

Small todo CRUD API using every weft milestone so far: host + DI + typed config (M1); filters,
error advice, binding, negotiation, test kit (M2); API-key auth, OpenAPI + docs, ops, and a
WebSocket change feed (M3).

| Path | What |
|---|---|
| `GET /api/v1/todos`, `GET /api/v1/todos/{id}` | anonymous reads (`Accept: application/json` or `text/plain`) |
| `POST /api/v1/todos`, `PUT/DELETE /api/v1/todos/{id}`, `POST /api/v1/todos/{id}/attachment` | need the API key (role `writer`) |
| `GET /openapi.json`, `GET /docs` | OpenAPI 3.1 spec + self-hosted explorer (no CDN) |
| `GET /health/live`, `GET /health/ready`, `GET /metrics` | probes + Prometheus exposition |
| `GET /ws/todos` (WebSocket) | change feed: send any text frame, get `{cursor, events}` since the last reply |

## API key

`auth.api_key` (min 16 chars, no built-in default: missing -> the host refuses to build). Layers:
`config.toml` < env `TODO_AUTH__API_KEY`. The value in `config.toml` is a **demo key, not a secret**;
it only serves the loopback listener in `src/main.agni`. Set a random key through the env var for
anything else. Send it as `X-API-Key: <key>` or `Authorization: ApiKey <key>`.

## Run

```sh
agni run                     # from this directory; listens on 127.0.0.1:8080
curl -i localhost:8080/api/v1/todos
curl -i -X POST localhost:8080/api/v1/todos -H 'Content-Type: application/json' \
     -d '{"title":"Milk","priority":"low","slug":null}'                       # 401
curl -i -X POST localhost:8080/api/v1/todos -H 'X-API-Key: demo-only-insecure-todo-key' \
     -H 'Content-Type: application/json' -d '{"title":"Milk","priority":"low","slug":null}'  # 201
curl localhost:8080/metrics
```

`/metrics` is anonymous here: loopback demo; production -> `OpsConfig.metrics_require_auth`.
`todo.access_log` (default `true`) toggles the JSON access log on stderr; the tests turn it off.

Open <http://localhost:8080/docs> for the explorer. WebSocket handshakes from another origin get
`403` (same-origin default); non-browser clients without `Origin` connect.

## Test

`agni test` (in-memory + live HTTP; no fixed ports).

## API key storage

The sample binds the API key into a `SecretString` and validates its length as 16 to 256 Unicode scalar values. It borrows the key while registering its authentication hash. Formatting the owner and displaying the registered configuration summary redact the value. Configuration sources, snapshots and incoming HTTP headers can still contain ordinary text. Keep those separate from logs.
