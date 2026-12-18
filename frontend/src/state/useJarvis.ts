import { useCallback, useEffect, useReducer, useRef } from "react";

import { JarvisConnection, type ConnectionOptions } from "../api/connection";
import type { Command } from "../api/protocol";
import { initialView, reduce, type JarvisView } from "./jarvis";

export type ConnectionFactory = (
  handlers: Pick<ConnectionOptions, "onEvent" | "onStatus">,
) => Pick<JarvisConnection, "start" | "stop" | "send">;

const defaultFactory: ConnectionFactory = (handlers) => new JarvisConnection(handlers);

/** The live view of Jarvis and a way to send it commands. */
export function useJarvis(factory: ConnectionFactory = defaultFactory): {
  view: JarvisView;
  send: (command: Command) => boolean;
} {
  const [view, dispatch] = useReducer(reduce, initialView);
  const connection = useRef<ReturnType<ConnectionFactory> | null>(null);

  useEffect(() => {
    const current = factory({
      onEvent: (event) => dispatch({ kind: "event", event, time: Date.now() }),
      onStatus: (status) => dispatch({ kind: "connection", status, time: Date.now() }),
    });
    connection.current = current;
    current.start();
    return () => {
      current.stop();
      connection.current = null;
    };
  }, [factory]);

  const send = useCallback(
    (command: Command) => connection.current?.send(command) ?? false,
    [],
  );
  return { view, send };
}
