# weft

Opinionated HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework for Clynx, backed by `knot` (JWT/JWS/JWKS), `loom` (lifecycle/health), `validate`, and `http_conditional`.

## 5-Line Hello World

```cx
import weft;

fn main(): i32 {
    var hb = weft::Host.builder();
    hb.get("/", fn(_ctx: &mut weft::RequestContext): weft::Response { return weft::Response.text(200, "hello, weft"); });
    return match hb.run("127.0.0.1:8080") { ok() => 0, err(_) => 1 };
}
```

## Controller Example

```cx
import weft;
import weft::controller as ctrl;

@ctrl::Controller { prefix: "/api/items" }
struct ItemsController {}

@ctrl::Get { path: "/{id}" }
pub fn ItemsController.get(self: &Self, _ctx: &mut weft::RequestContext, id: weft::Route<i64>): weft::Response {
    return weft::Response.text(200, "ok");
}
```

## Check & Test

```sh
clynx check --target windows-x64 --test --lint
clynx check --target linux-x64 --test --lint
clynx test --test-jobs 4
```
