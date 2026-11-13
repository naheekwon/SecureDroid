"""Parse the method descriptors used by the research feature CSVs."""

from dataclasses import dataclass
import re


PRIMITIVES = {
    "B": "byte", "C": "char", "D": "double", "F": "float",
    "I": "int", "J": "long", "S": "short", "Z": "boolean",
}
OBJECT_NAME = r"[^.;\[\]()\s/]+(?:/[^.;\[\]()\s/]+)*"
SIGNATURE = re.compile(
    rf"^L(?P<owner>{OBJECT_NAME});\.(?P<method><init>|<clinit>|[^.;:/<>\[\]()\s]+)"
    r":(?P<descriptor>\([^)]*\).+)$"
)


@dataclass(frozen=True)
class ApiSignature:
    raw: str
    owner: str
    method: str
    descriptor: str
    parameter_types: tuple[str, ...]
    return_type: str


def _read_type(text: str, offset: int, allow_void: bool = False) -> tuple[str, int]:
    start = offset
    while offset < len(text) and text[offset] == "[":
        offset += 1
    dimensions = offset - start
    if offset >= len(text):
        raise ValueError("Incomplete type descriptor")
    token = text[offset]
    if token == "L":
        end = text.find(";", offset)
        if end < 0 or not re.fullmatch(OBJECT_NAME, text[offset + 1:end]):
            raise ValueError("Invalid object descriptor")
        name = text[offset + 1:end].replace("/", ".")
        offset = end + 1
    elif token in PRIMITIVES:
        name = PRIMITIVES[token]
        offset += 1
    elif token == "V" and allow_void and dimensions == 0:
        name = "void"
        offset += 1
    else:
        raise ValueError(f"Invalid type descriptor at position {offset}")
    return name + "[]" * dimensions, offset


def parse_api_signature(raw: str) -> ApiSignature:
    """Preserve the exact owner and overload; never infer an inherited owner."""
    match = SIGNATURE.fullmatch(raw)
    if not match:
        raise ValueError("Expected Lowner;.method:(parameters)return descriptor")
    descriptor = match["descriptor"]
    close = descriptor.index(")")
    parameters = descriptor[1:close]
    types = []
    offset = 0
    while offset < len(parameters):
        name, offset = _read_type(parameters, offset)
        types.append(name)
    returns = descriptor[close + 1:]
    return_type, end = _read_type(returns, 0, allow_void=True)
    if end != len(returns):
        raise ValueError("Trailing data after return descriptor")
    if match["method"] == "<init>" and return_type != "void":
        raise ValueError("Constructor must return void")
    if match["method"] == "<clinit>" and descriptor != "()V":
        raise ValueError("Class initializer must have descriptor ()V")
    return ApiSignature(
        raw, match["owner"].replace("/", "."), match["method"],
        descriptor, tuple(types), return_type,
    )
