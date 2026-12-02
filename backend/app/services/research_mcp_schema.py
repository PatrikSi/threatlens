"""A closed, bounded JSON-Schema subset for approved remote tool arguments.

This intentionally rejects references, patterns and combinatorial schema forms.
It is a client-side restriction, never a claim to implement arbitrary JSON Schema.
"""

import math

from app.services.ai_output_storage import validate_output_storage


class RemoteSchemaError(ValueError):
    pass


_COMMON = {
    "type",
    "title",
    "description",
    "default",
    "examples",
    "enum",
    "const",
    "$schema",
}
_KEYS = {
    "object": {
        "properties",
        "required",
        "additionalProperties",
        "minProperties",
        "maxProperties",
    },
    "array": {"items", "minItems", "maxItems"},
    "string": {"minLength", "maxLength"},
    "number": {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"},
    "integer": {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"},
    "boolean": set(),
    "null": set(),
}


def check_schema(schema, *, depth=0, root=True):
    if depth == 0:
        validate_output_storage(schema, max_bytes=8192)
    if not isinstance(schema, dict) or depth > 8:
        raise RemoteSchemaError(
            "Tool schemas must use bounded typed objects without recursive references."
        )
    kind = schema.get("type")
    if isinstance(kind, list):
        if (
            not kind
            or len(kind) > 3
            or any(not isinstance(entry, str) or entry not in _KEYS for entry in kind)
            or len(kind) != len(set(kind))
            or root
        ):
            raise RemoteSchemaError("Unsupported schema type union.")
        allowed = _COMMON | set().union(*(_KEYS[entry] for entry in kind))
        if set(schema) - allowed:
            raise RemoteSchemaError("Unsupported schema union keyword.")
        for entry in kind:
            child = {
                key: value
                for key, value in schema.items()
                if key in (_COMMON | _KEYS[entry])
            }
            check_schema({**child, "type": entry}, depth=depth + 1, root=False)
        return
    if (
        not isinstance(kind, str)
        or kind not in _KEYS
        or (root and kind != "object")
        or set(schema) - (_COMMON | _KEYS.get(kind, set()))
    ):
        raise RemoteSchemaError(
            "Unsupported schema keyword or type; references, patterns and combinatorial schemas are disabled."
        )
    if "enum" in schema and (
        not isinstance(schema["enum"], list)
        or not 1 <= len(schema["enum"]) <= 50
        or any(
            entry is not None and type(entry) not in (str, bool, int, float)
            for entry in schema["enum"]
        )
    ):
        raise RemoteSchemaError("Enums must contain 1–50 values.")
    if (
        "const" in schema
        and schema["const"] is not None
        and type(schema["const"]) not in (str, bool, int, float)
    ):
        raise RemoteSchemaError("Only primitive schema constants are supported.")
    if kind == "object":
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if (
            not isinstance(properties, dict)
            or len(properties) > 32
            or not isinstance(required, list)
            or len(required) > 32
            or any(
                not isinstance(key, str) or not 1 <= len(key) <= 128
                for key in properties
            )
            or any(
                not isinstance(key, str) or key not in properties for key in required
            )
            or schema.get("additionalProperties", False) is not False
        ):
            raise RemoteSchemaError(
                "Objects require at most 32 declared properties and no additional properties."
            )
        for child in properties.values():
            check_schema(child, depth=depth + 1, root=False)
    elif kind == "array":
        if "items" not in schema:
            raise RemoteSchemaError("Arrays require one typed item schema.")
        check_schema(schema["items"], depth=depth + 1, root=False)
    for key, maximum in (
        ("minLength", 4096),
        ("maxLength", 4096),
        ("minItems", 50),
        ("maxItems", 50),
        ("minProperties", 32),
        ("maxProperties", 32),
    ):
        if key in schema and (
            type(schema[key]) is not int or not 0 <= schema[key] <= maximum
        ):
            raise RemoteSchemaError(
                "Schema collection and string limits exceed the supported bounds."
            )
    for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        if key in schema and (
            type(schema[key]) not in (int, float)
            or (type(schema[key]) is float and not math.isfinite(schema[key]))
        ):
            raise RemoteSchemaError("Numeric bounds must be finite numbers.")


def validate_arguments(schema, value, *, depth=0):
    if depth == 0:
        check_schema(schema)
        validate_output_storage(value, max_bytes=8192)
    kind = schema["type"]
    if isinstance(kind, list):
        for entry in kind:
            try:
                validate_arguments({**schema, "type": entry}, value, depth=depth + 1)
                return
            except RemoteSchemaError:
                continue
        raise RemoteSchemaError("Argument does not match an allowed type.")
    valid = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "boolean": type(value) is bool,
        "integer": type(value) is int,
        "number": type(value) in (int, float),
        "null": value is None,
    }[kind]
    if not valid:
        raise RemoteSchemaError("Argument type does not match the approved schema.")
    if "enum" in schema and not any(
        type(value) is type(entry) and value == entry for entry in schema["enum"]
    ):
        raise RemoteSchemaError("Argument is outside the approved enum.")
    if "const" in schema and (
        type(value) is not type(schema["const"]) or value != schema["const"]
    ):
        raise RemoteSchemaError("Argument differs from the approved constant.")
    if kind == "object":
        properties = schema.get("properties", {})
        if set(value) - set(properties) or set(schema.get("required", [])) - set(value):
            raise RemoteSchemaError(
                "Arguments contain undeclared fields or omit required fields."
            )
        if (
            not schema.get("minProperties", 0)
            <= len(value)
            <= schema.get("maxProperties", 32)
        ):
            raise RemoteSchemaError("Object exceeds its approved size.")
        for key, child in value.items():
            validate_arguments(properties[key], child, depth=depth + 1)
    elif kind in {"array", "string"}:
        lower, upper, cap = (
            ("minItems", "maxItems", 50)
            if kind == "array"
            else ("minLength", "maxLength", 4096)
        )
        if not schema.get(lower, 0) <= len(value) <= schema.get(upper, cap):
            raise RemoteSchemaError("Argument exceeds its approved length.")
        if kind == "array":
            for entry in value:
                validate_arguments(schema["items"], entry, depth=depth + 1)
    elif kind in {"integer", "number"}:
        if (type(value) is float and not math.isfinite(value)) or any(
            key in schema and not predicate(value, schema[key])
            for key, predicate in (
                ("minimum", lambda a, b: a >= b),
                ("maximum", lambda a, b: a <= b),
                ("exclusiveMinimum", lambda a, b: a > b),
                ("exclusiveMaximum", lambda a, b: a < b),
            )
        ):
            raise RemoteSchemaError("Argument exceeds its approved numeric bounds.")
