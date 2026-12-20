import { useEffect, useRef } from "react";
import { ApiError } from "./api";

// Every automatic refresh starts at the first page. Manual pagination shares
// the same request slot and timer as background refreshes.
export function useChatPolling(
  enabled: boolean,
  load: (signal: AbortSignal, offset: number) => Promise<void>,
  expired: () => void,
  failed?: (error: unknown) => void,
) {
  const request = useRef<(offset: number) => void>(() => {});
  useEffect(() => {
    if (!enabled) return;
    let active: AbortController | undefined;
    let timer: ReturnType<typeof setTimeout>;
    async function run(offset = 0) {
      if (document.hidden || active) return;
      clearTimeout(timer);
      const controller = new AbortController();
      active = controller;
      try {
        await load(controller.signal, offset);
      } catch (error) {
        if (!controller.signal.aborted) {
          if (error instanceof ApiError && error.status === 401) expired();
          else failed?.(error);
        }
      } finally {
        if (!controller.signal.aborted) {
          active = undefined;
          timer = setTimeout(run, 20000);
        }
      }
    }
    function stop() {
      clearTimeout(timer);
      active?.abort();
      active = undefined;
    }
    function visibility() {
      if (document.hidden) stop();
      else void run();
    }
    request.current = run;
    void run();
    document.addEventListener("visibilitychange", visibility);
    return () => {
      stop();
      request.current = () => {};
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [enabled, load, expired, failed]);
  return request;
}
