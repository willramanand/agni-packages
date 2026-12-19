# System Monitor

This sample uses [Lumen](../../../design_systems/lumen/README.md) through the package entry in `veyl.json`. The UIX 2 component binds its selected view to a stable tab ID. The host supplies typed tabs, subsystem budgets and log lines. Each list is keyed by ID, so an updated label or a change in order keeps the same row identity.

With the Veyl SDK installed, run the following from this directory.

```sh
agni build
agni run
```

The headless example loads the generated bundle beside the executable, mounts `SystemMonitor` with sample data and reads back the tab count. Expect `System Monitor ready with 3 views`. The three initial IDs map to Overview, Processes and Logs. The telemetry and export controls demonstrate UI state with illustrative data.

The [integration test](../../../tests/uix_lumen.agni) exercises more than four tabs, keyboard selection, focus after sorting, keyed log updates, themes and the compatibility controls.
