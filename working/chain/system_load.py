"""Small host-load readings shared by the chain and its screenshot helper."""

import os


def one_minute_load_per_core():
    """Return the host's one-minute load divided by its logical CPUs, or None when unavailable."""
    try:
        load = os.getloadavg()[0]
        cores = os.cpu_count()
        if cores is None or cores < 1:
            return None
        return load / cores
    except (AttributeError, OSError, TypeError, ValueError):
        return None
