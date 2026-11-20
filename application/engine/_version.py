"""Single source of truth for the BTCUSD Desktop version.

Round 74 (Foundations): before this module existed, the version was a
hand-edited literal in at least six places and they had drifted — the
server and desktop reported 3.9.102-btc while analysis exports, the
audit log and the scanner banner still stamped 3.9.76-btc. Import the
version from here; never write another version literal in shipped code.
`tests/test_round74_foundations.py` asserts every surface agrees.
"""

__version__ = "3.9.102-btc"

# Alias used by the HTTP server (server.APP_VERSION).
APP_VERSION = __version__

# Window-title form, without the "-btc" suffix.
DISPLAY_VERSION = __version__.removesuffix("-btc")

# Default rule version stamped into audit-log events.
RULE_VERSION = f"super-agent-{__version__}"
