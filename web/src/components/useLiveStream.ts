"use client";

import { useEffect, useState } from "react";
import { WS_URL } from "@/lib/api";

export interface LiveEvent {
  event: string;
  timestamp: string;
  payload: Record<string, any>;
}

export function useLiveStream(onEvent?: (ev: LiveEvent) => void) {
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<LiveEvent[]>([]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      try {
        ws = new WebSocket(WS_URL);
        ws.onopen = () => {
          setConnected(true);
          pingTimer = setInterval(() => {
            if (ws?.readyState === WebSocket.OPEN) ws.send("ping");
          }, 20000);
        };
        ws.onmessage = (msg) => {
          try {
            const parsed = JSON.parse(msg.data) as LiveEvent;
            if (parsed.event === "pong") return;
            setEvents((prev) => [parsed, ...prev].slice(0, 15));
            onEvent?.(parsed);
          } catch {
            // ignore malformed frames
          }
        };
        ws.onclose = () => {
          setConnected(false);
          if (pingTimer) clearInterval(pingTimer);
          if (!disposed) timer = setTimeout(connect, 3000);
        };
        ws.onerror = () => ws?.close();
      } catch {
        setConnected(false);
        if (!disposed) timer = setTimeout(connect, 3500);
      }
    };

    connect();
    return () => {
      disposed = true;
      if (timer) clearTimeout(timer);
      if (pingTimer) clearInterval(pingTimer);
      ws?.close();
    };
  }, [onEvent]);

  return { connected, events };
}
