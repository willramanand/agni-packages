package dev.agni.veyl.android

/**
 * Retained non-Activity session controller (holds zero Activity/View references so config
 * changes never leak the Activity!). Supports full lifecycle, memory pressure checkpointing,
 * bounded versioned process-death save/restore, and idempotent close.
 */
class VeylSessionController(
    val bridge: VeylNativeBridge,
    density: Float = 2.625f,
    fontScale: Float = 1.0f,
) {
    val eventQueue = VeylEventQueue(bridge)
    val surface = VeylSurfaceController(bridge, eventQueue, density, fontScale)
    val a11yTree = VeylA11yVirtualTree()

    var lifecycle: LifecyclePhase = LifecyclePhase.CREATED
        private set
    var transitionCount: Long = 0L
        private set
    var restoreCount: Long = 0L
        private set
    var checkpointCount: Long = 0L
        private set

    fun onStart() {
        if (lifecycle == LifecyclePhase.CLOSED) return
        lifecycle = LifecyclePhase.STARTED
        transitionCount++
    }

    fun onResume() {
        if (lifecycle == LifecyclePhase.CLOSED) return
        lifecycle = LifecyclePhase.RESUMED
        surface.setPaused(false)
        transitionCount++
    }

    fun onPause() {
        if (lifecycle == LifecyclePhase.CLOSED) return
        lifecycle = LifecyclePhase.PAUSED
        surface.setPaused(true)
        transitionCount++
    }

    fun onStop() {
        if (lifecycle == LifecyclePhase.CLOSED) return
        lifecycle = LifecyclePhase.STOPPED
        surface.setPaused(true)
        checkpointCount++
        transitionCount++
    }

    fun onTrimMemory(level: Int): String? {
        if (lifecycle == LifecyclePhase.CLOSED) return null
        if (level >= 20) {
            surface.setPaused(true)
        }
        checkpointCount++
        return bridge.onMemoryPressure(level)
    }

    fun saveStatePayload(): String? {
        checkpointCount++
        return bridge.checkpointState().encode()
    }

    fun restoreStatePayload(payload: String): Boolean {
        if (lifecycle == LifecyclePhase.CLOSED) return false
        val snap = RecoverySnapshot.decode(payload) ?: return false
        val ok = bridge.restoreState(snap)
        if (ok) {
            restoreCount++
            transitionCount++
        }
        return ok
    }

    /** Idempotent close: safe to invoke multiple times. */
    fun close() {
        if (lifecycle == LifecyclePhase.CLOSED) return
        lifecycle = LifecyclePhase.CLOSED
        surface.onSurfaceDestroyed()
        eventQueue.close()
        bridge.close()
        transitionCount++
    }
}
