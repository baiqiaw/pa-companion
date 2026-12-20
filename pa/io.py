import json
import math
import os
import stat
from pathlib import Path


class Invalid(ValueError):
    """Only use static diagnostics and schema paths, never input values."""


def summary_lines(lines):
    return "\n".join("".join(c if c.isprintable() else " " for c in line) for line in lines)


def field(obj, key, path="", kind=str):
    if not isinstance(obj, dict):
        raise Invalid(f"{path} 应为对象")
    value = obj.get(key)
    if type(value) is not kind or (kind is str and not value.strip()):
        raise Invalid(f"缺少字段或格式错误：{path + '.' if path else ''}{key}")
    return value


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Invalid("JSON 字段重复")
    for key in obj:
        key.encode("utf-8")
    return obj


def parse_json(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def _validate_tree(value, domain, project):
    if isinstance(value, dict):
        if value.get("domain", domain) != domain:
            raise Invalid("输入包含其他域的记录")
        if project is not None and value.get("project", project) != project:
            raise Invalid("输入包含其他项目的记录")
        value = value.values()
    elif isinstance(value, str):
        value.encode("utf-8")
        return
    elif isinstance(value, float) and not math.isfinite(value):
        raise Invalid("JSON 数字不是有限值")
    elif not isinstance(value, list):
        return
    for child in value:
        _validate_tree(child, domain, project)


def _local_path(filename, root):
    path = Path(filename)
    if path.anchor:
        if not path.is_relative_to(root):
            raise Invalid("输入路径越界")
        path = path.relative_to(root)
    current = root
    for name in path.parts:
        if name == ".." or (os.name == "nt" and (":" in name or name.endswith((" ", ".")))):
            raise Invalid("输入路径越界")
        current /= name
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise Invalid("输入路径包含链接或重解析点")
    return current


def external_directory(directory, repository):
    """Validate every component before resolving e.g. Windows short names."""
    if not directory.is_absolute() or directory.drive.startswith("\\\\"):
        raise Invalid("需要本机绝对路径")
    path = _local_path(directory, Path(directory.anchor))
    if not path.is_dir() or path.resolve(strict=True).is_relative_to(repository):
        raise Invalid("需要仓外目录")
    return path


def local_file(filename, *, root=None):
    current = _local_path(filename, Path.cwd() if root is None else root)
    info = current.lstat()
    if not stat.S_ISREG(info.st_mode) or (root is not None and info.st_nlink > 1):
        raise Invalid("需要普通文件")
    return current


def validate_snapshot(request, *, allowed_domain=None):
    if not isinstance(request, dict) or field(request, "version", kind=int) != 1:
        raise Invalid("请求格式或 version 不受支持")
    domain = field(request, "domain")
    if domain not in ("personal", "company"):
        raise Invalid("domain 不受支持")
    if allowed_domain is not None and domain != allowed_domain:
        raise Invalid("请求超出授权域")
    _validate_tree(request, domain, request.get("project"))
    return request


def read_request(filename, *, root=None, allowed_domain=None):
    try:
        raw = local_file(filename, root=root).read_text(encoding="utf-8")
        request = parse_json(raw)
        return validate_snapshot(request, allowed_domain=allowed_domain)
    except Invalid:
        raise
    except json.JSONDecodeError as exc:
        raise Invalid(f"JSON 解析失败，行 {exc.lineno} 列 {exc.colno}") from None
    except (OSError, UnicodeError):
        raise Invalid("无法读取 UTF-8 输入文件") from None
    except (ValueError, RecursionError):
        raise Invalid("JSON 数字或嵌套深度超限") from None
