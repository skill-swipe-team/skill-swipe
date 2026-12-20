type Stage = "sdk_wait_ms" | "auth_ms" | "skills_ms";
type Outcome =
  | "matches"
  | "chats"
  | "conversation"
  | "feed"
  | "home"
  | "skills"
  | "upload"
  | "registration"
  | "sdk_error"
  | "auth_error"
  | "skills_error";

function assetTimings() {
  const result: Record<string, number> = {};
  const resources = performance.getEntriesByType?.("resource") ?? [];
  for (const entry of resources as PerformanceResourceTiming[]) {
    if (!entry.name.startsWith(location.origin + "/assets/")) continue;
    const type = entry.name.match(/\.(js|css)$/)?.[1];
    if (!type) continue;
    // Downloads can overlap. Report the longest duration and total wire bytes.
    const ms = type + "_ms";
    const bytes = type + "_bytes";
    result[ms] = Math.max(result[ms] ?? 0, Math.round(entry.duration));
    if (Number.isFinite(entry.transferSize))
      result[bytes] = (result[bytes] ?? 0) + entry.transferSize;
  }
  return result;
}

export function startLaunch(attempt: number) {
  const navigation = performance.getEntriesByType?.("navigation")[0] as
    PerformanceNavigationTiming | undefined;
  const id = navigation?.serverTiming?.find(
    (entry) => entry.name === "miniapp",
  )?.description;
  const started = attempt === 0 ? 0 : performance.now();
  const origin = performance.timeOrigin ?? Date.now() - performance.now();
  const startedAt = Math.round(origin + started);
  const timings: Partial<Record<Stage, number>> = {};
  const assets = attempt === 0 ? assetTimings() : {};
  let finished = false;
  const info = {
    id,
    attempt,
    started_at: new Date(startedAt).toISOString(),
    html_ms: attempt === 0 ? Math.round(navigation?.responseEnd ?? 0) : 0,
    ...assets,
    app_ms: Math.round(performance.now() - started),
  };
  console.info("[MiniApp] start", info);

  return {
    async measure<T>(stage: Stage, action: () => Promise<T>): Promise<T> {
      const before = performance.now();
      try {
        return await action();
      } finally {
        timings[stage] = Math.round(performance.now() - before);
      }
    },
    finish(outcome: Outcome) {
      if (finished) return;
      finished = true;
      const total_ms = Math.round(performance.now() - started);
      console.info("[MiniApp] startup", {
        ...info,
        ...timings,
        outcome,
        total_ms,
        ended_at: new Date(startedAt + total_ms).toISOString(),
      });

      // Only a preview server advertising its launch ID receives diagnostics.
      if (!id || !/^[a-f0-9]{12}$/.test(id)) return;
      const params = new URLSearchParams({
        id,
        outcome,
        start: String(startedAt),
      });
      for (const [key, value] of Object.entries({
        attempt,
        html_ms: info.html_ms,
        ...assets,
        app_ms: info.app_ms,
        ...timings,
        total_ms,
      })) {
        params.set(key, String(value));
      }
      void fetch("/__miniapp/startup?" + params, {
        method: "POST",
        credentials: "omit",
        keepalive: true,
        referrerPolicy: "no-referrer",
      }).catch(() => {});
    },
  };
}

export type Launch = ReturnType<typeof startLaunch>;
