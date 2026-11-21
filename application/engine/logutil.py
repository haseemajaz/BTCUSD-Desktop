"""Shared logging for the engine (Round 76, Step 2).

One design constraint drives this module: several test harnesses capture
output with contextlib.redirect_stdout, and the desktop shell redirects
sys.stdout to session.log at runtime. A logging handler bound to the
sys.stdout object that existed at import time would bypass both. The
handler below resolves sys.stdout at emit time, and the formatter is the
bare message, so a converted print() produces byte-identical output.
"""
from __future__ import annotations

import logging
import sys


class _StdoutHandler(logging.Handler):
    def emit(self, record):
        try:
            stream = sys.stdout
            if stream is None:
                return
            stream.write(self.format(record) + "\n")
            stream.flush()
        except Exception:
            pass  # logging must never take the app down


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(isinstance(h, _StdoutHandler) for h in logger.handlers):
        handler = _StdoutHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
