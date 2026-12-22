"""MCP tool registry and a small argument validator.

The validator covers only the JSON Schema subset the tools use: an object with
`properties`, `required` and `additionalProperties: false`; strings with
minLength/maxLength/enum; integers (bool is not an integer) with
minimum/maximum; arrays of strings with maxItems; `default` fills missing keys.
"""
from collections.abc import Callable
from dataclasses import dataclass

from django.http import HttpRequest


class ToolError(Exception):
    """Its message is shown to the model as an isError tool result."""


@dataclass
class ToolOutput:
    text: str
    structured: dict | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[HttpRequest, dict], ToolOutput]
    scope: str | None
    rate: str
    rate_group: str
    read_only: bool = True


TOOLS: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    TOOLS[tool.name] = tool


def _invalid(name, text):
    return ToolError(f'Invalid parameter: {name} {text}')


def _is_integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check(name, spec, value):
    kind = spec.get('type')
    if kind == 'string':
        if not isinstance(value, str):
            raise _invalid(name, 'must be a string')
        if 'minLength' in spec and len(value) < spec['minLength']:
            raise _invalid(name, f"must be at least {spec['minLength']} characters")
        if 'maxLength' in spec and len(value) > spec['maxLength']:
            raise _invalid(name, f"must be at most {spec['maxLength']} characters")
        if 'enum' in spec and value not in spec['enum']:
            raise _invalid(name, 'must be one of ' + ', '.join(spec['enum']))
    elif kind == 'integer':
        if not _is_integer(value):
            raise _invalid(name, 'must be an integer')
        if 'minimum' in spec and value < spec['minimum']:
            raise _invalid(name, f"must be at least {spec['minimum']}")
        if 'maximum' in spec and value > spec['maximum']:
            raise _invalid(name, f"must be at most {spec['maximum']}")
    elif kind == 'array':
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise _invalid(name, 'must be a list of strings')
        if 'maxItems' in spec and len(value) > spec['maxItems']:
            raise _invalid(name, f"must have at most {spec['maxItems']} items")


def validate_args(schema: dict, args) -> dict:
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise _invalid('arguments', 'must be an object')
    properties = schema.get('properties', {})
    if schema.get('additionalProperties') is False:
        for key in args:
            if key not in properties:
                raise _invalid(str(key)[:50], 'is not allowed')
    for key in schema.get('required', ()):
        if key not in args:
            raise _invalid(key, 'is required')
    result = dict(args)
    for key, spec in properties.items():
        if key in result:
            _check(key, spec, result[key])
        elif 'default' in spec:
            result[key] = spec['default']
    return result
