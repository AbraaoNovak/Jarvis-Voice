import { useCallback, useEffect, useRef } from "react";

import type { AssistantState } from "../api/protocol";

// Shorter presses are taps: they toggle listening. Longer ones are push-to-talk:
// releasing stops listening.
export const HOLD_MS = 350;

interface Props {
  state: AssistantState | null;
  enabled: boolean;
  onStart: () => void;
  onStop: () => void;
}

function label(state: AssistantState | null): string {
  if (state === "listening") return "Parar e enviar";
  if (state === "thinking" || state === "speaking" || state === "transcribing")
    return "Interromper e falar";
  return "Falar";
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(target.tagName);
}

/** Talk button: tap to start and tap to stop, or hold while speaking. Space works too. */
export function TalkButton({ state, enabled, onStart, onStop }: Props) {
  const pressedAt = useRef<number | null>(null);
  const listening = state === "listening";

  const press = useCallback(() => {
    if (!enabled) return;
    if (listening) {
      pressedAt.current = null;
      onStop();
      return;
    }
    pressedAt.current = performance.now();
    onStart();
  }, [enabled, listening, onStart, onStop]);

  const release = useCallback(() => {
    const started = pressedAt.current;
    pressedAt.current = null;
    if (started !== null && performance.now() - started >= HOLD_MS) onStop();
  }, [onStop]);

  useEffect(() => {
    const down = (event: KeyboardEvent) => {
      if (event.code !== "Space" || event.repeat || isTyping(event.target)) return;
      event.preventDefault();
      press();
    };
    const up = (event: KeyboardEvent) => {
      if (event.code !== "Space" || isTyping(event.target)) return;
      event.preventDefault();
      release();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [press, release]);

  return (
    <button
      type="button"
      className={`talk talk--${state ?? "offline"}`}
      disabled={!enabled}
      aria-pressed={listening}
      aria-keyshortcuts="Space"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        try {
          // Release is noticed even if the pointer leaves the button while held.
          event.currentTarget.setPointerCapture(event.pointerId);
        } catch {
          // Not an active pointer (synthetic events): the button still works.
        }
        press();
      }}
      onPointerUp={release}
      onPointerCancel={release}
      onClick={(event) => {
        if (event.detail === 0) {
          // keyboard activation (Enter or Space on the focused button): toggle
          press();
          pressedAt.current = null;
        }
      }}
    >
      <svg className="talk__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <rect x="9" y="3" width="6" height="11" rx="3" />
        <path d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6" />
      </svg>
      <span className="talk__label">{label(state)}</span>
    </button>
  );
}
