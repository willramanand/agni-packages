package dev.agni.veyl.android

/**
 * Android SurfaceView controller encapsulating:
 * - Generation-tagged `ANativeWindow` surface attach / resize / synchronous detach barrier
 * - Choreographer single-pending-callback frame pacing (zero submissions when idle/paused)
 * - Single-owner edge-to-edge WindowInsets forwarding
 * - Multi-pointer tracking (stable IDs, history, hover, stylus, wheel, hardware keys)
 * - Predictive back preview/commit/cancel forwarding
 *
 * Kept decoupled from direct Android widget inheritance so it runs identically in both
 * Android `SurfaceView` subclasses and pure JVM host tests.
 */
class VeylSurfaceController(
    private val bridge: VeylNativeBridge,
    private val eventQueue: VeylEventQueue,
    private val density: Float,
    private val fontScale: Float,
    private val touchSlopDp: Float = 8f,
) {
    var activeSurfaceGen: Long = 0L
        private set
    var frameCallbackPending: Boolean = false
        private set
    var isVisible: Boolean = false
        private set
    var isPaused: Boolean = true
        private set
    var detachBarriersCompleted: Long = 0L
        private set
    var frameRequestsCoalesced: Long = 0L
        private set
    var lastInsets: WindowInsetsSnapshot = WindowInsetsSnapshot()
        private set

    fun onSurfaceCreated(windowToken: Long, widthPx: Int, heightPx: Int, preTransform: Int = 0): Long {
        eventQueue.bumpHostGeneration()
        val gen = bridge.onSurfaceCreated(windowToken, widthPx, heightPx, preTransform)
        activeSurfaceGen = gen
        isVisible = widthPx > 0 && heightPx > 0
        bridge.updateMetrics(widthPx, heightPx, density, fontScale, 0, 0)
        return gen
    }

    fun onSurfaceChanged(widthPx: Int, heightPx: Int, preTransform: Int = 0): Boolean {
        val gen = activeSurfaceGen
        if (gen == 0L) return false
        isVisible = widthPx > 0 && heightPx > 0
        val ok = bridge.onSurfaceChanged(gen, widthPx, heightPx, preTransform)
        if (ok) {
            eventQueue.bumpCoordSpaceGeneration()
            bridge.updateMetrics(widthPx, heightPx, density, fontScale, 0, 0)
        }
        return ok
    }

    /**
     * Synchronous generation-tagged detach barrier:
     * cancels in-flight gestures, revokes frame scheduling, waits on bounded native ack gate.
     */
    fun onSurfaceDestroyed(timeoutNanos: Long = 250_000_000L): DetachResult {
        val gen = activeSurfaceGen
        frameCallbackPending = false
        isVisible = false
        eventQueue.enqueueCancelGestures()
        if (gen == 0L) {
            return DetachResult(generation = 0L, detached = true, timedOut = false, releasedWindowRef = false)
        }
        val res = bridge.onSurfaceDestroyed(gen, timeoutNanos)
        activeSurfaceGen = 0L
        detachBarriersCompleted++
        return res
    }

    fun onInsetsChanged(insets: WindowInsetsSnapshot): Boolean {
        if (insets == lastInsets) return false
        lastInsets = insets
        return bridge.updateInsets(insets)
    }

    fun setPaused(paused: Boolean) {
        isPaused = paused
        if (paused) {
            frameCallbackPending = false
            eventQueue.enqueueCancelGestures()
        }
    }

    /** Single-pending-callback Choreographer scheduling rule. */
    fun requestFrame(): Boolean {
        if (isPaused || !isVisible || activeSurfaceGen == 0L) return false
        if (frameCallbackPending) {
            frameRequestsCoalesced++
            return false
        }
        frameCallbackPending = true
        return true
    }

    fun onChoreographerVsync(timestampNanos: Long): Boolean {
        frameCallbackPending = false
        if (isPaused || !isVisible || activeSurfaceGen == 0L) return false
        return bridge.onVsync(timestampNanos)
    }

    fun onPointer(action: PointerAction, sample: PointerSample): Boolean =
        eventQueue.enqueuePointer(action, sample)

    fun onKey(sample: KeySample): Boolean =
        eventQueue.enqueueKey(sample)

    fun onFocusLost() {
        eventQueue.enqueueCancelGestures()
    }

    fun onPredictiveBackStarted(edge: Int): Boolean = bridge.onPredictiveBackStarted(edge)
    fun onPredictiveBackProgressed(progress: Float): Boolean = bridge.onPredictiveBackProgressed(progress)
    fun onPredictiveBackInvoked(): Boolean = bridge.onPredictiveBackInvoked()
    fun onPredictiveBackCancelled(): Boolean = bridge.onPredictiveBackCancelled()
}
