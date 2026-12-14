export function floatingPanelPosition(anchor, viewportWidth, viewportHeight) {
  const margin = 12;
  const width = Math.min(480, Math.max(0, viewportWidth - margin * 2));
  const left = Math.max(margin, Math.min(anchor.right - width, viewportWidth - width - margin));
  const top = Math.max(margin, Math.min(anchor.bottom + 8, viewportHeight - 120));
  return {position:'fixed', left:`${left}px`, top:`${top}px`, width:`${width}px`, maxHeight:`${Math.max(0,viewportHeight-top-margin)}px`};
}
