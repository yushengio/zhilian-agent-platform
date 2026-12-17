import { useCallback } from 'react';

export function reportLoadError(pathname = window.location.pathname) {
  window.dispatchEvent(new CustomEvent('page-load-error', { detail: { pathname } }));
}

export function useLoadError() {
  // 请求失败时仍携带发起页面的路径，防止旧请求污染新页面。
  const pathname = window.location.pathname;
  return useCallback(() => reportLoadError(pathname), [pathname]);
}
