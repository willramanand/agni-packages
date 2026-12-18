# SQL and StringView release probes

Run from the package repository. Use a fixed release compiler with its staged vendor archives, a disposable PostgreSQL server and a fresh output directory. The SQL probes issue only SELECT on PostgreSQL. SQLite uses a separate in-memory database in each process. Do not point SQL_BENCH_URL at a shared service.

The following PowerShell example compares the reviewed RC with the current checkout. Supply the local SQL_BENCH_URL in the shell environment before running the SQL cases. The sibling compiler's scripts/sql_servers.py can provision a disposable server for this purpose.

~~~powershell
$agni = (Get-Command agni -CommandType Application -ErrorAction Stop).Source
$root = Join-Path $env:TEMP ("agni-runtime-" + [guid]::NewGuid())
New-Item -ItemType Directory "$root/rc"
git archive --format=tar -o "$root/rc.tar" fa639cab -- packages/cord packages/sql-wire packages/sql-sqlite
tar -xf "$root/rc.tar" -C "$root/rc"
$variants = @('--variant', "rc=$root/rc/packages", '--variant', "final=$PWD/packages")
foreach ($suite in 'cord','sql') {
    python benchmarks/sql_runtime/run.py build --agni $agni --suite $suite --work "$root/$suite" @variants
    python benchmarks/sql_runtime/run.py check --suite $suite --work "$root/$suite" @variants
}
# Only after checks pass and the machine is quiet
foreach ($suite in 'cord','sql') {
    python benchmarks/sql_runtime/run.py time --suite $suite --work "$root/$suite" @variants --samples 10 --warmups 2
}
~~~

For offline checks or measurements, pass --cases empty pack prebuilt borrow stmt_args stmt_empty sqlite_args sqlite_empty to the SQL check or time command. To compare the historical generic Text and StringView implementations, include the pre-roadmap packages revision 1ddbcbfe using an additional --variant. The same StringView input goes to Cord Arg.flag in all revisions. The comparison includes the callee's two owned strings.

The runner saves build commands, binary and input hashes, source plans, and one JSON line per observation. A check uses three iterations per case and marks every observation unmeasured. A time run uses fixed operation counts, a deterministic shuffle and a reversed variant order on alternate rounds. The program checks results before exiting. The timer covers the loop, including operation cleanup. It excludes process startup, connection setup, initial PostgreSQL verification, explicit statement preparation, and output. Peak working set, when available on Windows, includes the whole process. Nanoseconds per operation are batch averages. For latency distributions, compare independent observations and retain the slowest.

| Cases | What they measure |
|---|---|
| empty, pack, prebuilt | Empty, two typed references, or a prebuilt reference slice passed to the same opaque barrier. No SQL encoding. |
| borrow | The actual WireArgs.bind_all path against a sink checking the exact integer sum, 64 text bytes per operation and zero param_copied calls. |
| sqlite_empty, sqlite_args | Identical row updates via Connection.exec_args using a literal or bound integer and text. Includes the driver's own cache behavior. |
| stmt_empty, stmt_args | The same updates on one Statement prepared before the loop. Each case verifies the affected rows and final value. |
| async_empty, async_args, async_stmt_empty, async_stmt_args | Construct and drop unpolled operations on an async connection or prepared statement. Before timing, both paths overwrite a 64-byte ASCII argument with an equally long replacement before polling. PostgreSQL checks full content equality against an independent string. Fresh calls confirm the changed value. |
| pg, async_pg | End-to-end loopback PostgreSQL round trips. Compare fa639cab and final with the same compiler to investigate release tracing overhead. Result includes server and scheduling noise. |
| flag | Construct and drop one Cord flag with a nonempty name, retaining the result behind the compiler barrier. |
