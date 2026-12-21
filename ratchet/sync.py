"""Where does a clip sit in another recording? Audio cross-correlation (e.g. a reaction take, recorded while
the clip played from a speaker). Use it to cut matching pieces of a long take instead of processing all of it.

Usage: python -m ratchet.sync <clip> <start> <end> <take>  -> prints take time of <clip>@<start> and the offset
Python: from ratchet.sync import offset; t = offset(clip, a, b, take)   # take time of clip@a
"""
import subprocess
import sys
from functools import lru_cache

import numpy as np

SR = 4000  # speech envelope detail is plenty for a lock; keeps whole takes cheap


def audio(path, ss=None, t=None):
    a = ["ffmpeg", "-v", "error"] + (["-ss", f"{ss:.3f}"] if ss is not None else []) + ["-i", str(path)] + \
        (["-t", f"{t:.3f}"] if t else []) + ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    x = np.frombuffer(subprocess.run(a, capture_output=True, check=True).stdout, np.float32)
    return x - x.mean()


@lru_cache(maxsize=4)
def _take(path):
    return audio(path)


def offset(clip, a, b, take):
    """Take time where clip[a:b] plays (best cross-correlation peak)."""
    seg, ref = audio(clip, a, b - a), _take(str(take))
    nf = 1 << (len(ref) + len(seg) - 1).bit_length()
    c = np.fft.irfft(np.fft.rfft(ref, nf) * np.conj(np.fft.rfft(seg, nf)), nf)[:len(ref) - len(seg)]
    return int(np.argmax(c)) / SR


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    clip, a, b, take = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    t = offset(clip, a, b, take)
    print(f"{t:.2f}  (offset {t - a:+.2f})")


if __name__ == "__main__":
    main()
