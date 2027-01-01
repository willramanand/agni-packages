package dev.agni.veyl.android

/**
 * Typed bridge status matching `abi/types.agni` and A7 host contract.
 */
enum class VeylHostStatus(val code: Int) {
    OK(0),
    QUEUED(1),
    INVALID_ARGUMENT(-1),
    STALE_HANDLE(-2),
    WRONG_THREAD(-3),
    VERSION_UNSUPPORTED(-4),
    SCHEMA_MISMATCH(-5),
    TYPE_MISMATCH(-6),
    READ_ONLY(-7),
    UNSUPPORTED(-9),
    BUSY(-16),
    INVALID_UTF8(-20),
    NON_FINITE(-21),
    APP_CLOSED(-23),
    INTERNAL(-25),
}

enum class LifecyclePhase {
    CREATED,
    ATTACHED,
    STARTED,
    RESUMED,
    PAUSED,
    STOPPED,
    SURFACE_LOST,
    CLOSED,
}

enum class PointerTool {
    FINGER,
    STYLUS,
    MOUSE,
    ERASER,
    UNKNOWN,
}

enum class PointerAction {
    DOWN,
    MOVE,
    UP,
    CANCEL,
    HOVER_ENTER,
    HOVER_MOVE,
    HOVER_EXIT,
    SCROLL,
}

enum class InsetOwner {
    NONE,
    HOST_WINDOW,
    VEYL_CONTENT,
}

data class InsetsDp(
    val left: Float = 0f,
    val top: Float = 0f,
    val right: Float = 0f,
    val bottom: Float = 0f,
)

data class WindowInsetsSnapshot(
    val statusBars: InsetsDp = InsetsDp(),
    val navigationBars: InsetsDp = InsetsDp(),
    val displayCutout: InsetsDp = InsetsDp(),
    val ime: InsetsDp = InsetsDp(),
    val owner: InsetOwner = InsetOwner.VEYL_CONTENT,
) {
    /** Single-owner rule: if host padded the SurfaceView, Veyl applies zero. */
    fun effectiveContentInsets(): InsetsDp {
        if (owner != InsetOwner.VEYL_CONTENT) return InsetsDp()
        return InsetsDp(
            left = maxOf(statusBars.left, navigationBars.left, displayCutout.left),
            top = maxOf(statusBars.top, navigationBars.top, displayCutout.top),
            right = maxOf(statusBars.right, navigationBars.right, displayCutout.right),
            bottom = maxOf(ime.bottom, navigationBars.bottom, displayCutout.bottom),
        )
    }
}

data class HostEventHeader(
    val hostGeneration: Long,
    val sequence: Long,
    val monotonicNanos: Long,
    val coordSpaceGeneration: Long,
)

sealed class StatePatchValue {
    data class BoolVal(val value: Boolean) : StatePatchValue()
    data class LongVal(val value: Long) : StatePatchValue()
    data class DoubleVal(val value: Double) : StatePatchValue()
    data class StringVal(val value: String) : StatePatchValue()
}

data class StatePatch(val name: String, val value: StatePatchValue)

data class StatePatchBatch(
    val header: HostEventHeader,
    val patches: List<StatePatch>,
)

data class BatchOutcome(
    val accepted: Boolean,
    val changed: Boolean,
    val noop: Boolean,
    val status: VeylHostStatus,
    val errorIndex: Int = -1,
    val errorField: String = "",
)

data class PointerSample(
    val pointerId: Int,
    val tool: PointerTool,
    val xDp: Float,
    val yDp: Float,
    val pressure: Float,
    val tiltRad: Float,
    val eventTimeNanos: Long,
    val historical: Boolean = false,
)

data class KeySample(
    val keyCode: Int,
    val unicodeChar: Int,
    val metaState: Int,
    val isDown: Boolean,
    val repeatCount: Int,
    val fromHardwareKeyboard: Boolean,
)

/**
 * Bounded, versioned serializable state persisted across process death.
 * Never holds pointers, native handles, Activity references, or surfaces.
 */
data class RecoverySnapshot(
    val schema: Int = SCHEMA_VERSION,
    val route: String = "list",
    val editorText: String = "",
    val selectionStart: Int = 0,
    val selectionEnd: Int = 0,
    val scrollOffsetY: Float = 0f,
    val darkTheme: Boolean = false,
    val calcQty: String = "",
    val calcPrice: String = "",
    val searchQuery: String = "",
    val selectedNoteId: Long = -1L,
) {
    companion object {
        const val SCHEMA_VERSION = 1
        const val MAX_BYTES = 65_536
        const val MAX_ROUTE_BYTES = 256
        const val MAX_TEXT_BYTES = 32_768
        private val FORBIDDEN_KEYS = setOf("pointer", "handle", "surface", "native_window", "activity")

        fun decode(payload: String): RecoverySnapshot? {
            if (payload.isEmpty() || payload.toByteArray(Charsets.UTF_8).size > MAX_BYTES) return null
            val lines = payload.split('\n')
            if (lines.firstOrNull() != "fn_state/1") return null
            var schema = 0
            var route = "list"
            var editorText = ""
            var selStart = 0
            var selEnd = 0
            var scrollTenths = 0L
            var dark = false
            var qty = ""
            var price = ""
            var query = ""
            var noteId = -1L
            for (i in 1 until lines.size) {
                val line = lines[i]
                if (line.isEmpty()) continue
                val eq = line.indexOf('=')
                if (eq <= 0) return null
                val k = line.substring(0, eq)
                val v = unescape(line.substring(eq + 1))
                if (k in FORBIDDEN_KEYS) return null
                when (k) {
                    "schema" -> schema = v.toIntOrNull() ?: return null
                    "route" -> route = v
                    "editor_text" -> editorText = v
                    "sel_start" -> selStart = v.toIntOrNull()?.takeIf { it >= 0 } ?: return null
                    "sel_end" -> selEnd = v.toIntOrNull()?.takeIf { it >= 0 } ?: return null
                    "scroll_tenths" -> scrollTenths = v.toLongOrNull()?.takeIf { it >= 0L } ?: return null
                    "dark_theme" -> dark = when (v) {
                        "1" -> true
                        "0" -> false
                        else -> return null
                    }
                    "calc_qty" -> qty = v
                    "calc_price" -> price = v
                    "search_query" -> query = v
                    "selected_note_id" -> noteId = v.toLongOrNull() ?: return null
                    else -> return null
                }
            }
            if (schema != SCHEMA_VERSION) return null
            if (route.toByteArray(Charsets.UTF_8).size > MAX_ROUTE_BYTES) return null
            if (editorText.toByteArray(Charsets.UTF_8).size > MAX_TEXT_BYTES) return null
            if (selStart > editorText.length || selEnd > editorText.length) return null
            return RecoverySnapshot(
                schema = schema,
                route = route,
                editorText = editorText,
                selectionStart = selStart,
                selectionEnd = selEnd,
                scrollOffsetY = scrollTenths / 10f,
                darkTheme = dark,
                calcQty = qty,
                calcPrice = price,
                searchQuery = query,
                selectedNoteId = noteId,
            )
        }

        private fun escape(s: String): String = buildString(s.length) {
            for (ch in s) when (ch) {
                '\\' -> append("\\\\")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\u0000' -> append("\\0")
                else -> append(ch)
            }
        }

        private fun unescape(s: String): String = buildString(s.length) {
            var i = 0
            while (i < s.length) {
                if (s[i] == '\\' && i + 1 < s.length) {
                    when (s[i + 1]) {
                        'n' -> { append('\n'); i += 2; continue }
                        'r' -> { append('\r'); i += 2; continue }
                        '0' -> { append('\u0000'); i += 2; continue }
                        '\\' -> { append('\\'); i += 2; continue }
                    }
                }
                append(s[i])
                i++
            }
        }
    }

    fun encode(): String? {
        if (schema != SCHEMA_VERSION) return null
        if (route.toByteArray(Charsets.UTF_8).size > MAX_ROUTE_BYTES) return null
        if (editorText.toByteArray(Charsets.UTF_8).size > MAX_TEXT_BYTES) return null
        if (selectionStart < 0 || selectionEnd < 0 || selectionStart > editorText.length || selectionEnd > editorText.length) return null
        if (!scrollOffsetY.isFinite() || scrollOffsetY < 0f) return null
        val encoded = buildString {
            append("fn_state/1\n")
            append("schema=").append(schema).append('\n')
            append("route=").append(escape(route)).append('\n')
            append("editor_text=").append(escape(editorText)).append('\n')
            append("sel_start=").append(selectionStart).append('\n')
            append("sel_end=").append(selectionEnd).append('\n')
            append("scroll_tenths=").append((scrollOffsetY * 10f).toLong()).append('\n')
            append("dark_theme=").append(if (darkTheme) "1" else "0").append('\n')
            append("calc_qty=").append(escape(calcQty)).append('\n')
            append("calc_price=").append(escape(calcPrice)).append('\n')
            append("search_query=").append(escape(searchQuery)).append('\n')
            append("selected_note_id=").append(selectedNoteId).append('\n')
        }
        return if (encoded.toByteArray(Charsets.UTF_8).size <= MAX_BYTES) encoded else null
    }
}

data class DetachResult(
    val generation: Long,
    val detached: Boolean,
    val timedOut: Boolean,
    val releasedWindowRef: Boolean,
)

data class VulkanCapabilitySummary(
    val compatible: Boolean,
    val missingFeatures: List<String>,
)

/**
 * Contract between Android Kotlin host views and native Veyl + Rhift engine.
 * Implemented by JNI adapter in production and deterministic fake in JVM tests.
 */
interface VeylNativeBridge {
    fun onSurfaceCreated(windowToken: Long, widthPx: Int, heightPx: Int, preTransform: Int): Long
    fun onSurfaceChanged(generation: Long, widthPx: Int, heightPx: Int, preTransform: Int): Boolean
    fun onSurfaceDestroyed(generation: Long, timeoutNanos: Long): DetachResult
    fun updateMetrics(widthPx: Int, heightPx: Int, density: Float, fontScale: Float, originX: Int, originY: Int): Long
    fun updateInsets(insets: WindowInsetsSnapshot): Boolean
    fun applyStateBatch(batch: StatePatchBatch): BatchOutcome
    fun dispatchPointer(action: PointerAction, sample: PointerSample): Boolean
    fun dispatchKey(key: KeySample): Boolean
    fun cancelGestures()
    fun onPredictiveBackStarted(edge: Int): Boolean
    fun onPredictiveBackProgressed(progress: Float): Boolean
    fun onPredictiveBackInvoked(): Boolean
    fun onPredictiveBackCancelled(): Boolean
    fun onVsync(timestampNanos: Long): Boolean
    fun onMemoryPressure(level: Int): String?
    fun queryCapabilities(): VulkanCapabilitySummary
    fun checkpointState(): RecoverySnapshot
    fun restoreState(snapshot: RecoverySnapshot): Boolean
    fun close()
}
