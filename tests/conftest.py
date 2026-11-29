"""Hypothesis profiles: ``dev`` locally, ``ci`` with ``HYPOTHESIS_PROFILE=ci``.

``ci`` runs a fixed number of examples in a fixed order, so a CI run is reproducible.
"""

import os

from hypothesis import settings

settings.register_profile("dev", max_examples=100, deadline=None)
settings.register_profile("ci", max_examples=200, deadline=None, derandomize=True)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))
