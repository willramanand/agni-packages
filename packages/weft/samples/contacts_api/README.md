# Contacts API Sample

Canonical Weft target reference application (typed in-memory store).

## Endpoints

| Method | Path | Policy | Notes |
| --- | --- | --- | --- |
| `GET` | `/contacts` | `contacts.read` | `accountId`, `limit` (default 25, range 1..100), `cursor`, `tag` (absent/empty/ordered repeated) |
| `POST` | `/contacts` | `contacts.write` | Returns `201` + `Location: /contacts/{id}` or `409` (`contacts.duplicate_email`) |
| `GET` | `/contacts/{id}` | `contacts.read` | Returns `200` or `404` (`contacts.not_found`) |
| `PUT` | `/contacts/{id}` | `contacts.write` | Optimistic version check (`expected_version`) -> `200` or `412` |

## Run & Test

```sh
CONTACTS_READ_KEY=dev-read CONTACTS_WRITE_KEY=dev-write agni run
agni test
```

> Wave 3 upgrades `PUT /contacts/{id}` with `PATCH /contacts/{id}` (`PatchField<T>`) and strong `If-Match` preconditions (`428`/`412`/`409`).
