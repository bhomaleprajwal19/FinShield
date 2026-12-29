"""Arrays on the network: NumPy's own file format, read with pickle switched off so that no code can travel."""
import io

import numpy as np


def pack(**arrays):
    out = io.BytesIO()
    np.savez(out, **arrays)
    return out.getvalue()


def unpack(raw):
    with np.load(io.BytesIO(raw), allow_pickle=False) as f:
        return {k: f[k] for k in f.files}
