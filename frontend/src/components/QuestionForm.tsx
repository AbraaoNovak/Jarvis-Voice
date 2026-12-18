import { useState, type FormEvent } from "react";

import { MAX_QUESTION_CHARACTERS } from "../api/protocol";

interface Props {
  enabled: boolean;
  onAsk: (text: string) => boolean;
}

export function QuestionForm({ enabled, onAsk }: Props) {
  const [text, setText] = useState("");
  const question = text.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (question === "" || !enabled) return;
    if (onAsk(question)) setText("");
  };

  return (
    <form className="ask" onSubmit={submit}>
      <label htmlFor="question" className="visually-hidden">
        Pergunta escrita
      </label>
      <input
        id="question"
        type="text"
        autoComplete="off"
        placeholder="Escreva uma pergunta…"
        maxLength={MAX_QUESTION_CHARACTERS}
        value={text}
        disabled={!enabled}
        onChange={(event) => setText(event.target.value)}
      />
      <button type="submit" disabled={!enabled || question === ""}>
        Enviar
      </button>
    </form>
  );
}
