#!/bin/sh
# Attaches a Codex exec-server to ONE Managed Agents environment.
#
# Managed Agents creates an environment per session: the create-session response carries
# `environment.id`, and tools only work while an exec-server is attached to that ID.
# The worker stores it as `bmaEnvironmentId` on the visitor's META item.
#
# Required environment:
#   ENVIRONMENT_ID    the session's environment ID
#   AWS_PROFILE       a profile whose identity may call bedrock-mantle:RegisterEnvironment and
#                     ConnectEnvironment (stack output ExecEnvRoleArn)
#   VK_TOOLS_URL      tools API base URL (stack output ToolsUrl), read by the MCP server
#   VK_TOOLS_SECRET   value of the ToolsSecret in Secrets Manager, read by the MCP server
# Optional: BMA_REGION (default us-east-1), BMA_ENDPOINT, BMA_SERVICE (default bedrock-mantle).
#
# Leave this process running while the session is in use. It mirrors the example bundle's
# scripts/bma/1.attach-exec-server.sh.
set -eu
: "${ENVIRONMENT_ID:?set ENVIRONMENT_ID}"
: "${AWS_PROFILE:?set AWS_PROFILE}"
: "${VK_TOOLS_URL:?set VK_TOOLS_URL}"
: "${VK_TOOLS_SECRET:?set VK_TOOLS_SECRET}"

BMA_REGION="${BMA_REGION:-us-east-1}"
BMA_ENDPOINT="${BMA_ENDPOINT:-https://bedrock-mantle.${BMA_REGION}.api.aws}"
BMA_SERVICE="${BMA_SERVICE:-bedrock-mantle}"

# Let Codex's AWS SDK resolve and refresh the profile itself.
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_SECURITY_TOKEN

exec codex exec-server \
  --remote "${BMA_ENDPOINT%/}/openai/v1" \
  --environment-id "$ENVIRONMENT_ID" \
  --remote-transport direct \
  --aws-sigv4 \
  --aws-profile "$AWS_PROFILE" \
  --aws-service "$BMA_SERVICE" \
  --aws-region "$BMA_REGION"
