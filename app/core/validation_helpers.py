"""Shared helpers used by core (FakeLLM) without importing the invoices domain."""

GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_checksum(gstin14: str) -> str:
    factor = 1
    total = 0
    for char in gstin14.upper():
        code_point = GSTIN_CHARS.index(char)
        product = code_point * factor
        factor = 2 if factor == 1 else 1
        total += product // len(GSTIN_CHARS) + product % len(GSTIN_CHARS)
    check_code = (len(GSTIN_CHARS) - (total % len(GSTIN_CHARS))) % len(GSTIN_CHARS)
    return GSTIN_CHARS[check_code]


def generate_valid_gstin(
    state_code: str = "29",
    pan: str = "AABCU9603R",
    entity: str = "1",
) -> str:
    body = f"{state_code}{pan}{entity}Z"
    return body + gstin_checksum(body)
