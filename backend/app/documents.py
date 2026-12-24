"""Shared by the documents THADAM writes (draft notice F14, complaint report F30): fonts, sizes, watermark, DOCX -> PDF.

Runs in the doc-worker only: that container is on the internal network alone, so a document can never fetch anything.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
from importlib.metadata import version

LATIN, TAMIL = "Noto Sans", "Noto Sans Tamil"
MAX_PDF = 50 * 1024 * 1024


class ConvertError(Exception):
    pass


class ConvertTimeout(ConvertError):
    """Stopped at the time limit."""


def watermark(text: str, width: int, height: int, fill: str = "#ebebeb", shape: int = 1) -> str:
    """Word's own watermark shape: diagonal, behind the text, centred on the page. Append it to a header paragraph."""
    return (
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml" '
        'xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w10="urn:schemas-microsoft-com:office:word"><w:rPr>'
        '<w:noProof/></w:rPr><w:pict><v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" adj="10800" '
        'path="m@7,l@8,m@5,21600l@6,21600e"><v:formulas><v:f eqn="sum #0 0 10800"/><v:f eqn="prod #0 2 1"/>'
        '<v:f eqn="sum 21600 0 @1"/><v:f eqn="sum 0 0 @2"/><v:f eqn="sum 21600 0 @3"/><v:f eqn="if @0 @3 0"/>'
        '<v:f eqn="if @0 21600 @1"/><v:f eqn="if @0 0 @2"/><v:f eqn="if @0 @4 21600"/><v:f eqn="mid @5 @6"/>'
        '<v:f eqn="mid @8 @5"/><v:f eqn="mid @7 @8"/><v:f eqn="mid @6 @7"/><v:f eqn="sum @6 0 @5"/></v:formulas>'
        '<v:path textpathok="t" o:connecttype="custom" o:connectlocs="@9,0;@10,10800;@11,21600;@12,10800" '
        'o:connectangles="270,180,90,0"/><v:textpath on="t" fitshape="t"/></v:shapetype>'
        f'<v:shape id="PowerPlusWaterMarkObject{shape}" o:spid="_x0000_s{2048 + shape}" type="#_x0000_t136" '
        f'style="position:absolute;margin-left:0;margin-top:0;width:{width}pt;height:{height}pt;rotation:315;z-index:-251658752;'
        'mso-position-horizontal:center;mso-position-horizontal-relative:margin;mso-position-vertical:center;'
        f'mso-position-vertical-relative:margin" o:allowincell="f" fillcolor="{fill}" stroked="f">'
        f'<v:textpath style="font-family:&quot;Noto Sans&quot;;font-size:1pt" string="{text}"/>'
        '<w10:wrap anchorx="margin" anchory="margin"/></v:shape></w:pict></w:r>')


def set_fonts(doc, names) -> None:
    """Noto Sans for Latin, Noto Sans Tamil for Tamil, set on the styles so that every run follows."""
    from docx.oxml.ns import qn

    for name in names:
        rpr = doc.styles[name].element.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.insert(0, fonts)
        for key in list(fonts.attrib):
            del fonts.attrib[key]
        for key, font in (("ascii", LATIN), ("hAnsi", LATIN), ("eastAsia", LATIN), ("cs", TAMIL)):
            fonts.set(qn(f"w:{key}"), font)


def set_size(doc, name: str, pt: float, bold: bool | None = None) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    s = doc.styles[name]
    s.font.size = Pt(pt)
    rpr = s.element.get_or_add_rPr()
    for el in rpr.findall(qn("w:szCs")):
        rpr.remove(el)
    rpr.append(rpr.makeelement(qn("w:szCs"), {qn("w:val"): str(int(pt * 2))}))
    if bold is not None:
        s.font.bold = s.font.cs_bold = bold


def small(run, pt: float) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.size = Pt(pt)                       # Latin
    rpr = run._r.get_or_add_rPr()                # Tamil has its own size mark
    rpr.append(rpr.makeelement(qn("w:szCs"), {qn("w:val"): str(int(pt * 2))}))


def to_pdf(docx: bytes, soffice: str = "soffice", seconds: float = 120, options: dict | None = None) -> bytes:
    """Convert in a private folder with its own LibreOffice profile. After `seconds` the whole process group is killed (soffice is
    only a small script that starts the real program)."""
    target = "pdf:writer_pdf_Export"
    if options:
        target += ":" + json.dumps({k: {"type": "boolean" if isinstance(v, bool) else "long", "value": str(v).lower()} for k, v in options.items()})
    with tempfile.TemporaryDirectory(prefix="thadam_doc_", ignore_cleanup_errors=True) as tmp:
        src = os.path.join(tmp, "document.docx")
        with open(src, "wb") as f:
            f.write(docx)
        env = {"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
        try:
            p = subprocess.Popen([soffice, "--headless", "--norestore", "--nologo", "--nolockcheck",
                                  f"-env:UserInstallation=file://{tmp}/profile", "--convert-to", target, "--outdir", tmp, src],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        except FileNotFoundError:
            raise ConvertError("LibreOffice is not installed in this container") from None
        try:
            code = p.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            raise ConvertTimeout(f"PDF conversion took more than {seconds:g} s") from None
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)   # nothing may be left running, also after a normal end
            except ProcessLookupError:
                pass
            p.wait()
        out = os.path.join(tmp, "document.pdf")
        if code != 0 or not os.path.isfile(out):
            raise ConvertError(f"PDF conversion failed (code {code})")
        with open(out, "rb") as f:
            data = f.read(MAX_PDF + 1)
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF:
        raise ConvertError("PDF conversion gave no usable file")
    return data


def tool_versions(soffice: str = "soffice") -> dict:
    try:
        lo = subprocess.run([soffice, "--version"], capture_output=True, text=True, timeout=60, check=False,
                            env={"HOME": tempfile.gettempdir(), "PATH": os.environ.get("PATH", "/usr/bin:/bin")})
        office = lo.stdout.strip()[:100] or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        office = "unknown"
    return {"python-docx": version("python-docx"), "libreoffice": office}
