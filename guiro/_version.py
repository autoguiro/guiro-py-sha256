"""Version of this package and of the guiro it talks to.

The SDK version equals the guiro release it is built against
(contracts.md §11.5); keep it in step with the ``GUIRO_VERSION`` file.
"""

__version__ = "0.1.0"

#: ``protocol`` of the guiro HTTP API this SDK speaks (contracts.md §10.3).
PROTOCOL = 1
