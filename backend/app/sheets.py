"""Safe cells for CSV and XLSX exports (F18, F21). Page text, names and links in them come from untrusted websites."""

RISKY = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def safe_cell(value) -> str:
    """Text a spreadsheet program shows as text: a cell that could start a formula gets a leading apostrophe."""
    text = "" if value is None else "".join(c for c in str(value) if c in "\t\n" or ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF
                                            and ord(c) not in (0xFFFE, 0xFFFF))  # not allowed in an XLSX file
    risky = text.startswith(RISKY) or text.lstrip().startswith(RISKY)
    return ("'" + text if risky else text)[:32_000]  # Excel refuses cells over 32,767 characters
