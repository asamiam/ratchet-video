"""The models ratchet runs. They live inside the environment (<env>/share/ratchet/models, or $RATCHET_MODELS), each pinned to
one version, so an environment holds everything it needs and removing it removes them. `ratchet setup` fetches them all;
a missing one is fetched on first use.

  speech     faster-whisper large-v3   3.1 GB  MIT           transcripts
  alignment  torchaudio MMS_FA         1.2 GB  CC-BY-NC 4.0  word times
  matting    Robust Video Matting       15 MB  GPL-3.0       background removal
  faces      OpenCV YuNet              230 KB  MIT           eye tracking
"""
from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("RATCHET_MODELS") or Path(sys.prefix) / "share" / "ratchet" / "models")
WHISPER = {"large-v3": "edaa852ec7e145841d8ffdb056a99866b5f0a478", "small": "536b0662742c02347bc0e980a01041f333bce120"}
MATTING = "PeterL1n/RobustVideoMatting:53d74c6826735f01f4406b5ca9075eee27bec094"
FACES_URL = ("https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/"
             "models/face_detection_yunet/face_detection_yunet_2023mar.onnx")
FACES_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


def fetch(url: str, out: Path, sha256: str) -> Path:
    """Download url to out once; a file with the wrong checksum is never kept."""
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(out.suffix + ".part")
    urllib.request.urlretrieve(url, part)
    if hashlib.sha256(part.read_bytes()).hexdigest() != sha256:
        part.unlink()
        raise RuntimeError(f"{url}: checksum mismatch, not kept")
    return part.replace(out)


def faces() -> Path:
    """Path of the YuNet face detector."""
    return fetch(FACES_URL, HOME / "face_detection_yunet_2023mar.onnx", FACES_SHA256)


def speech(size: str = "large-v3", **options):
    """A loaded faster-whisper model."""
    from faster_whisper import WhisperModel
    from huggingface_hub import snapshot_download
    folder = HOME / f"whisper-{size}"
    done = folder / ".complete"  # written last: an interrupted download is resumed, not used
    if not done.exists():
        snapshot_download(f"Systran/faster-whisper-{size}", revision=WHISPER[size], local_dir=folder)
        done.touch()
    return WhisperModel(str(folder), compute_type="int8", **options)


def _torch_home():
    import torch
    torch.hub.set_dir(str(HOME / "torch"))
    return torch


def alignment():
    """(model, tokenizer, aligner) for forced alignment."""
    from torchaudio.pipelines import MMS_FA
    _torch_home()
    return MMS_FA.get_model(with_star=False), MMS_FA.get_tokenizer(), MMS_FA.get_aligner()


def matting():
    """(model, device) for background removal, on the GPU when there is one."""
    torch = _torch_home()
    dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    # skip_validation: torch.hub only knows branches and tags; a commit is the stricter pin
    model = torch.hub.load(MATTING, "mobilenetv3", trust_repo=True, skip_validation=True)
    return model.eval().to(dev), dev


ALL = {"speech": speech, "alignment": alignment, "matting": matting, "faces": faces}
