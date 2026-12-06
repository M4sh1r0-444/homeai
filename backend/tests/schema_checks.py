"""Enable UUID and RFC3339 checks explicitly, independent of optional jsonschema extras."""
import re
from datetime import datetime

from jsonschema import FormatChecker

FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=(ValueError, TypeError))
def rfc3339(value):
    if not isinstance(value, str):
        return True
    if not re.fullmatch(r"\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d:\d\d)", value):
        return False
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00")).utcoffset() is not None
