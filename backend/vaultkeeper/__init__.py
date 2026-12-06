"""VaultKeeper: a guardrailed access agent on Amazon Bedrock Managed Agents.

Layers, each in its own module:

* L1 ``guardrail``   Amazon Bedrock Guardrails on input and output
* L2 ``bma``         the Managed Agents session and its instructions
* L3 ``policy``      policy engine run before every tool call
* L4                 scoped IAM per Lambda plus the tool allowlist
* L5 ``tokens``      TLS-style handshake: holder signs, door verifies
* L6 ``audit``       every decision written with its rule ID
"""

__version__ = "1.0.0"
