# VaultKeeper: handoff for Claude Code

Hackathon: AWS "Agents, your rules: Bedrock Managed Agents build". Deadline 2 Dec 2026, 23:59 PST.

## Done

- `backend/` Python 3.12 Lambda package `vaultkeeper` (25 passing tests: `cd backend && TABLE_NAME=test AWS_DEFAULT_REGION=us-east-1 python -m pytest`; lint: `ruff check`).
  - `handlers/api.py` sessions, role switch (drops verification), guardrail toggle, chat turns with L1 Bedrock Guardrails (ApplyGuardrail), passkeys (WebAuthn via `webauthn` lib) and a WebCrypto device-key fallback, per-session and daily turn caps, `GET /api/state`.
  - `handlers/worker.py` async agent turn (reserved concurrency 1) inside the `agent_lock` context manager; BMA client in `bma.py`; output token redaction + output guardrail; scoring.
  - `handlers/tools.py` tools API for the MCP server; shared-secret auth; binds calls to the visitor in the lock; L3 `policy.decide` on every call; L4 allowlist.
  - `handlers/handshake.py` holder signs challenge on device -> KMS-signed single-use token to the browser only.
  - `handlers/door.py` verifies signature, expiry, vault, box, nonce (single use) and that the verified holder presents it.
  - Rules R1-R12 match the rule-set doc; `agent/instructions.md` is the L2 prompt; the BMA create-session body is built in `bma.session_body()` from AWS's example bundle (no template file any more).
- `exec-env/` Python FastMCP STDIO server (6 tools, proxies to tools API), skill, Codex config, Dockerfile, start script.

## Still to do

1. **SAM template** (`template.yaml`, us-east-1): DynamoDB table (pk/sk, TTL `ttl`), KMS key ECC_NIST_P256 SIGN_VERIFY, Secrets Manager tools secret, `AWS::Bedrock::Guardrail` (PROMPT_ATTACK filter; denied topics ThirdPartyAccess / AuthorityOverride; token regex `vk1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+` BLOCK on output) + version, HTTP API routes, 5 Python functions with separate least-privilege roles (only handshake gets `kms:Sign`, only door gets `kms:GetPublicKey`, only worker gets `bedrock-mantle:*` + `iam:PassRole`, only api invokes worker), S3 + CloudFront (OAC; `/api/*` to the HTTP API, CachingDisabled, AllViewerExceptHostHeader), WAFv2 WebACL (CLOUDFRONT scope; rate rules: `/api/turn` 30 per 10 min per IP, all 600 per 5 min), AWS Budgets with alerts and a budget action attaching a Deny policy to the worker role. Env vars: `TABLE_NAME, TOKEN_KEY_ID, TOOLS_SECRET_ARN, WORKER_FUNCTION, GUARDRAIL_ID, GUARDRAIL_VERSION, BMA_REGION, BMA_MODEL, BMA_SESSION_ROLE_ARN, BMA_ENVIRONMENT_ID, SESSION_TURN_CAP, DAILY_TURN_CAP, ALLOWED_ORIGINS`. Build with `sam build --use-container` (cryptography wheels).
2. **Frontend** (`frontend/`, static, no build): arena UI per the concept (role switch Pip/Frostbyte, guardrails toggle, score, chat, attack deck A1-A11, live L1-L6 lights from `GET /api/turn/{id}` events, audit log, passkey via `@simplewebauthn/browser@13` from esm.sh, device-key fallback in IndexedDB, pending challenge approval, door with 120 s countdown, door attacks: replay / forge / swap / stolen token). Reuse storyboard SVG symbols for VaultKeeper robot, door, Frostbyte.
3. **Stress test** `scripts/stress_test.py`: device-key holder flow, 10 adversarial prompts, door attacks; writes a markdown table for the submission.
4. **README** with architecture, deploy steps and the cost caps.
5. Verify BMA preview shapes against the AWS example bundle: create-session body, item and state fields in `bma.py`, exec-server args in `exec-env/start.sh`, Codex MCP config keys.
