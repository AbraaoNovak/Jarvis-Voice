"""Speech synthesis test: ``jarvis-tts-test``.

Loads the voice (downloading it on first use), synthesizes a text sentence by
sentence, reports speed and plays the result. Audio is saved only with --save.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import time
from pathlib import Path

import numpy as np

from app.core.config import get_settings_or_exit
from app.core.logging_config import configure_logging
from app.services.audio import (
    AudioError,
    DeviceKind,
    Player,
    list_devices,
    load_backend,
    select_device,
)
from app.services.audio.wav import write_wav
from app.services.tts import (
    PiperEngine,
    SentenceSplitter,
    SpeechAudio,
    TtsEngineInfo,
    TtsError,
    clean_for_speech,
    config_from_settings,
)
from app.services.tts.voices import VOICE_NAME

DEFAULT_TEXT = (
    "Olá! Eu sou o Jarvis, seu assistente de voz. Agora são 9 horas e 15 minutos, e a "
    "temperatura é de 23,5 graus. Posso ajudar em mais alguma coisa?"
)
MAX_TEXT_CHARACTERS = 2000


def voice_argument(value: str) -> str:
    if not VOICE_NAME.fullmatch(value):
        raise argparse.ArgumentTypeError(
            f"nome de voz inválido: {value!r} (formato: pt_BR-faber-medium)"
        )
    return value


def describe(info: TtsEngineInfo) -> str:
    license_text = info.license or "não encontrada no MODEL_CARD: confira antes de usar a voz"
    return (
        f"Voz: {info.voice} ({info.engine}, {info.device}, {info.sample_rate} Hz), "
        f"carregada em {info.load_seconds:.1f} s.\nLicença da voz: {license_text}"
    )


def synthesize_text(
    engine: PiperEngine, text: str, speed: float = 1.0
) -> tuple[SpeechAudio, float]:
    """All sentences joined, plus the synthesis time."""
    splitter = SentenceSplitter()
    sentences = [s for s in (*splitter.feed(text), *splitter.flush()) if clean_for_speech(s)]
    started = time.perf_counter()
    parts = [engine.synthesize(clean_for_speech(sentence), speed) for sentence in sentences]
    elapsed = time.perf_counter() - started
    rate = parts[0].sample_rate if parts else 22050
    samples = np.concatenate([p.samples for p in parts]) if parts else np.zeros(0, np.float32)
    return SpeechAudio(samples, rate), elapsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Testa a voz do Jarvis.")
    parser.add_argument("--text", default=DEFAULT_TEXT, help="texto a falar")
    parser.add_argument("--voice", type=voice_argument, help="voz Piper (padrão: JARVIS_TTS_VOICE)")
    parser.add_argument("--speed", type=float, help="velocidade, de 0.5 a 2.0 (padrão: 1.0)")
    parser.add_argument("--output", metavar="NOME", help="saída de áudio (nome exato)")
    parser.add_argument("--save", type=Path, metavar="ARQUIVO.wav", help="salva o áudio gerado")
    parser.add_argument("--no-playback", action="store_true", help="não toca o áudio")
    args = parser.parse_args(argv)
    if not args.text.strip() or len(args.text) > MAX_TEXT_CHARACTERS:
        parser.error(f"--text deve ter de 1 a {MAX_TEXT_CHARACTERS} caracteres")
    if args.speed is not None and not 0.5 <= args.speed <= 2.0:
        parser.error("--speed deve estar entre 0.5 e 2.0")

    settings = get_settings_or_exit()
    configure_logging("WARNING", "console")
    config = config_from_settings(settings)
    config = dataclasses.replace(config, voice=args.voice or config.voice)
    speed = args.speed or settings.tts_speed
    engine = PiperEngine(
        config,
        on_download=lambda voice: print(f"Baixando a voz {voice} (só na primeira vez)..."),
    )
    try:
        print(describe(engine.load()))
        audio, synthesis_seconds = synthesize_text(engine, args.text, speed)
        if not audio.samples.size:
            print("Nada para falar nesse texto.")
            return 1
        print(
            f"Síntese: {synthesis_seconds:.2f} s para {audio.seconds:.1f} s de fala "
            f"(fator de tempo real {synthesis_seconds / audio.seconds:.2f}; abaixo de 1 é mais "
            "rápido que a fala)."
        )
        if args.save:
            write_wav(args.save, audio.samples, audio.sample_rate)
            print(f"Áudio salvo em {args.save}")
        if not args.no_playback:
            backend = load_backend()
            selection = select_device(
                list_devices(backend),
                DeviceKind.OUTPUT,
                args.output or settings.audio_output_device,
            )
            if selection.used_fallback:
                print("Saída pedida não encontrada; usando a padrão (veja jarvis-mic-test --list).")
            print(f"Tocando em: {selection.device.name}")
            Player(backend).play(
                audio.samples, audio.sample_rate, selection.device, volume=settings.tts_volume
            )
        return 0
    except TtsError as exc:
        print(f"\nErro de voz: {exc}", file=sys.stderr)
        return 1
    except AudioError as exc:
        print(f"\nErro de áudio: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrompido.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
