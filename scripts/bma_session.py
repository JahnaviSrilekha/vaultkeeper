#!/usr/bin/env python3
"""Create, inspect or delete the shared Managed Agents session the whole demo uses.

Run it with an AWS identity that may call the Managed Agents session APIs and pass the session role
(the stack's worker deliberately cannot create sessions).

    python scripts/bma_session.py create --table <TableName> --session-role-arn <SessionRoleArn>
    python scripts/bma_session.py status --table <TableName>
    python scripts/bma_session.py delete --table <TableName>      # also use this to rotate: delete, then create

``create`` prints the environment ID and the command that attaches the exec-server to it. Leave that
running: the agent's tools only work while it is attached.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))


def _account_id() -> str:
    import boto3

    return boto3.client("sts").get_caller_identity()["Account"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("create", "status", "delete"))
    parser.add_argument("--table", required=True, help="DynamoDB table name (stack output / resource TableName)")
    parser.add_argument("--session-role-arn", help="role Managed Agents assumes (stack output SessionRoleArn)")
    parser.add_argument("--model", default=os.environ.get("BMA_MODEL", "openai.gpt-5.6-luna"))
    parser.add_argument("--region", default=os.environ.get("BMA_REGION", "us-east-1"))
    args = parser.parse_args()

    os.environ.update(TABLE_NAME=args.table, BMA_MODEL=args.model, BMA_REGION=args.region)
    os.environ.setdefault("AWS_DEFAULT_REGION", args.region)
    os.environ["BMA_ACCOUNT_ID"] = _account_id()

    from vaultkeeper import agent_session, bma

    current = agent_session.get()

    if args.command == "status":
        if current is None:
            print("No shared session. Run: create")
            return 1
        status = bma.get_session(current.id).get("status")
        print(f"session {current.id}\nenvironment {current.environment_id}\nstatus {status}")
        return 0

    if args.command == "delete":
        if current is None:
            print("Nothing to delete.")
            return 0
        bma.delete_session(current.id)
        agent_session.clear()
        print(f"Deleted session {current.id}. Stop its exec-server too.")
        return 0

    if current is not None:
        print(f"A shared session already exists ({current.id}). Delete it first to rotate.", file=sys.stderr)
        return 1
    if not args.session_role_arn:
        parser.error("create needs --session-role-arn")
    os.environ["BMA_SESSION_ROLE_ARN"] = args.session_role_arn
    session = bma.create_session()
    agent_session.save(session)
    print(f"Created session {session.id}\nEnvironment ID: {session.environment_id}\n")
    print("Attach the exec-server now and leave it running (see README, step 5):\n")
    print(f"  ENVIRONMENT_ID={session.environment_id} AWS_PROFILE=<exec-env profile> exec-env/start.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
