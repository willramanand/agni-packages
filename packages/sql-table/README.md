# sql-table

Type-checked single-table SQL query builders and CRUD helpers (`select`, `update`, `delete_from`, `find`, `insert`, `insert_auto`) built on `std::sql` (`@Table`, `@PrimaryKey`, `@Column`, `@AutoIncrement`, `SqlExecutor`, and `Dialect`).

Use `sql-table` when you want dialect-aware identifier quoting, compile/metadata-checked column names, inspectable `SqlStatement` output, and built-in guards against accidental unfiltered `UPDATE`/`DELETE` statements without adopting a full ORM.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add sql-table
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
sql-table = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
sql-table = { path = "../agni-packages/packages/sql-table" }
```

Import as `sql_table` in Agni source files.

## Quick Start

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

fn build_queries() fails SqlError {
    // Parameterized SELECT with verified column names and dialect pagination
    var q = try sql_table::select<UserRow>();
    try q.where_eq("id", SqlParam::of_i64(7));
    try q.order_by("name", sql_table::SortDir::asc);
    q.limit(5);

    let select_stmt = try q.to_sql(Dialect::sqlite);
    discard select_stmt; // SELECT "id", "display_name" FROM "users" WHERE "id" = ? ORDER BY "display_name" ASC LIMIT ?

    // Parameterized UPDATE (refuses empty WHERE unless exec_all / allow_unfiltered = true)
    var upd = try sql_table::update<UserRow>();
    try upd.set("name", SqlParam::of_text("Alice"));
    try upd.where_eq("id", SqlParam::of_i64(7));
    let upd_stmt = try upd.to_sql(Dialect::postgres, false);
    discard upd_stmt;

    // Parameterized DELETE (guarded against unfiltered deletes)
    var del = try sql_table::delete_from<UserRow>();
    try del.where_eq("id", SqlParam::of_i64(7));
    let del_stmt = try del.to_sql(Dialect::sqlite, false);
    discard del_stmt;

    return ok();
}
```

When you have a `std::sql::conn::Connection` or `Tx`, execute directly:

- `try q.all(&mut conn)` / `try q.one(&mut conn)` (or `sql_table::fetch_all(&mut conn, &q)` / `fetch_one` for any `SqlExecutor`)
- `try sql_table::find_i64<UserRow>(&mut conn, 7)`
- `try sql_table::insert(&mut conn, &user)` / `try sql_table::insert_auto(&mut conn, &user)`
- `try upd.exec(&mut conn)` / `try del.exec(&mut conn)` (or `.exec_tx(&mut tx)`)

## API Quick Reference

| Symbol | Purpose |
|---|---|
| `SortDir` | Ordering enum: `.asc`, `.desc` |
| `select<T>(): SelectQuery<T>` | Creates a `SELECT` builder for a `@Table` record `T` |
| `SelectQuery<T>` | `where_eq`, `where_ne`, `where_lt`, `where_lte`, `where_gt`, `where_gte`, `where_is_null`, `where_not_null`, `order_by`, `limit`, `offset`, `to_sql(dialect)`, `all`, `all_tx`, `one`, `one_tx` |
| `update<T>(): UpdateQuery<T>` | Creates a guarded `UPDATE` builder |
| `UpdateQuery<T>` | `set`, `where_*` predicates, `to_sql(dialect, allow_unfiltered)`, `exec`, `exec_tx`, `exec_all`, `exec_all_tx` |
| `delete_from<T>(): DeleteQuery<T>` | Creates a guarded `DELETE` builder |
| `DeleteQuery<T>` | `where_*` predicates, `to_sql(dialect, allow_unfiltered)`, `exec`, `exec_tx`, `exec_all`, `exec_all_tx` |
| `find<T, E>` / `find_i64<T, E>` | Fetches 0 or 1 row by `@PrimaryKey` on `Connection` or `Tx` |
| `fetch_all<T, E>` / `fetch_one<T, E>` | Generic `SqlExecutor` execution for `SelectQuery<T>` |
| `exec_update` / `exec_update_all` | Generic `SqlExecutor` execution for `UpdateQuery<T>` |
| `exec_delete` / `exec_delete_all` | Generic `SqlExecutor` execution for `DeleteQuery<T>` |
| `insert_sql<T>` / `insert<T, E>` / `insert_auto<T, E>` | Builds or executes `INSERT INTO ...` (with optional `@AutoIncrement` skip) |
| Errors | Returns `std::sql::error::SqlError` (`missing_table_metadata`, `unknown_field`, `unfiltered_update`, `unfiltered_delete`, `multiple_rows`, `unsupported_dialect_feature`, etc.) |

## Table names

`@sql_val::Table { schema: "main", name: "items" }` selects `"main"."items"` on SQLite. `@sql_val::Table { name: "main.items" }` instead selects a single table named `"main.items"`. Omitting the schema or setting it to the empty string leaves the name unqualified. Each component is quoted separately for the selected dialect.

## License

MIT — see [LICENSE](LICENSE).
