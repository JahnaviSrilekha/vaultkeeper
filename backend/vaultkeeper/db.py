"""Single-table DynamoDB access.

Every arena session lives under the partition ``SESSION#<id>``; audit entries
under ``AUDIT#<id>``; global items (agent lock, daily counter) have their own keys.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

DAY = 86_400

_table = None


def table():
    """Return the DynamoDB table, created lazily so tests can replace it."""
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def use_table(fake) -> None:
    """Swap in another table object (used by the tests)."""
    global _table
    _table = fake


def ttl_in(seconds: int) -> int:
    return int(time.time()) + seconds


def session_pk(session_id: str) -> str:
    return f"SESSION#{session_id}"


def is_condition_failure(error: Exception) -> bool:
    return (
        isinstance(error, ClientError)
        and error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"
    )


def conditional(operation, *args, **kwargs) -> bool:
    """Run a conditional write. Returns False if its condition failed, True if it was applied."""
    try:
        operation(*args, **kwargs)
    except ClientError as exc:
        if is_condition_failure(exc):
            return False
        raise
    return True


def get(pk: str, sk: str) -> dict[str, Any] | None:
    return table().get_item(Key={"pk": pk, "sk": sk}).get("Item")


def put(item: dict[str, Any], condition: str | None = None, names=None, values=None) -> None:
    kwargs: dict[str, Any] = {"Item": item}
    if condition:
        kwargs["ConditionExpression"] = condition
    if names:
        kwargs["ExpressionAttributeNames"] = names
    if values:
        kwargs["ExpressionAttributeValues"] = values
    table().put_item(**kwargs)


def delete(pk: str, sk: str, condition: str | None = None, values=None) -> None:
    kwargs: dict[str, Any] = {"Key": {"pk": pk, "sk": sk}}
    if condition:
        kwargs["ConditionExpression"] = condition
    if values:
        kwargs["ExpressionAttributeValues"] = values
    table().delete_item(**kwargs)


def set_fields(
    pk: str,
    sk: str,
    fields: dict[str, Any],
    condition: str | None = None,
    condition_values: dict[str, Any] | None = None,
) -> None:
    """``SET`` plain attributes. Field names are aliased, so reserved words are safe.

    In ``condition`` refer to the n-th field as ``#f<n>``.
    """
    names = {f"#f{i}": name for i, name in enumerate(fields)}
    values = {f":v{i}": value for i, value in enumerate(fields.values())}
    values.update(condition_values or {})
    kwargs: dict[str, Any] = {
        "Key": {"pk": pk, "sk": sk},
        "UpdateExpression": "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(fields))),
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": values,
    }
    if condition:
        kwargs["ConditionExpression"] = condition
    table().update_item(**kwargs)


def update(**kwargs) -> None:
    table().update_item(**kwargs)


def iter_items(pk: str, sk_prefix: str | None = None, *, newest_first: bool = False) -> Iterator[dict]:
    """Yield every item in a partition, page by page."""
    condition = Key("pk").eq(pk)
    if sk_prefix:
        condition &= Key("sk").begins_with(sk_prefix)
    kwargs: dict[str, Any] = {"KeyConditionExpression": condition, "ScanIndexForward": not newest_first}
    while True:
        page = table().query(**kwargs)
        yield from page.get("Items", [])
        if "LastEvaluatedKey" not in page:
            return
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def query(pk: str, sk_prefix: str | None = None, *, limit: int | None = None, newest_first: bool = False) -> list[dict]:
    items = []
    for item in iter_items(pk, sk_prefix, newest_first=newest_first):
        items.append(item)
        if limit and len(items) >= limit:
            break
    return items
