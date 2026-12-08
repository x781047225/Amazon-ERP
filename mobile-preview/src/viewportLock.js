// Safari can ignore viewport scale limits. Block zoom gestures, not one-finger scrolling.
export function installViewportLock(target) {
  const prevent = event => { if (event.cancelable) event.preventDefault() }
  const multiTouch = event => { if (event.touches?.length > 1) prevent(event) }
  const listeners = [['gesturestart', prevent], ['gesturechange', prevent], ['gestureend', prevent], ['touchmove', multiTouch]]
  for (const [type, handler] of listeners) target.addEventListener(type, handler, {passive:false})
  return () => { for (const [type, handler] of listeners) target.removeEventListener(type, handler) }
}
