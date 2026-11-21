"""Build stamp — overwritten by scripts/build_release.py at release time.

The committed default ("dev") means this tree was not produced by the
release builder. BUILD_LABEL identifies the package round, so two installs
reporting the same engine version can still be told apart at runtime
(Round 76: the round previously existed only in the ZIP filename).
"""

BUILD_LABEL = "dev"
