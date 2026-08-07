import { useEffect } from "react";

export function useHarnessEvents(onChange: (path: string) => void): void {
  useEffect(() => {
    let es: EventSource | null = null;
    let stopped = false;
    let reconnectTimer: number | undefined;

    function connect() {
      if (stopped) return;
      es = new EventSource("/api/harness/events");
      es.addEventListener("verdict_changed", (e) => {
        try {
          const data = JSON.parse((e as MessageEvent).data);
          if (typeof data.path === "string") onChange(data.path);
        } catch {
          // ignore malformed
        }
      });
      es.onerror = () => {
        es?.close();
        es = null;
        if (!stopped) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };
    }

    connect();

    return () => {
      stopped = true;
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer);
      es?.close();
    };
  }, [onChange]);
}