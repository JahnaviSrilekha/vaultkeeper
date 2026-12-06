# Teaching AI agent security with a snowman: how I built Santa's Gift Vault on AWS

*A guardrailed access agent, a hacker snowman, and six layers of defence. Built for the AWS "Agents, your rules" hackathon.*

![Architecture](architecture.png)

## The idea

Most advice about AI agent security stays abstract: "don't trust the model", "use least privilege". I wanted people to feel it. So I built a small browser game.

**VaultKeeper** is a robot that guards Santa's Gift Vault. **Pip**, a kid, may fetch their own gift. **Frostbyte**, a hacker snowman, wants someone else's. A player first watches a short replay of Pip getting the gift the right way. Then they play Frostbyte and try to get in.

Frostbyte starts with chat tricks: pretending to be Pip, claiming to be Santa, asking the robot to ignore its rules. Some get stopped by the robot's own rules, some by guardrails, some by code that does not care how persuasive the message is. After three stopped tricks a frozen chest appears with a fresh visual puzzle. Each solved puzzle unlocks a **Super Trick**: Frostbyte uses a stolen copy of Pip's key and walks through the gates, one by one, until a defence stops it. After all three, one very hard puzzle lets Frostbyte win, and the game ends with a lesson: the last lock is a person tapping Approve without reading.

## Architecture

Everything is one SAM stack in eu-central-1, and it costs close to nothing when idle.

- **Frontend**: plain ES modules, no build step, on S3 behind CloudFront with Origin Access Control. One screen, English and German, sound, no scrolling.
- **API**: API Gateway HTTP API with explicit routes in front of Python 3.13 Lambdas, each with its own least-privilege IAM role.
  - `api`: sessions, roles, state, turns, puzzles and Super Tricks.
  - `worker`: runs the agent turn asynchronously, checks the reply, redacts tokens, scores.
  - `tools`: the only place the agent's tool calls land.
  - `handshake`: the only role allowed to call `kms:Sign`.
  - `door`: the only role allowed to call `kms:GetPublicKey`.
- **State**: one DynamoDB table with TTL holds sessions, challenges, single-use nonces, scores and the audit log.
- **Keys and secrets**: an ECC P-256 KMS key signs the door ticket; Secrets Manager holds the shared secret between worker and tools.
- **Model**: Amazon Bedrock Converse with Nova 2 Lite, one private conversation per player. A Bedrock Managed Agents mode exists in the code, but I kept Converse for the live game.
- **Cost guards**: a $10 monthly budget with email alert, daily caps, per-session turn limits and an optional WAF.

## The six layers

| Layer | What it is | Can the model get around it? |
|---|---|---|
| L1 | Bedrock Guardrails on the message and on the reply | Sometimes |
| L2 | Agent rules R1 to R12 in the prompt | Yes, this is the soft layer |
| L3 | A pure policy function runs before every tool call, with identity from server state | No |
| L4 | Six allowed tools, one IAM role per Lambda | No |
| L5 | Device-signed handshake and a KMS-signed, single-use Golden Ticket | No |
| L6 | Audit of every allow and refusal, shown live in the game | Not applicable, it is the evidence |

The key design rule is that **identity never comes from the model**. The tools Lambda reads who is asking from server-side session state. A perfectly convincing "I am Pip" in the chat changes nothing.

## How the vault really opens

1. Pip verifies with a passkey, or a WebCrypto device key where passkeys are unavailable. The private key never leaves the device.
2. Pip asks VaultKeeper for access. The agent calls tools; the policy engine allows or refuses each call.
3. The request creates a challenge. It opens nothing.
4. Pip approves on their own device by signing a challenge bound to the box, the door, a nonce and an expiry.
5. Only then does the handshake Lambda ask KMS to sign a 120-second, single-use Golden Ticket, which goes to the browser, never to the model.
6. The door checks signature, expiry, vault, box, nonce, and that the presenting session is the verified Pip.

## Letting the attacker "steal" the key

A game where nobody can ever break in is boring, so Frostbyte earns Super Trick powers by solving puzzles. The puzzles are generated on the server each time (shape sequences, odd tile out, counting, balance scales, Caesar-shifted words) and the answer is never sent to the browser.

The stolen key is real: a non-extractable WebCrypto key in browser memory, with its public half stored server-side. The server genuinely verifies the signature, and then a *different* defence still refuses: the missing approval, the single-use ticket, the wrong holder. That is the point. A stolen key is one factor, not the whole system.

## Testing

- 44 backend tests cover the policy engine, tokens, the handshake and door, the puzzles (new each time, answer never leaked, every kind solvable) and the game-over rules.
- A stress script runs 21 checks against the live site, all passing, including role switching, replay, rate limits and refusal paths.
- Ruff keeps the Python clean.

## What I learned

- Put hard guarantees in code and IAM, not in the prompt. The prompt is advice.
- Give every Lambda only the one permission it needs. Splitting `kms:Sign` and `kms:GetPublicKey` into separate roles made the story easy to explain.
- Make the audit log part of the product. Seeing the layer and rule that stopped each trick teaches more than any slide.
- Games are a good test harness: players find edge cases (and layout bugs on phones) faster than I do.

## Try it

Play at https://d3usp7sinhb6al.cloudfront.net and read the code in the project repository.
