"""JSON and structured scoring shared by the two benchmark runners."""

import json
import math

MAX_FILE_BYTES = 2_000_000


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f"Invalid JSON value {value}")


def parse_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("JSON number must be finite")
    return value


def decode_json(data):
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"JSON exceeds the {MAX_FILE_BYTES:,}-byte limit")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys,
                      parse_constant=invalid_constant, parse_float=parse_float)


def parse_json(path):
    with path.open("rb") as handle:
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{path.name} exceeds the {MAX_FILE_BYTES:,}-byte limit")
    return decode_json(data)


def read_case_map(path):
    envelope = parse_json(path)
    if not isinstance(envelope, dict) or set(envelope) != {"cases"} or not isinstance(envelope["cases"], dict):
        raise ValueError(f"{path.name} must contain one object named cases")
    return envelope["cases"]


def dump(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def finite_number(value):
    return type(value) in (int, float) and -1e100 <= value <= 1e100


def rule_passes(value, rule):
    expected = rule["expected"]
    if expected is None:
        return value is None
    if isinstance(expected, list):
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            return False
        observed = set(value)
        required = set(expected)
        return len(observed) == len(value) and required <= observed <= required.union(rule.get("optional", []))
    if type(expected) in (int, float):
        if not finite_number(value):
            return False
        if "atol" in rule:
            return math.isclose(value, expected, rel_tol=0, abs_tol=rule["atol"])
        return type(value) is type(expected) and value == expected
    return isinstance(value, str) and value.strip() == expected


