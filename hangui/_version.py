"""Version of this package and of the hangui it talks to.

The SDK version equals the hangui release it is built against
(contracts.md §11.5); keep it in step with the ``HANGUI_VERSION`` file.
"""

__version__ = "0.1.0"

#: ``protocol`` of the hangui HTTP API this SDK speaks (contracts.md §10.3).
PROTOCOL = 1
