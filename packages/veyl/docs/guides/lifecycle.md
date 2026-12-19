# Observing component lifetimes in a SceneHost

Call `scene.observe_lifecycle()` once to receive notifications. It can be called before mounting or on an already mounted scene. Repeating the call is harmless. A scene without observation skips the tree walk and notification queue.

Drain `scene.drain_lifecycle()` after a successful mount or input update and before scheduling work. These are Agni scene notifications. They require no UIX syntax or ABI changes.

- `mount` records appear in owner order, parents first.
- `ready` records follow in reverse order after the component graph and bindings have committed. This says nothing about GPU presentation.
- `dispose` records appear child first. By then the scheduler has removed that scope's subscriptions, tasks, timers and undelivered completions.

Every event has a qualified `component` name, a `scope`, a `parent` scope and a `row_key` value. The root has an invalid parent scope. Components outside a keyed row have a `none_val` row key. Use the scope as the lifetime identity within this scene. Keep it paired with its scheduler.

```agni
scene.observe_lifecycle();
assert(scene.compile_and_mount_uix("@ui 2\n@component demo.Status\n<text>Online</text>"));
let events = scene.drain_lifecycle();
for (i in 0..events.len()) {
    if (events[i].phase == LifecyclePhase.ready) {
        let scope = events[i].scope;
        assert(scene.scheduler.subscribe(scope, "locale"));
        assert(scene.scheduler.schedule_timer(scope, "refresh", 1000, 1000).is_valid());
        assert(scene.scheduler.spawn_scoped(scope, "load", 0, "initial").is_valid());
    }
}
discard scene.scheduler.notify("locale", "en", 0);
discard scene.tick_animations(0);
let delivered = scene.scheduler.drain_completed();
assert(delivered.len() == 2);
scene.unmount_component();
```

Use a monotonic millisecond clock for task and timer deadlines. The first timer argument after its tag is an absolute deadline. A zero interval fires once. Repeating timers coalesce missed intervals and schedule from the latest tick. `notify` delivers one task per subscribed scope with the topic as its tag. Completion records carry that scope. Unsubscribing stops future notifications. Disposing the scope also removes queued work. External threads and resources remain the host's responsibility.

A compatible reload retains each scope at the same caller site, component name and keyed ancestry. A removed and subsequently reinserted row receives a fresh scope. The observer sees committed updates only. A failed reload or rolled-back batch leaves the previous scopes intact. Use `SceneHost.unmount_component()` for explicit teardown. When committing through the lower-level component API, drain lifecycle events before advancing the scheduler to reconcile the committed tree.

[The headless integration test](../../tests/uix_lifecycle.agni) covers nested components, keyed rows, a hot reload, rejected input, rollback, remount and cleanup.
