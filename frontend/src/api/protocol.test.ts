import { describe, expect, it } from "vitest";

import { parseEvent } from "./protocol";

describe("parseEvent", () => {
  it("accepts known events", () => {
    expect(parseEvent('{"type":"state","state":"idle"}')).toEqual({ type: "state", state: "idle" });
  });

  it.each([
    "not json",
    "null",
    "42",
    '{"type":"run_shell","command":"rm -rf"}',
    '{"state":"idle"}',
    '{"type":7}',
    new ArrayBuffer(4),
  ])("ignores %s", (raw) => {
    expect(parseEvent(raw)).toBeNull();
  });
});
