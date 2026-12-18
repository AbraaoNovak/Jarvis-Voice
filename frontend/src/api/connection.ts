// The live connection to Jarvis: fetches the session token, opens the WebSocket,
// introduces itself and reconnects on its own (the server may restart, which also
// changes the token).

import { parseEvent, type Command, type HelloMessage, type JarvisEvent } from "./protocol";

export type ConnectionStatus = "connecting" | "open" | "closed" | "rejected";

export interface ConnectionOptions {
  onEvent: (event: JarvisEvent) => void;
  onStatus: (status: ConnectionStatus) => void;
  /** Origin of the page, e.g. "http://127.0.0.1:8765". */
  origin?: string;
  fetchImpl?: typeof fetch;
  WebSocketImpl?: typeof WebSocket;
  /** Waits between attempts: grows until the last one, which then repeats. */
  retryDelaysMs?: readonly number[];
}

const DEFAULT_RETRY_DELAYS_MS = [500, 1000, 2000, 5000, 10000];
const POLICY_VIOLATION = 1008;

export function socketUrl(origin: string): string {
  const url = new URL("/api/ws", origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

export class JarvisConnection {
  private readonly options: Required<ConnectionOptions>;
  private socket: WebSocket | null = null;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private stopped = true;

  constructor(options: ConnectionOptions) {
    this.options = {
      origin: window.location.origin,
      fetchImpl: window.fetch.bind(window),
      WebSocketImpl: window.WebSocket,
      retryDelaysMs: DEFAULT_RETRY_DELAYS_MS,
      ...options,
    };
  }

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    void this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer !== null) clearTimeout(this.retryTimer);
    this.retryTimer = null;
    const socket = this.socket;
    this.socket = null;
    socket?.close(1000);
  }

  /** Send a command. False when not connected (the interface disables controls then). */
  send(command: Command): boolean {
    const socket = this.socket;
    if (socket === null || socket.readyState !== this.options.WebSocketImpl.OPEN) return false;
    socket.send(JSON.stringify(command));
    return true;
  }

  private async connect(): Promise<void> {
    this.options.onStatus("connecting");
    let token: string;
    try {
      token = await this.fetchToken();
    } catch {
      this.scheduleRetry(false);
      return;
    }
    if (this.stopped) return;

    const socket = new this.options.WebSocketImpl(socketUrl(this.options.origin));
    this.socket = socket;
    let opened = false;
    socket.onopen = () => {
      const hello: HelloMessage = { type: "hello", token };
      socket.send(JSON.stringify(hello));
      opened = true;
      this.attempt = 0;
      this.options.onStatus("open");
    };
    socket.onmessage = (message: MessageEvent) => {
      const event = parseEvent(message.data);
      if (event !== null) this.options.onEvent(event);
    };
    socket.onclose = (close: CloseEvent) => {
      if (this.socket !== socket) return; // replaced or stopped on purpose
      this.socket = null;
      this.scheduleRetry(opened && close.code === POLICY_VIOLATION);
    };
  }

  private async fetchToken(): Promise<string> {
    const response = await this.options.fetchImpl(new URL("/api/session", this.options.origin), {
      cache: "no-store",
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error(`session ${response.status}`);
    const body: unknown = await response.json();
    const token = (body as { token?: unknown } | null)?.token;
    if (typeof token !== "string" || token.length === 0) throw new Error("no token");
    return token;
  }

  private scheduleRetry(rejected: boolean): void {
    if (this.stopped) return;
    this.options.onStatus(rejected ? "rejected" : "closed");
    const delays = this.options.retryDelaysMs;
    const delay = delays[Math.min(this.attempt, delays.length - 1)] ?? 1000;
    this.attempt += 1;
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      void this.connect();
    }, delay);
  }
}
