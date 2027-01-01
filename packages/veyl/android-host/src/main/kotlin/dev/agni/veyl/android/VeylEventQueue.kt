package dev.agni.veyl.android

import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

/**
 * Strict thread-ownership dispatcher:
 * - Main thread submits non-blocking owned event batches stamped with
 *   `(hostGeneration, sequence, monotonicNanos, coordSpaceGeneration)`.
 * - Dedicated single-threaded Veyl state owner drains and applies batches serially.
 * - Never blocks main thread on GPU rendering.
 */
class VeylEventQueue(
    private val bridge: VeylNativeBridge,
) {
    private val hostGen = AtomicLong(1L)
    private val sequence = AtomicLong(0L)
    private val coordSpaceGen = AtomicLong(1L)
    private val closed = AtomicBoolean(false)
    private val queue = ConcurrentLinkedQueue<() -> Unit>()
    private val scheduled = AtomicBoolean(false)

    private val stateExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "veyl-state-owner").apply { isDaemon = true }
    }

    fun currentHeader(): HostEventHeader = HostEventHeader(
        hostGeneration = hostGen.get(),
        sequence = sequence.incrementAndGet(),
        monotonicNanos = System.nanoTime(),
        coordSpaceGeneration = coordSpaceGen.get(),
    )

    fun bumpHostGeneration(): Long {
        sequence.set(0L)
        coordSpaceGen.incrementAndGet()
        return hostGen.incrementAndGet()
    }

    fun bumpCoordSpaceGeneration(): Long = coordSpaceGen.incrementAndGet()

    /** Non-blocking enqueue from Android main thread. Returns false if closed. */
    fun enqueueBatch(patches: List<StatePatch>, onResult: ((BatchOutcome) -> Unit)? = null): Boolean {
        if (closed.get()) return false
        val batch = StatePatchBatch(currentHeader(), patches.toList())
        return enqueue {
            val outcome = bridge.applyStateBatch(batch)
            onResult?.invoke(outcome)
        }
    }

    fun enqueuePointer(action: PointerAction, sample: PointerSample): Boolean {
        if (closed.get()) return false
        return enqueue { bridge.dispatchPointer(action, sample) }
    }

    fun enqueueKey(sample: KeySample): Boolean {
        if (closed.get()) return false
        return enqueue { bridge.dispatchKey(sample) }
    }

    fun enqueueCancelGestures(): Boolean {
        if (closed.get()) return false
        return enqueue { bridge.cancelGestures() }
    }

    private fun enqueue(task: () -> Unit): Boolean {
        if (closed.get()) return false
        queue.add(task)
        if (scheduled.compareAndSet(false, true)) {
            stateExecutor.execute { drainLoop() }
        }
        return true
    }

    private fun drainLoop() {
        try {
            while (!closed.get()) {
                val task = queue.poll() ?: break
                task()
            }
        } finally {
            scheduled.set(false)
            if (!closed.get() && !queue.isEmpty() && scheduled.compareAndSet(false, true)) {
                stateExecutor.execute { drainLoop() }
            }
        }
    }

    fun close() {
        if (closed.compareAndSet(false, true)) {
            queue.clear()
            stateExecutor.shutdown()
        }
    }
}
