"""Reading an uploaded NCRP file (CSV or XLSX) into a header and rows of text (F05).

The file is untrusted. Checks here: type from the bytes (not the name), UTF-8 for CSV, unpacked size of an
XLSX (zip bomb), header present, no blank or repeated header. Values come back as text exactly as written;
formulas come back as their formula text (starting "="), so intake can quarantine them.
XML attacks: openpyxl parses with Python's expat, which since expat 2.4.1 refuses entity-expansion bombs
(Python 3.12 ships a newer expat) and never loads external entities.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass

from app.config import Settings


class FileProblem(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class Table:
    header: list[str]
    rows: Iterator[list[str]]


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, dt.datetime):
        return value.strftime("%d-%m-%Y %H:%M:%S")
    if isinstance(value, dt.date):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _check_header(raw: list) -> list[str]:
    header = [_text(h).strip() for h in raw]
    while header and header[-1] == "":
        header.pop()  # trailing empty cells after the last column
    if not header:
        raise FileProblem("empty")
    if any(h == "" for h in header):
        raise FileProblem("header_blank")
    folded = [h.casefold() for h in header]
    if len(set(folded)) != len(folded):
        raise FileProblem("header_duplicate")
    return header


def _xlsx(data: bytes, settings: Settings) -> Table:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        unpacked = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        raise FileProblem("file_type") from None
    if unpacked > settings.upload_max_unpacked_bytes:
        raise FileProblem("unpacked_too_large")
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        first = next(it, None)
    except FileProblem:
        raise
    except Exception:  # not a workbook openpyxl can read
        raise FileProblem("file_type") from None
    if first is None:
        raise FileProblem("empty")
    header = _check_header(list(first))

    def rows():
        for r in it:
            values = [_text(v) for v in r]
            if any(v.strip() for v in values):
                yield values

    return Table(header, rows())


def _csv(data: bytes) -> Table:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        head = data[:1024]
        if b"\x00" in head or head.startswith((b"\x89PNG", b"%PDF", b"\xff\xd8\xff", b"GIF8", b"\xd0\xcf\x11\xe0")):
            raise FileProblem("file_type") from None
        raise FileProblem("encoding") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        first = next(reader, None)
    except csv.Error:
        raise FileProblem("csv_malformed") from None
    if first is None:
        raise FileProblem("empty")
    header = _check_header(first)

    def rows():
        try:
            for r in reader:
                if any(v.strip() for v in r):
                    yield r
        except csv.Error:
            raise FileProblem("csv_malformed") from None

    return Table(header, rows())


def read_table(data: bytes, settings: Settings) -> Table:
    if not data:
        raise FileProblem("empty")
    if data.startswith(b"PK\x03\x04"):
        return _xlsx(data, settings)
    if data.startswith(b"\xd0\xcf\x11\xe0"):  # old binary .xls: not supported, ask for XLSX or CSV
        raise FileProblem("file_type")
    return _csv(data)
