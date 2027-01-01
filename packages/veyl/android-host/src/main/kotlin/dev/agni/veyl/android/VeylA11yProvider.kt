package dev.agni.veyl.android

/**
 * Collision-free session-local virtual ID table mapping Veyl's 64-bit `(a11yId, incarnation)`
 * to Android `AccessibilityNodeProvider` 32-bit `Int` virtual IDs.
 * NEVER truncates 64-bit IDs! Retired incarnations are permanently rejected.
 */
data class A11yNodeIdentity(
    val a11yId: Long,
    val incarnation: Int,
)

data class A11yBoundsPx(
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
)

data class A11yVirtualNode(
    val virtualId: Int,
    val identity: A11yNodeIdentity,
    val parentVirtualId: Int,
    val className: String,
    val label: String,
    val value: String,
    val description: String,
    val isHeading: Boolean,
    val isCheckable: Boolean,
    val isChecked: Boolean,
    val isEnabled: Boolean,
    val isFocusable: Boolean,
    val isEditable: Boolean,
    val isSelected: Boolean,
    val isExpanded: Boolean,
    val isInvalid: Boolean,
    val isScrollable: Boolean,
    val posInSet: Int,
    val sizeOfSet: Int,
    val screenBounds: A11yBoundsPx,
    val parentBounds: A11yBoundsPx,
    val actionsMask: Int,
    val children: List<Int>,
)

enum class A11yDispatchStatus {
    OK,
    STALE_VIRTUAL_ID,
    STALE_INCARNATION,
    DISABLED,
    UNSUPPORTED_ACTION,
}

class VeylA11yVirtualTree {
    companion object {
        const val HOST_ROOT_ID = -1
        const val ACT_CLICK = 1 shl 0
        const val ACT_FOCUS = 1 shl 1
        const val ACT_BLUR = 1 shl 2
        const val ACT_SET_VALUE = 1 shl 3
        const val ACT_EXPAND = 1 shl 4
        const val ACT_COLLAPSE = 1 shl 5
        const val ACT_SCROLL_INTO_VIEW = 1 shl 6
    }

    private var nextVirtualId = 1
    private val identityToVirtual = HashMap<A11yNodeIdentity, Int>()
    private val virtualToIdentity = HashMap<Int, A11yNodeIdentity>()
    private val aliveVirtualIds = HashSet<Int>()
    private val nodes = HashMap<Int, A11yVirtualNode>()

    var focusedVirtualId: Int = HOST_ROOT_ID
        private set
    var staleActionRejections: Long = 0L
        private set
    var focusRepairs: Long = 0L
        private set

    fun resolveOrAllocate(id64: Long, incarnation: Int): Int {
        val key = A11yNodeIdentity(id64, incarnation)
        identityToVirtual[key]?.let { existing ->
            aliveVirtualIds.add(existing)
            return existing
        }
        val vid = nextVirtualId++
        identityToVirtual[key] = vid
        virtualToIdentity[vid] = key
        aliveVirtualIds.add(vid)
        return vid
    }

    fun lookup(virtualId: Int): A11yNodeIdentity? {
        if (virtualId !in aliveVirtualIds) return null
        return virtualToIdentity[virtualId]
    }

    fun nodeByVirtualId(virtualId: Int): A11yVirtualNode? = nodes[virtualId]

    /** Replaces the committed virtual tree snapshot, repairing focus if its occupant retired. */
    fun commitSnapshot(newNodes: List<A11yVirtualNode>, focusVirtualId: Int) {
        aliveVirtualIds.clear()
        nodes.clear()
        for (n in newNodes) {
            aliveVirtualIds.add(n.virtualId)
            nodes[n.virtualId] = n
            identityToVirtual[n.identity] = n.virtualId
            virtualToIdentity[n.virtualId] = n.identity
        }
        if (focusVirtualId != HOST_ROOT_ID && focusVirtualId in aliveVirtualIds) {
            focusedVirtualId = focusVirtualId
        } else {
            if (focusedVirtualId != HOST_ROOT_ID) {
                focusRepairs++
            }
            focusedVirtualId = HOST_ROOT_ID
        }
    }

    fun validateAction(virtualId: Int, expectedIncarnation: Int, requiredActionBit: Int): A11yDispatchStatus {
        val identity = lookup(virtualId) ?: run {
            staleActionRejections++
            return A11yDispatchStatus.STALE_VIRTUAL_ID
        }
        if (identity.incarnation != expectedIncarnation) {
            staleActionRejections++
            return A11yDispatchStatus.STALE_INCARNATION
        }
        val node = nodes[virtualId] ?: run {
            staleActionRejections++
            return A11yDispatchStatus.STALE_VIRTUAL_ID
        }
        if (!node.isEnabled && requiredActionBit != ACT_FOCUS && requiredActionBit != ACT_BLUR) {
            return A11yDispatchStatus.DISABLED
        }
        if (requiredActionBit != 0 && (node.actionsMask and requiredActionBit) == 0) {
            return A11yDispatchStatus.UNSUPPORTED_ACTION
        }
        return A11yDispatchStatus.OK
    }

    fun hitTestScreenPx(x: Int, y: Int): Int {
        var best = HOST_ROOT_ID
        for (n in nodes.values) {
            val b = n.screenBounds
            if (x >= b.left && x < b.right && y >= b.top && y < b.bottom) {
                best = n.virtualId
            }
        }
        return best
    }
}
