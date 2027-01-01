package dev.agni.veyl.android

/**
 * Identity key binding the bounded main-thread UTF-16 mirror to one exact editor revision.
 */
data class ImeMirrorKey(
    val sessionGen: Long,
    val editorId: Long,
    val editorGen: Int,
    val docRevision: Long,
) {
    fun sameEditor(other: ImeMirrorKey): Boolean =
        sessionGen == other.sessionGen && editorId == other.editorId && editorGen == other.editorGen
}

enum class ImeResult {
    OK,
    STALE_REVISION,
    STALE_EDITOR,
    BUFFER_LIMIT,
    INVALID_RANGE,
}

data class SurroundingTextWindow(
    val text: String,
    val selectionStartUtf16: Int,
    val selectionEndUtf16: Int,
    val offsetUtf16: Int,
    val redacted: Boolean,
)

/**
 * Custom IME bridge (`InputConnection` backing store) operating strictly on the main thread
 * with zero blocking on the Rhift GPU thread (A7-07).
 *
 * Guarantees:
 * - Bounded UTF-16 mirror keyed by `(sessionGen, editorId, editorGen, docRevision)`.
 * - Surrogate-pair and ZWJ/combining-mark safe deletion.
 * - Composing region / text, finishComposingText, batch edits, surrounding text windowing.
 * - Stale-revision rejection & resync flag.
 * - Sensitive-field redaction (never logged/dumped).
 */
class VeylImeMirror(
    initialKey: ImeMirrorKey,
    val sensitive: Boolean = false,
    private val maxUtf16Units: Int = 65_536,
    private val maxSurroundingUtf16: Int = 2_048,
) {
    var key: ImeMirrorKey = initialKey
        private set

    private val buffer = StringBuilder()
    var selStart: Int = 0
        private set
    var selEnd: Int = 0
        private set
    var compStart: Int = -1
        private set
    var compEnd: Int = -1
        private set
    var batchDepth: Int = 0
        private set
    var resyncRequired: Boolean = false
        private set
    var staleRejections: Long = 0L
        private set
    var lastEditorAction: Int = 0
        private set

    fun text(): String = buffer.toString()

    /** Safe log/dump representation — NEVER leaks sensitive text! */
    fun redactedSummary(): String = if (sensitive) "[REDACTED sensitive field]" else buffer.toString()

    fun beginBatchEdit() {
        batchDepth++
    }

    fun endBatchEdit(): Boolean {
        if (batchDepth == 0) return false
        batchDepth--
        return batchDepth == 0
    }

    private fun checkKey(expected: ImeMirrorKey): ImeResult {
        if (!key.sameEditor(expected)) {
            staleRejections++
            resyncRequired = true
            return ImeResult.STALE_EDITOR
        }
        if (key.docRevision != expected.docRevision) {
            staleRejections++
            resyncRequired = true
            return ImeResult.STALE_REVISION
        }
        return ImeResult.OK
    }

    private fun snapBack(pos: Int): Int {
        val clamped = pos.coerceIn(0, buffer.length)
        if (clamped > 0 && clamped < buffer.length && Character.isLowSurrogate(buffer[clamped]) && Character.isHighSurrogate(buffer[clamped - 1])) {
            return clamped - 1
        }
        return clamped
    }

    private fun snapForward(pos: Int): Int {
        val clamped = pos.coerceIn(0, buffer.length)
        if (clamped > 0 && clamped < buffer.length && Character.isLowSurrogate(buffer[clamped]) && Character.isHighSurrogate(buffer[clamped - 1])) {
            return clamped + 1
        }
        return clamped
    }

    private fun replaceRange(start: Int, end: Int, replacement: CharSequence): ImeResult {
        val lo = snapBack(minOf(start, end))
        val hi = snapForward(maxOf(start, end))
        val newLen = buffer.length - (hi - lo) + replacement.length
        if (newLen > maxUtf16Units) return ImeResult.BUFFER_LIMIT
        buffer.replace(lo, hi, replacement.toString())
        val cursor = lo + replacement.length
        selStart = cursor
        selEnd = cursor
        key = key.copy(docRevision = key.docRevision + 1L)
        resyncRequired = false
        return ImeResult.OK
    }

    fun setComposingText(expected: ImeMirrorKey, text: CharSequence): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        val lo = if (compStart >= 0) compStart else selStart
        val hi = if (compEnd >= 0) compEnd else selEnd
        val r = replaceRange(lo, hi, text)
        if (r != ImeResult.OK) return r
        if (text.isEmpty()) {
            compStart = -1
            compEnd = -1
        } else {
            compStart = lo
            compEnd = selEnd
        }
        return ImeResult.OK
    }

    fun commitText(expected: ImeMirrorKey, text: CharSequence): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        val lo = if (compStart >= 0) compStart else selStart
        val hi = if (compEnd >= 0) compEnd else selEnd
        val r = replaceRange(lo, hi, text)
        if (r != ImeResult.OK) return r
        compStart = -1
        compEnd = -1
        return ImeResult.OK
    }

    fun finishComposingText(expected: ImeMirrorKey): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        compStart = -1
        compEnd = -1
        return ImeResult.OK
    }

    fun setSelection(expected: ImeMirrorKey, start: Int, end: Int): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        selStart = snapBack(start)
        selEnd = snapForward(end)
        key = key.copy(docRevision = key.docRevision + 1L)
        return ImeResult.OK
    }

    private fun isCombiningOrJoiner(cp: Int): Boolean {
        val type = Character.getType(cp)
        return type == Character.NON_SPACING_MARK.toInt() ||
            type == Character.ENCLOSING_MARK.toInt() ||
            cp == 0x200D ||
            cp in 0xFE00..0xFE0F ||
            cp in 0x1F3FB..0x1F3FF
    }

    private fun prevGraphemeBoundary(pos: Int): Int {
        var idx = snapBack(pos)
        if (idx <= 0) return 0
        var cp = Character.codePointBefore(buffer, idx)
        idx -= Character.charCount(cp)
        while (idx > 0 && isCombiningOrJoiner(cp)) {
            val prevCp = Character.codePointBefore(buffer, idx)
            idx -= Character.charCount(prevCp)
            cp = prevCp
            if (prevCp == 0x200D && idx > 0) {
                val baseCp = Character.codePointBefore(buffer, idx)
                idx -= Character.charCount(baseCp)
                cp = baseCp
            }
        }
        return idx
    }

    fun deleteSurroundingText(expected: ImeMirrorKey, beforeCount: Int, afterCount: Int): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        var lo = snapBack(minOf(selStart, selEnd))
        var hi = snapForward(maxOf(selStart, selEnd))
        repeat(beforeCount.coerceAtLeast(0)) {
            if (lo > 0) lo = prevGraphemeBoundary(lo)
        }
        repeat(afterCount.coerceAtLeast(0)) {
            if (hi < buffer.length) {
                val cp = Character.codePointAt(buffer, hi)
                hi += Character.charCount(cp)
            }
        }
        compStart = -1
        compEnd = -1
        return replaceRange(lo, hi, "")
    }

    fun performEditorAction(expected: ImeMirrorKey, actionId: Int): ImeResult {
        val chk = checkKey(expected)
        if (chk != ImeResult.OK) return chk
        lastEditorAction = actionId
        return ImeResult.OK
    }

    fun getSurroundingText(maxBefore: Int, maxAfter: Int): SurroundingTextWindow {
        if (sensitive) {
            return SurroundingTextWindow("", 0, 0, 0, redacted = true)
        }
        val b = maxBefore.coerceIn(0, maxSurroundingUtf16)
        val a = maxAfter.coerceIn(0, maxSurroundingUtf16)
        val lo = snapBack((selStart - b).coerceAtLeast(0))
        val hi = snapForward((selEnd + a).coerceAtMost(buffer.length))
        return SurroundingTextWindow(
            text = buffer.substring(lo, hi),
            selectionStartUtf16 = selStart - lo,
            selectionEndUtf16 = selEnd - lo,
            offsetUtf16 = lo,
            redacted = false,
        )
    }

    /** Authoritative resync from Veyl state owner after focus change or stale rejection. */
    fun resyncFromEngine(newKey: ImeMirrorKey, engineText: String, startUtf16: Int, endUtf16: Int) {
        key = newKey
        buffer.setLength(0)
        buffer.append(engineText.take(maxUtf16Units))
        selStart = snapBack(startUtf16)
        selEnd = snapForward(endUtf16)
        compStart = -1
        compEnd = -1
        resyncRequired = false
    }
}
