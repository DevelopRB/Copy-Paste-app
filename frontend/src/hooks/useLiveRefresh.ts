import { useEffect, useRef } from "react";

/** Keep the current page in sync without a manual browser refresh. */
export function useLiveRefresh(refresh: () => void, intervalMs = 2000) {
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  useEffect(() => {
    const timer = window.setInterval(() => refreshRef.current(), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
}
