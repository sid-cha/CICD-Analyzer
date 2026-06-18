import { useEffect, useRef, useState } from "react";
import type { PipelineUpdateMessage } from "../types";

const WS_URL = `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/ws/pipeline-updates`;
const RECONNECT_DELAY_MS = 3000;

/** Connects to the backend's real-time update channel and keeps the most
 * recent message in state. Reconnects automatically on close, since a
 * dashboard tab left open overnight shouldn't silently stop updating
 * after the first dropped connection. */
export function useWebSocket(): { lastMessage: PipelineUpdateMessage | null; connected: boolean } {
  const [lastMessage, setLastMessage] = useState<PipelineUpdateMessage | null>(null);
  const [connected, setConnected] = useState(false);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let socket: WebSocket;
    let cancelled = false;

    function connect() {
      socket = new WebSocket(WS_URL);

      socket.onopen = () => setConnected(true);
      socket.onclose = () => {
        setConnected(false);
        if (!cancelled) {
          reconnectTimer.current = setTimeout(connect, RECONNECT_DELAY_MS);
        }
      };
      socket.onerror = () => socket.close();
      socket.onmessage = (event) => {
        try {
          setLastMessage(JSON.parse(event.data) as PipelineUpdateMessage);
        } catch {
          // Ignore malformed payloads rather than crashing the dashboard.
        }
      };
    }

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      socket?.close();
    };
  }, []);

  return { lastMessage, connected };
}
