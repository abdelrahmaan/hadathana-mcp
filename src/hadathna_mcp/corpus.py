"""Which corpus this server serves: HADATHNA_CORPUS, bukhari (the default) or nine.

One codebase serves both, and the mode is read once at startup. Prod leaves the
variable unset, so it keeps answering over /api/v3 exactly as 0.2.2 did; dev sets
nine, and the nine books arrive over /api/v4. A misspelling stops the process: MCP
clients cache the tool list, so a silent switch of corpus would answer "not found"
for a hadith of Muslim.
"""

import os
from dataclasses import dataclass

ENV = "HADATHNA_CORPUS"
BUKHARI = "bukhari"
NINE = "nine"
MODES = (BUKHARI, NINE)
DEFAULT = BUKHARI


def mode() -> str:
    """HADATHNA_CORPUS as one of MODES: bukhari when unset, ValueError when unknown."""
    raw = os.environ.get(ENV, "").strip()
    if not raw:
        return DEFAULT
    if raw not in MODES:
        raise ValueError(
            f"{ENV} must be {' or '.join(MODES)}, not {raw!r}: leave it unset for "
            f"{DEFAULT}."
        )
    return raw


@dataclass
class Readiness:
    """What the startup probe of the corpus's API found (nine mode only).

    `build_id` is the Gold build /api/v4 answered over, logged at startup so an eval
    run can be pinned to it; `ok` is False when that one probe failed, and /health
    then answers non-200. Bukhari mode reads a stable /api/v3 and starts ready.
    """

    ok: bool = True
    build_id: str | None = None
