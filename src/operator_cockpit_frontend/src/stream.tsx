import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  advanceStreamBaseline,
  familyKey,
  parseStreamEvent,
  type QueryFamily,
  STREAM_EVENT_NAMES,
  type StreamBaseline,
  type StreamEventName,
  streamEventUrl,
  streamStatusQuery,
} from "./api";
import { StatusPill, type Tone } from "./ui";

// S10-CC-STREAM-01: the single centralized auto-refresh transport. It owns the only browser stream,
// opens it only when the backend reports streaming enabled, and only ever invalidates the active
// family so the existing HTTP snapshots are re-read. It never writes query data, never retries on
// its own (native browser reconnect only) and never asserts domain freshness. A stream that the browser gave up, for example
// because its owner session ended, makes it ask for the stream status once; a refusal there closes the whole page.
type TransportState = "Disabled" | "Connecting" | "Connected" | "Resyncing" | "Disconnected";
const TRANSPORT_TONE: Record<TransportState, Tone> = {
  Disabled: "neutral",
  Connecting: "neutral",
  Connected: "neutral",
  Resyncing: "warning",
  Disconnected: "warning",
};
export const STREAM_NOTICE =
  "Auto-refresh updates this workspace from the existing authoritative HTTP snapshots. Stream connection state is transport status, not domain freshness or trading readiness.";

// Integer nanoseconds -> UTC timestamp via BigInt; the server signal time is never coerced to an
// unsafe JavaScript number and the browser clock is never consulted.
const signalTimeUtc = (serverTimeNs: string) => new Date(Number(BigInt(serverTimeNs) / 1_000_000n)).toISOString();

export function StreamRefreshController({ family }: { family: QueryFamily }) {
  const queryClient = useQueryClient();
  const status = useQuery(streamStatusQuery);
  const { refetch: askOnce } = status;
  const enabled = status.data?.enabled === true;
  const [transport, setTransport] = useState<{ state: TransportState; signalNs: string | null }>({
    state: "Disabled",
    signalNs: null,
  });

  useEffect(() => {
    if (!enabled) return;
    let open = true;
    let baseline: StreamBaseline | null = null;
    const source = new EventSource(streamEventUrl(family));
    setTransport({ state: "Connecting", signalNs: null });
    const reread = (resync: boolean) => {
      // Never abort an in-flight re-read: a projection slower than the cadence must still land.
      const settled = queryClient.invalidateQueries({ queryKey: familyKey(family) }, { cancelRefetch: false });
      if (!resync) return void settled;
      void settled.finally(() => {
        if (open) setTransport((current) => (current.state === "Resyncing" ? { ...current, state: "Connected" } : current));
      });
    };
    const listeners = (Object.keys(STREAM_EVENT_NAMES) as StreamEventName[]).map((name) => {
      const listener = (message: MessageEvent) => {
        const event = parseStreamEvent(name, message.data, family);
        if (event === null) {
          // Malformed transport input is dropped; the next valid event takes the resync path.
          baseline = null;
          return;
        }
        const step = advanceStreamBaseline(baseline, event);
        baseline = step.baseline;
        setTransport({ state: step.resync ? "Resyncing" : "Connected", signalNs: event.server_time_ns });
        if (step.invalidate) reread(step.resync);
      };
      source.addEventListener(name, listener);
      return [name, listener] as const;
    });
    // Native reconnect only. A reconnect is a new server connection whose first event resyncs.
    source.onerror = () => {
      baseline = null;
      setTransport((current) => ({ ...current, state: "Disconnected" }));
      if (source.readyState === EventSource.CLOSED) void askOnce();
    };
    return () => {
      open = false;
      for (const [name, listener] of listeners) source.removeEventListener(name, listener);
      source.onerror = null;
      source.close();
    };
  }, [enabled, family, queryClient, askOnce]);

  const state: TransportState = enabled ? transport.state : "Disabled";
  return (
    <div className="stream-indicator">
      {/* Only the state is a live region; the signal time changes every tick and is not announced. */}
      <span
        role="status"
        title={enabled && transport.signalNs !== null ? `Server refresh-signal time ${signalTimeUtc(transport.signalNs)}` : undefined}
      >
        <StatusPill tone={TRANSPORT_TONE[state]}>Auto-refresh: {state}</StatusPill>
      </span>
    </div>
  );
}
