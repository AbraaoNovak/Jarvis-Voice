"""Speech recognition test and benchmark: ``jarvis-stt-test``.

Records from the microphone (or reads an audio file), transcribes it with one
or more Whisper models and reports where it ran and how fast. Use ``--save``
to keep the recording and ``--file`` to replay the exact same audio on another
computer, so the laptop and the desktop are compared fairly.
"""

from __future__ import annotations

import argparse
import dataclasses
import gc
import os
import sys
import wave
from pathlib import Path

import numpy as np
import numpy.typing as npt

from app.core.config import get_settings_or_exit
from app.core.logging_config import configure_logging
from app.diagnostics.mic_test import diagnose, record_with_meter
from app.services.audio import AudioError, DeviceKind, list_devices, load_backend, select_device
from app.services.stt import (
    STT_SAMPLE_RATE,
    SttEngineInfo,
    SttError,
    Transcript,
    WhisperEngine,
    config_from_settings,
)

MAX_FILE_SECONDS = 120


def save_wav(path: Path, samples: npt.NDArray[np.float32]) -> None:
    """16-bit mono WAV at 16 kHz (only when the user asks with --save)."""
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(STT_SAMPLE_RATE)
        wav.writeframes(pcm.tobytes())


def load_audio_file(path: Path) -> npt.NDArray[np.float32]:
    if not path.is_file():
        raise SystemExit(f"Arquivo não encontrado: {path}")
    from faster_whisper.audio import decode_audio  # decodes WAV, MP3, M4A... via PyAV

    samples = np.asarray(decode_audio(str(path), sampling_rate=STT_SAMPLE_RATE), np.float32)
    if samples.size > MAX_FILE_SECONDS * STT_SAMPLE_RATE:
        raise SystemExit(f"Arquivo longo demais (máximo {MAX_FILE_SECONDS} s).")
    return samples


def record(seconds: float, input_name: str | None) -> npt.NDArray[np.float32]:
    backend = load_backend()
    selection = select_device(list_devices(backend), DeviceKind.INPUT, input_name)
    print(f"Microfone: {selection.device.name}")
    print("Fale uma frase em português (ex.: 'Jarvis, qual a previsão do tempo para amanhã?')")
    recording = record_with_meter(backend, selection.device, seconds)
    usable, messages = diagnose(recording)
    print(messages[-1])
    if not usable:
        raise SystemExit("Gravação sem som utilizável; rode 'jarvis-mic-test' primeiro.")
    return recording.samples


def describe(info: SttEngineInfo, transcript: Transcript) -> str:
    where = info.device.upper() + (" (a GPU falhou; usando CPU)" if info.fell_back_to_cpu else "")
    return "\n".join(
        [
            f"Modelo:      {info.model}  [{info.compute_type}]",
            f"Executou em: {where}",
            f"Carregar:    {info.load_seconds:.1f} s",
            f"Transcrever: {transcript.processing_seconds:.2f} s para "
            f"{transcript.audio_seconds:.1f} s de áudio "
            f"(fator de tempo real {transcript.real_time_factor:.2f})",
            f"Texto:       {transcript.text or '(nada reconhecido)'}",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Testa o reconhecimento de fala do Jarvis.")
    parser.add_argument("--file", type=Path, help="transcreve este arquivo de áudio")
    parser.add_argument("--seconds", type=float, default=5.0, help="duração da gravação (1-30)")
    parser.add_argument("--input", metavar="NOME", help="microfone (padrão: sistema)")
    parser.add_argument(
        "--models", help="modelos separados por vírgula (ex.: small,medium,large-v3-turbo)"
    )
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], help="força o dispositivo")
    parser.add_argument(
        "--compute-type",
        choices=["auto", "float16", "int8_float16", "int8", "float32"],
        help="precisão numérica",
    )
    parser.add_argument("--save", type=Path, metavar="ARQUIVO.wav", help="salva a gravação")
    args = parser.parse_args(argv)
    if not 1.0 <= args.seconds <= 30.0:
        parser.error("--seconds deve estar entre 1 e 30")

    settings = get_settings_or_exit()
    configure_logging("WARNING", "console")  # show GPU fallback warnings, nothing else
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # cosmetic Windows warning

    try:
        samples = load_audio_file(args.file) if args.file else record(args.seconds, args.input)
    except AudioError as exc:
        print(f"Erro de áudio: {exc}", file=sys.stderr)
        return 2
    if args.save and not args.file:
        save_wav(args.save, samples)
        print(f"Gravação salva em {args.save} (use --file para repetir o teste).")

    base = config_from_settings(settings)
    if args.device:
        base = dataclasses.replace(base, device=args.device)
    if args.compute_type:
        base = dataclasses.replace(base, compute_type=args.compute_type)
    models = [m.strip() for m in args.models.split(",") if m.strip()] if args.models else [None]

    failures = 0
    for model in models:
        engine = WhisperEngine(dataclasses.replace(base, model=model or base.model))
        print(
            f"\nCarregando {model or base.model or 'modelo automático'}... "
            "(na primeira vez o modelo é baixado; pode levar alguns minutos)"
        )
        try:
            info = engine.load()
            print(describe(info, engine.transcribe(samples)))
        except SttError as exc:
            failures += 1
            print(f"Erro: {exc}", file=sys.stderr)
        del engine
        gc.collect()  # release VRAM before loading the next model
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
