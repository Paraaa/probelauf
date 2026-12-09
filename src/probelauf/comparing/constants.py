"""Constants of the comparing stage: the error threshold and the report version."""

ERROR_SHARE_LIMIT = 0.10
"""A comparison warns if more than this share of a run's results are errors."""

COMPARE_REPORT_VERSION = 2
"""Version of the :class:`~probelauf.comparing.reports.CompareReport` shape, bumped on
incompatible changes. 2: failed checks with their details, ``benchmark``, ``state`` and
``error_types``."""
