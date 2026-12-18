"""Yes/no fields of a request, read strictly.

`request.data.get("save", False)` is true for the text "false", for "0" and for "no": every text that
is not empty counts as yes. A field that says no then acts as a yes. The readers here accept the
boolean true or false in a JSON body, and the text "true" or "false" (in any letter case) in a
form-encoded or multipart body, where a boolean cannot be sent. Anything else is refused.
"""
from typing import Optional, Tuple

from django.http import QueryDict

_FORM_BOOLEANS = {"true": True, "false": False}


def read_optional_boolean(request, field: str,
                          default: Optional[bool] = False) -> Tuple[Optional[bool], Optional[str]]:
    """The value of an optional yes/no field: (value, None), or (None, message) when it cannot be read.

    A field that is absent has the default; pass None as the default to tell "not sent" from "no".
    A field that is present must be true or false: null, "", "1", 0, "yes", "on", a list or a
    repeated field are refused. Look at the message first: a value of None alone can be the default.
    """
    error = f'"{field}" must be true or false.'
    data = request.data
    if isinstance(data, QueryDict):  # form-encoded or multipart
        values = data.getlist(field)
        if not values:
            return default, None
        if len(values) == 1 and isinstance(values[0], str):
            value = _FORM_BOOLEANS.get(values[0].lower())
            if value is not None:
                return value, None
        return None, error
    if not isinstance(data, dict) or field not in data:
        return default, None
    value = data[field]
    if isinstance(value, bool):
        return value, None
    return None, error
