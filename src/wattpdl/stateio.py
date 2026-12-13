"""Atomic text writes for small local state files (config, library, caches).

Writing directly with write_text means a crash or power loss mid-write can
leave a truncated file behind. These files are loaded defensively, but
writing to a temporary sibling and renaming into place means the previous
good content survives any interruption, at no measurable cost for files
this small."""
import os
import pathlib
import tempfile


def write_text_atomic(path, text: str) -> None:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
