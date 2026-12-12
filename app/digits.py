"""Whole numbers from what people and files send (form fields, addresses, keys of stored answers, uploaded files).

`str.isdigit()` is also true for characters such as "²" or "١", where int() fails (an error 500) or reads a digit
of another script, and it takes digit strings of any length. `whole` takes ASCII digits only and at most `most` of
them; everything else gives `default`. No imports of the app: every module may use it."""


def whole(value, default=None, most=18):
    """The whole number written in `value` (a str of ASCII digits, at most `most` of them), else `default`."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= most:
        return int(value)
    return default


def is_whole(value, most=18):
    """Whether `value` is a str that `whole` reads as a number."""
    return whole(value, most=most) is not None
