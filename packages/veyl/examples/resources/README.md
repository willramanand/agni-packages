# Search results and a recoverable details panel

[Search.uix](Search.uix) uses an explicit integer-backed phase, a keyed row collection, and a separate fallback for the details panel. [The headless application](../../tests/uix_resources.agni) exercises this contract with a real scene. Run it from the Veyl package root with `agni test uix_resources --offline`.

Create one `Resource.new("phase")` per independent request stream. Keep the object and the scene on the UI thread. Begin a request to publish the pending state, give the worker its input and carry the returned ticket back with the result. The host decides how to start, stop or retry work.

* Use `resolve` to commit a page and its result count together. A zero count selects the empty state. Deliver the empty list too if old results should be discarded.
* Use `reject` with a display message for a failed request. A caller can begin a new request in response to the retry event.
* A superseded, cancelled or retired ticket returns false. A rejected batch returns the original state error and leaves the ticket current. `cancel` updates the presentation. Signal any background cancellation separately.

For a recoverable host operation, call `PanelBoundary.fail` with the user-facing message and a diagnostic containing the operation, source, line and detail. Only the message crosses into the UI. Keep the boundary with its owning scene. After a successful explicit retry, `recover` commits the replacement values and removes the fallback in one transaction. Validation, bundle loading and compiler errors use their own error paths.
