import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AssistantState } from "../api/protocol";
import { HOLD_MS, TalkButton } from "./TalkButton";

function setup(state: AssistantState | null = "idle", enabled = true) {
  const onStart = vi.fn();
  const onStop = vi.fn();
  const utils = render(<TalkButton state={state} enabled={enabled} onStart={onStart} onStop={onStop} />);
  return { ...utils, onStart, onStop, button: screen.getByRole("button") };
}

describe("TalkButton", () => {
  it("a tap starts listening and keeps listening after release", () => {
    const { button, onStart, onStop } = setup("idle");
    fireEvent.pointerDown(button, { button: 0 });
    fireEvent.pointerUp(button);
    expect(onStart).toHaveBeenCalledOnce();
    expect(onStop).not.toHaveBeenCalled();
  });

  it("holding is push-to-talk: releasing stops", () => {
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const { button, onStart, onStop } = setup("idle");
    fireEvent.pointerDown(button, { button: 0 });
    now += HOLD_MS;
    fireEvent.pointerUp(button);
    expect(onStart).toHaveBeenCalledOnce();
    expect(onStop).toHaveBeenCalledOnce();
  });

  it("a tap while listening stops", () => {
    const { button, onStart, onStop } = setup("listening");
    expect(button).toHaveAttribute("aria-pressed", "true");
    expect(button).toHaveTextContent("Parar e enviar");
    fireEvent.pointerDown(button, { button: 0 });
    fireEvent.pointerUp(button);
    expect(onStop).toHaveBeenCalledOnce();
    expect(onStart).not.toHaveBeenCalled();
  });

  it("offers to interrupt while Jarvis answers", () => {
    const { button, onStart } = setup("speaking");
    expect(button).toHaveTextContent("Interromper e falar");
    fireEvent.pointerDown(button, { button: 0 });
    expect(onStart).toHaveBeenCalledOnce();
  });

  it("the space bar works when not typing", () => {
    const { onStart } = setup("idle");
    fireEvent.keyDown(window, { code: "Space" });
    expect(onStart).toHaveBeenCalledOnce();
    fireEvent.keyDown(window, { code: "Space", repeat: true });
    expect(onStart).toHaveBeenCalledOnce();
  });

  it("the space bar is ignored while typing a question", () => {
    const onStart = vi.fn();
    render(
      <>
        <input aria-label="pergunta" />
        <TalkButton state="idle" enabled onStart={onStart} onStop={vi.fn()} />
      </>,
    );
    fireEvent.keyDown(screen.getByLabelText("pergunta"), { code: "Space" });
    expect(onStart).not.toHaveBeenCalled();
  });

  it("keyboard activation of the focused button toggles", () => {
    const { button, onStart } = setup("idle");
    fireEvent.click(button, { detail: 0 });
    expect(onStart).toHaveBeenCalledOnce();
  });

  it("does nothing when disabled", () => {
    const { button, onStart } = setup("idle", false);
    expect(button).toBeDisabled();
    fireEvent.keyDown(window, { code: "Space" });
    fireEvent.pointerDown(button, { button: 0 });
    expect(onStart).not.toHaveBeenCalled();
  });
});
