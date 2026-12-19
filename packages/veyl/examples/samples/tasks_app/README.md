# Tasks and notes

[TasksApp.uix](TasksApp.uix) owns presentation and editing. Each checkbox renders a [Task](Types.uix) with a stable integer key. It emits one typed edit carrying the operation and row identity. [Checklist](tasks.agni) keeps the data, allocates IDs, applies edits, tracks one level of undo and publishes counts and visible rows together. Reset All restores the four starter tasks. Adding another row requires no new fields or handlers.

## Run the example

From the Veyl package root, with Agni on PATH, run the headless sample and its input and focus controls.

```sh
python -B -m unittest discover -s tests/tools -p test_tasks.py -v
```

The test builds a real runtime and generated client unless `VEYL_CLI` and `VEYL_RUNTIME` select paired prebuilt tools. The [client](../../../tests/abi/generated/tasks_host.agni) mounts the sample through the shared ABI, adds a fifth item, orders and filters the list, completes that item, undoes the change and resets the list. The [focus control](../../../tests/abi/generated/tasks_focus.agni) verifies keyboard focus and accessibility projection on a surviving key and exercises the original UIX 1 project.

## Integrate the controller

Generate the Agni modules with `veyl build veyl.json -o build/tasks.uib --meta-dir build/meta --bindings-dir build/gen --lang agni`. Include the generated type tree, [veyl.agni](../../../bindings/agni/veyl.agni), [veyl_views.agni](../../../bindings/agni/veyl_views.agni) and `tasks.agni` in the host module root. Install the paired runtime beside the executable. Mount once, then update the controller after pumping events on the UI thread.

```agni
let ui = try TasksApp.mount_from(&window, &bundle);
var model = try Checklist.attach(&window, &ui);
discard try app.pump(0);
try model.update(&window, &ui);
```

Text matching folds ASCII case and preserves UTF-8. The local view supports source order, numeric key order, folded text order, and marked-first order. Ties keep their input order. Counts cover all input and matching rows before paging. Selection indices belong to this exact input generation. Use stable keys for subsequent edits. The example keeps one local page, limits creation to 256 rows, and patches an individual toggle when the full list is visible.

## Large models

For a remote or lazy model, allocate a fresh nonzero query serial whenever search, ordering or page changes. Send the host the query and request only its page. Supply a `Page<T>` with its serial, starting offset, total count, matching count and owned rows. Call `accept_page` with the current query before publishing. The provider owns global ordering, counts and uniqueness across pages. The helper checks the current page only. A stale serial, wrong offset, incomplete range, duplicate visible key, failed predicate or out-of-order response fails before changing the UI.

A local projection accepts up to 4,096 source rows and 16 MiB of projected text. Pages have at most 256 rows and search terms at most 4,096 bytes. The sample's million-row provider test validates a two-row tail using exactly two projections. It checks the host contract without materializing the rest of the model.
