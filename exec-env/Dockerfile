# VaultKeeper execution environment for Bedrock Managed Agents (self-hosted compute).
# Runs `codex exec-server`, which connects out to BMA, plus the vaultkeeper STDIO MCP server.
#
# Build (from exec-env/, with the Linux Codex binary at bin/codex, see README):
#   docker build -t vaultkeeper-exec .
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 agent \
 && pip install --no-cache-dir "mcp>=1.2,<2"

COPY bin/codex /usr/local/bin/codex
COPY mcp_server/ /opt/vaultkeeper/mcp_server/
COPY skills/ /home/agent/.codex/skills/
COPY codex-config.toml /home/agent/.codex/config.toml
COPY start.sh /opt/vaultkeeper/start.sh

RUN chmod 0755 /usr/local/bin/codex /opt/vaultkeeper/start.sh \
 && mkdir -p /home/agent/workspace \
 && chown -R agent:agent /home/agent

USER agent
ENV CODEX_HOME=/home/agent/.codex
WORKDIR /home/agent/workspace
ENTRYPOINT ["/opt/vaultkeeper/start.sh"]
