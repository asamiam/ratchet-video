"""The edit of this video, as data. Replace the example lines, then: ratchet build "<folder>" --until cut -v

Times are source seconds from edit/takes_packed.md: first word's start .. last word's end. Edges are snapped to the
sound for you, so never cut inside a word. Several windows on one line are joined tight: use that to drop a false start.
"""
from ratchet.cut import Take
from ratchet.spec import Version

# (name = the footage file's name without its ending, path from edit/)
ME = Take("my recording", "../footage/my recording.mov")

SCRIPT = [  # (source, [(start, end), ...], name for this line), in the order they play
    (ME, [(3.60, 10.36)], "hook"),
    (ME, [(20.10, 22.45), (24.00, 27.18)], "setup"),
    (ME, [(41.02, 44.90)], "payoff"),
]

VERSIONS = {"mobile": Version()}
