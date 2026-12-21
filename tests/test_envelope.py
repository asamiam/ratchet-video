"""Finding where speech starts and stops in a loudness envelope."""
import numpy as np

from ratchet.envelope import is_speech, offset, onset


def test_words_are_found_between_silences():
    db, quiet = np.full(300, -80.0), -60
    db[100:150] = db[180:260] = -20         # words at 1.00-1.50 s and 1.80-2.60 s
    assert onset(db, 0.5, 1.4, quiet) == 1.0 and offset(db, 1.2, 1.7, quiet) == 1.5
    assert is_speech(db, 1.2, quiet) and not is_speech(db, 1.65, quiet)
    assert onset(db, 0.1, 0.9, quiet) is None
