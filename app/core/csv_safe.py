"""CSV formula-injection escaping — reusable, no domain imports."""


def escape_csv_cell(value: object) -> str:
    """Prefix dangerous spreadsheet formula characters."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
