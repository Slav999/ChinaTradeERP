// Keep query-only changes in place; always open another order at its beginning.
export function routeScrollPosition(to, from, savedPosition) {
  if (to.path === from.path) return false;
  if (/^\/(?:customer-orders|supplier-orders|samples-trips)\/(?:new|[^/]+)\/?$/.test(to.path)) {
    return {left:0, top:0};
  }
  return savedPosition || {left:0, top:0};
}
