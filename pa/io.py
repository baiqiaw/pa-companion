import json
from pathlib import Path


class Invalid(ValueError):
    pass


def field(obj, key, path="", kind=str):
    value = obj.get(key)
    if type(value) is not kind or (kind is str and not value.strip()):
        raise Invalid(f"{path}.{key}".lstrip("."))
    return value


def read_request(filename):
    request = json.loads(Path(filename).read_text(encoding="utf-8"))
    field(request, "version", kind=int)
    field(request, "domain")
    return request
