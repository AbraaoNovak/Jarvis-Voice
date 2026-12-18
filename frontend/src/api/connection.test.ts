import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { JarvisConnection, socketUrl, type ConnectionStatus } from "./connection";
import type { JarvisEvent } from "./protocol";

class FakeSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static instances: FakeSocket[] = [];

  readyState = FakeSocket.CONNECTING;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: unknown }) => void) | null = null;
  onclose: ((close: { code: number }) => void) | null = null;

  constructor(readonly url: string) {
    FakeSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code = 1000) {
    this.readyState = FakeSocket.CLOSED;
    this.onclose?.({ code });
  }

  serverOpens() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }

  serverSends(data: unknown) {
    this.onmessage?.({ data });
  }
}

function tokenFetch(...tokens: string[]) {
  return vi.fn(async () => {
    const token = tokens.shift() ?? "t-last";
    return new Response(JSON.stringify({ token }), { status: 200 });
  });
}

function setup(fetchImpl = tokenFetch("t-1", "t-2")) {
  const events: JarvisEvent[] = [];
  const statuses: ConnectionStatus[] = [];
  const connection = new JarvisConnection({
    origin: "http://127.0.0.1:8765",
    fetchImpl: fetchImpl as unknown as typeof fetch,
    WebSocketImpl: FakeSocket as unknown as typeof WebSocket,
    retryDelaysMs: [100, 1000],
    onEvent: (event) => events.push(event),
    onStatus: (status) => statuses.push(status),
  });
  return { connection, events, statuses, fetchImpl };
}

async function settle() {
  await vi.advanceTimersByTimeAsync(0);
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.instances = [];
});

afterEach(() => {
  vi.useRealTimers();
});

describe("JarvisConnection", () => {
  it("builds the socket address from the page origin", () => {
    expect(socketUrl("http://127.0.0.1:8765")).toBe("ws://127.0.0.1:8765/api/ws");
    expect(socketUrl("https://jarvis.local")).toBe("wss://jarvis.local/api/ws");
  });

  it("introduces itself with the session token, then delivers events", async () => {
    const { connection, events, statuses, fetchImpl } = setup();
    connection.start();
    await settle();
    expect(fetchImpl).toHaveBeenCalledWith(
      new URL("http://127.0.0.1:8765/api/session"),
      expect.objectContaining({ cache: "no-store" }),
    );
    const socket = FakeSocket.instances[0]!;
    expect(connection.send({ type: "cancel" })).toBe(false); // not open yet
    socket.serverOpens();
    expect(JSON.parse(socket.sent[0]!)).toEqual({ type: "hello", token: "t-1" });
    socket.serverSends('{"type":"state","state":"idle"}');
    socket.serverSends("garbage");
    expect(events).toEqual([{ type: "state", state: "idle" }]);
    expect(connection.send({ type: "ask", text: "Oi" })).toBe(true);
    expect(JSON.parse(socket.sent[1]!)).toEqual({ type: "ask", text: "Oi" });
    expect(statuses).toEqual(["connecting", "open"]);
  });

  it("reconnects with a fresh token after the server goes away", async () => {
    const { connection, statuses } = setup();
    connection.start();
    await settle();
    FakeSocket.instances[0]!.serverOpens();
    FakeSocket.instances[0]!.close(1006);
    expect(statuses.at(-1)).toBe("closed");
    await vi.advanceTimersByTimeAsync(100);
    const second = FakeSocket.instances[1]!;
    second.serverOpens();
    expect(JSON.parse(second.sent[0]!)).toEqual({ type: "hello", token: "t-2" });
    expect(statuses.at(-1)).toBe("open");
  });

  it("reports a refused token and keeps trying, more slowly", async () => {
    const { connection, statuses } = setup();
    connection.start();
    await settle();
    FakeSocket.instances[0]!.serverOpens();
    FakeSocket.instances[0]!.close(1008);
    expect(statuses.at(-1)).toBe("rejected");
    await vi.advanceTimersByTimeAsync(100);
    FakeSocket.instances[1]!.close(1006); // never opened
    await vi.advanceTimersByTimeAsync(999);
    expect(FakeSocket.instances).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("retries when the session token cannot be fetched", async () => {
    const failing = vi.fn(async () => new Response("no", { status: 403 }));
    const { connection, statuses } = setup(failing as never);
    connection.start();
    await settle();
    expect(statuses).toEqual(["connecting", "closed"]);
    expect(FakeSocket.instances).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(100);
    expect(failing).toHaveBeenCalledTimes(2);
  });

  it("stop closes the socket and cancels retries", async () => {
    const { connection } = setup();
    connection.start();
    await settle();
    const socket = FakeSocket.instances[0]!;
    socket.serverOpens();
    connection.stop();
    expect(socket.readyState).toBe(FakeSocket.CLOSED);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(FakeSocket.instances).toHaveLength(1);
  });
});
