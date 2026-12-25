# sql-table

Single-table SQL query builders (`select`, `update`, `delete_from`) and CRUD helpers (`find`, `find_i64`, `insert`, `insert_auto`) built on `std::sql` metadata and dialects.

## Install

```sh
agni add sql-table
```

Or add to `agni.toml`:

```toml
[dependencies]
sql-table = "0.10.2"
```

Import as `sql_table` in Agni source files.

## Quickstart

Define a `@Table` record and render parameterized dialect-specific SQL without executing a query ([examples/quickstart.agni](examples/quickstart.agni)):

```agni
module main;

import sql_table;
import std::sql::dialect::Dialect;
import std::sql::error::SqlError;
import std::sql::value as sql_val;
import std::sql::value::SqlParam;
import std::string::String;

@sql_val::Table { name: "users" }
struct UserRow {
    @sql_val::PrimaryKey
    pub id: i64;

    @sql_val::Column { name: "display_name" }
    pub name: String;
}

fn main() fails SqlError {
    var q = try sql_table::select<UserRow>();
    try q.where_eq("id", SqlParam::of_i64(7));
    try q.order_by("name", sql_table::SortDir::asc);
    q.limit(5);
    let sel = try q.to_sql(Dialect::sqlite);
    assert(sel.params.len() == 2);

    var upd = try sql_table::update<UserRow>();
    try upd.set("name", SqlParam::of_text("Alice"));
    try upd.where_eq("id", SqlParam::of_i64(7));
    let upd_stmt = try upd.to_sql(Dialect::postgres, false);
    assert(upd_stmt.params.len() == 2);

    var del = try sql_table::delete_from<UserRow>();
    try del.where_eq("id", SqlParam::of_i64(7));
    let del_stmt = try del.to_sql(Dialect::sqlite, false);
    assert(del_stmt.params.len() == 1);
    return ok();
}
```

## Features

- **Metadata-checked columns** — Resolves struct field names and `@Column` overrides against `@Table` metadata; unknown names return `SqlErrorKind::unknown_field`.
- **Dialect-aware SQL rendering** — Quotes identifiers separately per schema and table component across SQLite, PostgreSQL, MySQL, and MSSQL, including pagination clauses.
- **Inspectable statements** — `to_sql` returns a `SqlStatement` containing the SQL string and bound `SqlParam` values.
- **Unfiltered-write checks** — `UpdateQuery::to_sql(..., false)` and `DeleteQuery::to_sql(..., false)` (plus `.exec` / `.exec_tx`) return `unfiltered_update` / `unfiltered_delete` when `WHERE` is empty; pass `true` or call `.exec_all` / `.exec_all_tx` to opt in.
- **Generic executor helpers** — `find`, `find_i64`, `fetch_all`, `fetch_one`, `exec_update`, `exec_delete`, `insert`, and `insert_auto` work over any `SqlExecutor` (`Connection` or `Tx`).

## Common Patterns

### Executing on a `Connection` or `Tx`

```agni
let user = try sql_table::find_i64<UserRow>(&mut conn, 7);
let rows = try q.all(&mut conn);
discard try sql_table::insert_auto(&mut conn, &new_user);
discard try upd.exec(&mut conn);
discard try del.exec_tx(&mut tx);
```

### Schema-Qualified Tables

`@sql_val::Table { schema: "main", name: "items" }` renders `"main"."items"` on SQLite. `@sql_val::Table { name: "main.items" }` instead quotes a single table identifier `"main.items"`.

### Scope

- `sql-table` builds parameterized `SqlStatement` values and checks column names against struct metadata; it does not enforce authorization, row-level access control, business validation, or protection for SQL constructed outside these builders.

## License

MIT — see [LICENSE](LICENSE).
