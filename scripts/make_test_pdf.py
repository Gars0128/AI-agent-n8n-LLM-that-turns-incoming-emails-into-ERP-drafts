"""Write a minimal text PDF (no dependencies). Usage: python scripts/make_test_pdf.py <in.txt> <out.pdf>

shortcut: one page, Helvetica, Latin-1 only (Polish letters lose their accents); switch to a real PDF library for multi-page or messy layouts (M5).
"""
import pathlib
import sys
import unicodedata


def latin1(c: str) -> str:
    """Standard PDF fonts have no Polish letters: keep the base letter (ż -> z, ł -> l)."""
    return c if ord(c) < 256 else unicodedata.normalize("NFKD", {"ł": "l", "Ł": "L"}.get(c, c))[0]


def make_pdf(lines: list[str]) -> bytes:
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text = "BT /F1 11 Tf 14 TL 56 790 Td " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
    stream = "".join(map(latin1, text)).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    pathlib.Path(dst).write_bytes(make_pdf(pathlib.Path(src).read_text(encoding="utf-8").splitlines()))
    print("wrote", dst)
