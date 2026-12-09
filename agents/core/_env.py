"""Process-wide environment fixes, applied on first import of agents.core.

- LiteLLM fetches its model price map from GitHub at import time; use the bundled copy instead.
- On machines with TLS-intercepting antivirus (Avast here), httpx/certifi reject the proxy's CA.
  If REQUESTS_CA_BUNDLE points at a bundle that includes the system roots, reuse it for httpx/ssl.
"""

import os

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

_bundle = os.environ.get("REQUESTS_CA_BUNDLE")
if _bundle and os.path.exists(_bundle):
    os.environ.setdefault("SSL_CERT_FILE", _bundle)
