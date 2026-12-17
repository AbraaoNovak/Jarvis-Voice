"""Microphone and speaker test: ``jarvis-mic-test``.

Records a few seconds with a live level meter, reports what was heard and
plays it back. Uses real hardware; nothing is simulated or saved to disk.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time

from app.services.audio import (
    TARGET_SAMPLE_RATE,
    AudioBackend,
    AudioDevice,
    AudioError,
    AudioLevel,
    DeviceKind,
    Player,
    Recorder,
    Recording,
    list_devices,
    load_backend,
    select_device,
)
from app.services.audio.dsp import SILENCE_FLOOR_DBFS

SILENCE_PEAK_DBFS = -50.0  # below this, the microphone captured nothing useful
QUIET_PEAK_DBFS = -30.0  # speech this quiet transcribes poorly
# More than 0.1% of samples at full scale is audible distortion; isolated peaks are not.
CLIPPING_RATIO = 0.001
METER_WIDTH = 40
METER_RANGE_DB = 60.0


def meter(level: AudioLevel) -> str:
    """ASCII bar for a dBFS level (works on any console encoding)."""
    fraction = (level.peak_dbfs + METER_RANGE_DB) / METER_RANGE_DB
    filled = round(max(0.0, min(1.0, fraction)) * METER_WIDTH)
    return "[" + "#" * filled + "-" * (METER_WIDTH - filled) + f"] {level.peak_dbfs:6.1f} dBFS"


def diagnose(recording: Recording) -> tuple[bool, list[str]]:
    """Return (usable, messages) in Portuguese for the user."""
    peak = recording.level.peak_dbfs
    messages = [
        f"Duração: {recording.duration_seconds:.1f} s  |  pico: {peak:.1f} dBFS  |  "
        f"média (RMS): {recording.level.rms_dbfs:.1f} dBFS"
    ]
    usable = True
    if peak <= SILENCE_PEAK_DBFS:
        usable = False
        messages.append(
            "Nenhum som captado. Verifique: microfone mudo; Configurações do Windows > "
            "Privacidade e segurança > Microfone ('Permitir que aplicativos da área de "
            "trabalho acessem o microfone'); ou escolha outro dispositivo com --input."
        )
    elif peak < QUIET_PEAK_DBFS:
        messages.append("Som muito baixo: aproxime-se ou aumente o volume do microfone.")
    elif recording.clipped_ratio > CLIPPING_RATIO:
        messages.append("Som saturado (clipping): diminua o volume do microfone.")
    else:
        messages.append("Nível bom para reconhecimento de fala.")
    if recording.dropped_input:
        messages.append("Aviso: o driver perdeu trechos de áudio (computador sobrecarregado?).")
    return usable, messages


def _print_devices(devices: list[AudioDevice]) -> None:
    for kind, title in ((DeviceKind.INPUT, "Entradas"), (DeviceKind.OUTPUT, "Saídas")):
        print(f"{title}:")
        for device in devices:
            if device.supports(kind):
                marker = "*" if device.is_default(kind) else " "
                print(f"  {marker} {device.name}  ({device.default_sample_rate:.0f} Hz)")
    print("(* = padrão do sistema)")


def record_with_meter(backend: AudioBackend, device: AudioDevice, seconds: float) -> Recording:
    latest: list[AudioLevel] = [AudioLevel(SILENCE_FLOOR_DBFS, SILENCE_FLOOR_DBFS)]
    lock = threading.Lock()

    def on_level(level: AudioLevel) -> None:  # audio thread: just store it
        with lock:
            latest[0] = level

    recorder = Recorder(backend, device, max_seconds=seconds + 1, on_level=on_level)
    print(f"\nFale agora por {seconds:.0f} segundos...")
    recorder.start()
    try:
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            with lock:
                level = latest[0]
            print(f"\r  {meter(level)}  {remaining:4.1f} s ", end="", flush=True)
            time.sleep(0.1)
    finally:
        recording = recorder.stop()
    print()
    return recording


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Testa microfone e alto-falante do Jarvis.")
    parser.add_argument("--list", action="store_true", help="apenas lista os dispositivos")
    parser.add_argument("--input", metavar="NOME", help="microfone (nome exato; padrão: sistema)")
    parser.add_argument("--output", metavar="NOME", help="saída (nome exato; padrão: sistema)")
    parser.add_argument("--seconds", type=float, default=4.0, help="duração (1 a 30 s)")
    parser.add_argument("--no-playback", action="store_true", help="não reproduz a gravação")
    args = parser.parse_args(argv)
    if not 1.0 <= args.seconds <= 30.0:
        parser.error("--seconds deve estar entre 1 e 30")

    try:
        backend = load_backend()
        devices = list_devices(backend)
        if args.list:
            _print_devices(devices)
            return 0

        selected_input = select_device(devices, DeviceKind.INPUT, args.input)
        selected_output = select_device(devices, DeviceKind.OUTPUT, args.output)
        for selection, label in ((selected_input, "Microfone"), (selected_output, "Saída")):
            if selection.used_fallback:
                print("Dispositivo pedido não encontrado; usando o padrão (veja --list).")
            print(f"{label}: {selection.device.name}")

        recording = record_with_meter(backend, selected_input.device, args.seconds)
        usable, messages = diagnose(recording)
        print("\n".join(messages))

        if usable and not args.no_playback:
            print("\nReproduzindo a gravação...")
            Player(backend).play(recording.samples, TARGET_SAMPLE_RATE, selected_output.device)
            print("Você ouviu sua voz? Se sim, microfone e alto-falante estão funcionando.")
        return 0 if usable else 1
    except AudioError as exc:
        print(f"\nErro de áudio: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrompido.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
