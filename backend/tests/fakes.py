"""In-memory stand-ins for DynamoDB, KMS, Lambda and Secrets Manager, used by the tests."""

from __future__ import annotations

import copy
import re

from boto3.dynamodb.conditions import ConditionExpressionBuilder
from botocore.exceptions import ClientError
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils


def _cond_failure(op: str) -> ClientError:
    return ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "failed"}}, op)


def _evaluate(expr: str, names: dict, values: dict, item: dict | None) -> bool:
    def val(token: str):
        token = token.strip()
        if token.startswith(":"):
            return values[token]
        return (item or {}).get(names.get(token, token))

    for part in re.split(r"\s+OR\s+", expr):
        part = part.strip()
        if m := re.fullmatch(r"attribute_not_exists\((\S+)\)", part):
            if item is None or val(m.group(1)) is None:
                return True
            continue
        m = re.fullmatch(r"(\S+)\s*(<>|<|=)\s*(\S+)", part)
        if not m:
            raise NotImplementedError(part)
        a, op, b = val(m.group(1)), m.group(2), val(m.group(3))
        if (op == "<" and a is not None and a < b) or (op == "=" and a == b) or (op == "<>" and a != b):
            return True
    return False


class FakeTable:
    def __init__(self):
        self.items: dict[tuple, dict] = {}

    def _check(self, kwargs, current, op):
        expr = kwargs.get("ConditionExpression")
        if expr and not _evaluate(
            expr, kwargs.get("ExpressionAttributeNames", {}), kwargs.get("ExpressionAttributeValues", {}), current
        ):
            raise _cond_failure(op)

    def get_item(self, Key):
        item = self.items.get((Key["pk"], Key["sk"]))
        return {"Item": copy.deepcopy(item)} if item else {}

    def put_item(self, Item, **kwargs):
        key = (Item["pk"], Item["sk"])
        self._check(kwargs, self.items.get(key), "PutItem")
        self.items[key] = copy.deepcopy(Item)

    def delete_item(self, Key, **kwargs):
        key = (Key["pk"], Key["sk"])
        self._check(kwargs, self.items.get(key), "DeleteItem")
        self.items.pop(key, None)

    def update_item(self, Key, UpdateExpression, **kwargs):
        key = (Key["pk"], Key["sk"])
        current = self.items.get(key)
        self._check(kwargs, current, "UpdateItem")
        item = copy.deepcopy(current) if current else dict(Key)
        names = kwargs.get("ExpressionAttributeNames", {})
        values = kwargs.get("ExpressionAttributeValues", {})
        if m := re.search(r"ADD (\S+) (:\S+)", UpdateExpression):
            attr = names.get(m.group(1), m.group(1))
            item[attr] = item.get(attr, 0) + values[m.group(2)]
        if m := re.search(r"SET (.+)$", UpdateExpression):
            for pair in m.group(1).split(","):
                left, right = (s.strip() for s in pair.split("="))
                item[names.get(left, left)] = values[right]
        self.items[key] = item

    def query(self, KeyConditionExpression, ScanIndexForward=True, **kwargs):
        built = ConditionExpressionBuilder().build_expression(KeyConditionExpression, is_key_condition=True)
        names, values = built.attribute_name_placeholders, built.attribute_value_placeholders
        pk = sk_prefix = None
        for name_ph, value_ph in re.findall(r"(#\w+) = (:\w+)", built.condition_expression):
            if names[name_ph] == "pk":
                pk = values[value_ph]
        if m := re.search(r"begins_with\((#\w+), (:\w+)\)", built.condition_expression):
            sk_prefix = values[m.group(2)]
        found = [
            copy.deepcopy(i)
            for (p, s), i in self.items.items()
            if p == pk and (sk_prefix is None or s.startswith(sk_prefix))
        ]
        found.sort(key=lambda i: i["sk"], reverse=not ScanIndexForward)
        return {"Items": found}


class FakeKMS:
    def __init__(self):
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    def sign(self, KeyId, Message, MessageType, SigningAlgorithm):
        assert MessageType == "DIGEST"
        return {"Signature": self.private_key.sign(Message, ec.ECDSA(utils.Prehashed(hashes.SHA256())))}

    def get_public_key(self, KeyId):
        der = self.private_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        return {"PublicKey": der}


class FakeLambda:
    def __init__(self):
        self.invocations = []

    def invoke(self, **kwargs):
        self.invocations.append(kwargs)
        return {"StatusCode": 202}
