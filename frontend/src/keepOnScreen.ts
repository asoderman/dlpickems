/** Space kept to the edges of the screen, and to the anchor. */
const MARGIN = 8

/**
 * Moves a tooltip that opened partly off screen back onto it: to the other side of
 * `anchor` if it fits there, so that the anchor can still be tapped. Only for touch.
 * The page itself must not scroll, or a tap in progress lands on something else.
 */
export function keepOnScreen(tooltip: HTMLElement | null, anchor?: Element | null) {
  if (tooltip === null || !window.matchMedia('(hover: none)').matches) {
    return
  }
  // Measured where the stylesheet puts it.
  tooltip.style.translate = ''
  const box = tooltip.getBoundingClientRect()
  const maxLeft = document.documentElement.clientWidth - MARGIN - box.width
  const maxTop = window.innerHeight - MARGIN - box.height
  const onScreen = (top: number) => top >= MARGIN && top <= maxTop

  let top = box.top
  if (anchor && !onScreen(top)) {
    const around = anchor.getBoundingClientRect()
    const above = around.top - MARGIN - box.height
    const below = around.bottom + MARGIN
    const roomier = around.top > window.innerHeight - around.bottom ? above : below
    top = [above, below].find(onScreen) ?? roomier
  }
  // If it is larger than the screen, its start is what stays in view.
  top = Math.max(MARGIN, Math.min(top, maxTop))
  const left = Math.max(MARGIN, Math.min(box.left, maxLeft))
  tooltip.style.translate = `${left - box.left}px ${top - box.top}px`
}
