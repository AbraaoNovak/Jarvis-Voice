"""Make NVIDIA's pip-installed CUDA libraries visible to ctranslate2 on Windows.

``uv sync --extra cuda`` installs cuBLAS and cuDNN as wheels whose DLLs live in
``site-packages/nvidia/<library>/bin``. Windows does not search there, so the
directories are registered before ctranslate2 is imported. cuDNN loads its
sub-libraries with the default search order, which uses PATH, so PATH is
extended as well (for this process only).
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
from pathlib import Path

_lock = threading.Lock()
_registered: list[str] | None = None


def find_nvidia_dll_dirs() -> list[Path]:
    spec = importlib.util.find_spec("nvidia")
    if spec is None or not spec.submodule_search_locations:
        return []
    return sorted(
        bin_dir
        for location in spec.submodule_search_locations
        for bin_dir in Path(location).glob("*/bin")
        if bin_dir.is_dir()
    )


def prepare_cuda_libraries() -> list[str]:
    """Register the DLL directories once. Returns them (empty off Windows)."""
    global _registered
    with _lock:
        if _registered is not None:
            return _registered
        directories: list[str] = []
        if sys.platform == "win32":
            for directory in find_nvidia_dll_dirs():
                os.add_dll_directory(str(directory))
                directories.append(str(directory))
            if directories:
                os.environ["PATH"] = os.pathsep.join([*directories, os.environ.get("PATH", "")])
        _registered = directories
        return directories
