"""Links into the Hadathana site: the reader's page for a hadith or a narrator.

The API's own `url` points at the source the text came from (bukhari-pedia.net); the
server leaves it out. These are the pages a reader can open on Hadathana itself.
"""

import os

DEFAULT_SITE_URL = "https://www.hadathana.app"


def site_url() -> str:
    """The site's base URL, from HADATHNA_SITE_URL, or the public site's."""
    return os.environ.get("HADATHNA_SITE_URL", DEFAULT_SITE_URL).rstrip("/")


def hadith_page_url(number: int) -> str:
    """The reader's page for a hadith number."""
    return f"{site_url()}/hadith/{number}"


def narrator_page_url(narrator_id: int) -> str:
    """The reader's page for a narrator.

    The query form opens on every site release: the public site serves only it, and
    the newer one answers it with a redirect to /narrator/{id}.
    """
    return f"{site_url()}/narrator?nid={narrator_id}"
