"""The Whisper versions that can listen to the song: which there are, which are installed, and how to install one."""
import shutil
import time
from pathlib import Path

MODELS = {   # name: (download in MB, what to expect)
    "base": (150, "fastest, understands singing poorly"),
    "small": (490, "fast, fine for clear voices in widely spoken languages"),
    "medium": (1530, "slower, better with other languages and buried voices"),
    "turbo": (1620, "large-v3 made quicker, with nearly its accuracy"),
    "large-v3": (3090, "slowest, understands the most"),
}


def folder(name):
    """Where the model is on this computer, or None."""
    from faster_whisper.utils import download_model
    try:
        path = Path(download_model(name, local_files_only=True))
    except ValueError as err:      # not a model name
        raise SystemExit(str(err))
    except Exception:              # huggingface_hub has several errors for "not here"
        return None
    return path if (path / "model.bin").exists() else None


def listing():
    return [f"{name:9} {'installed' if folder(name) else f'not installed, download {size / 1000:.1f} GB'}: {about}"
            for name, (size, about) in MODELS.items()]


def require(name):
    if not folder(name):
        raise SystemExit(f"Whisper '{name}' is not installed. If the user chose it: python scripts/make_video.py --install-model {name}")


def install(name):
    if folder(name):
        return f"Whisper '{name}' is already installed"
    from faster_whisper.utils import download_model
    from huggingface_hub.constants import HF_HUB_CACHE
    size = MODELS.get(name, (3100,))[0]
    disk = next(p for p in [Path(HF_HUB_CACHE), *Path(HF_HUB_CACHE).parents] if p.exists())
    free = shutil.disk_usage(disk).free / 1e6
    if free < size * 1.2:
        raise SystemExit(f"not enough space for Whisper '{name}': it needs {size / 1000:.1f} GB, {free / 1000:.1f} GB are free")
    print(f"downloading Whisper '{name}' ({size / 1000:.1f} GB) from huggingface.co ...", flush=True)
    begin = time.time()
    try:
        download_model(name)
    except Exception as err:
        raise SystemExit(f"the download stopped: {err}\nRun the same command again to continue it.")
    if not folder(name):
        raise SystemExit(f"the download of Whisper '{name}' is incomplete. Run the same command again.")
    return f"Whisper '{name}' installed in {time.time() - begin:.0f}s"
