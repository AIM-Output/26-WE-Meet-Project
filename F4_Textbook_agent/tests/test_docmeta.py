"""쪽수·텍스트 유무 읽기 (F4-S02 '13쪽' · F4-R06 'OCR 필요')."""
import zlib

import pytest

from textbook import docmeta

from conftest import make_docx, make_pdf, make_pptx


def test_pdf_pages(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(make_pdf(13))
    m = docmeta.read(p)
    assert m["pages"] == 13
    assert m["textState"] == "text"
    assert not m["locked"]


def test_pdf_without_font_is_scan(tmp_path):
    """글꼴이 하나도 없으면 이미지만 있는 PDF — 요약을 만들어도 빈 내용이 된다 (F4-R06)."""
    p = tmp_path / "scan.pdf"
    p.write_bytes(make_pdf(4, with_font=False))
    m = docmeta.read(p)
    assert m["pages"] == 4
    assert m["textState"] == "none"


def test_pdf_encrypted(tmp_path):
    p = tmp_path / "lock.pdf"
    p.write_bytes(make_pdf(3).replace(b"trailer <<", b"trailer << /Encrypt 9 0 R"))
    m = docmeta.read(p)
    assert m["locked"] and m["pages"] is None


def test_pdf_pages_inside_object_stream(tmp_path):
    """압축 xref 를 쓰는 PDF 는 페이지 객체가 스트림 안에 있다 (2026-09-30 실측: 강의자료 3건이 그랬다)."""
    inner = b"<< /Type /Page >> " * 20 + b"/Type /Font /BaseFont /Malgun"
    blob = zlib.compress(inner)
    data = (b"%PDF-1.7\n1 0 obj << /Type /ObjStm /N 20 /Filter /FlateDecode >>\nstream\n"
            + blob + b"\nendstream endobj\ntrailer << /Root 1 0 R >>\n%%EOF")
    p = tmp_path / "objstm.pdf"
    p.write_bytes(data)
    m = docmeta.read(p)
    assert m["pages"] == 20
    assert m["textState"] == "text"


def test_pdf_count_fallback(tmp_path):
    """페이지 객체를 못 찾으면 페이지 트리의 /Count 를 쓴다."""
    data = b"%PDF-1.4\n2 0 obj << /Type /Pages /Count 42 >> endobj\ntrailer << >>\n%%EOF"
    p = tmp_path / "count.pdf"
    p.write_bytes(data)
    assert docmeta.read(p)["pages"] == 42


def test_not_a_pdf(tmp_path):
    p = tmp_path / "x.pdf"
    p.write_bytes(b"not a pdf at all")
    m = docmeta.read(p)
    assert m["pages"] is None and m["error"]


def test_pptx_slides_and_docx_pages(tmp_path):
    a, b = tmp_path / "a.pptx", tmp_path / "b.docx"
    a.write_bytes(make_pptx(9))
    b.write_bytes(make_docx(7))
    assert docmeta.read(a)["pages"] == 9
    assert docmeta.read(b)["pages"] == 7


def test_docx_without_words_is_empty(tmp_path):
    p = tmp_path / "empty.docx"
    p.write_bytes(make_docx(1, words=0))
    assert docmeta.read(p)["textState"] == "none"


def test_unknown_ext_is_quiet(tmp_path):
    p = tmp_path / "a.hwp"
    p.write_bytes(b"HWP Document File")
    m = docmeta.read(p)
    assert m["pages"] is None and m["textState"] == "unknown" and not m["error"]


def test_missing_file(tmp_path):
    m = docmeta.read(tmp_path / "없는파일.pdf")
    assert m["error"] and m["pages"] is None


def test_hash_changes_with_content(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(make_pdf(2))
    first = docmeta.file_hash(p)
    p.write_bytes(make_pdf(3))
    assert docmeta.file_hash(p) != first


# ---------------------------------------------------------------- 고쳐서 다시 저장한 PDF (2026-12-31)
# 메모를 적거나 쪽을 지우고 저장하면 바뀐 객체만 파일 뒤에 덧붙이고, 같은 번호의 예전 객체는 그대로 둔다.

END = b"\nstartxref\n0\n%%EOF\n"


def page(n: int) -> bytes:
    return b"<< /Type /Page /Parent 2 0 R /Annots [99 0 R] /Resources << /Font << /F1 8 0 R >> >> >>"


def tree(count: int) -> bytes:
    """페이지 트리의 뿌리 — /Count 앞에 다른 사전이 먼저 올 수도 있다."""
    return b"<< /Resources << /ProcSet [/PDF] >> /Kids [3 0 R 4 0 R] /Type /Pages /Count %d >>" % count


def raw(objects: dict[int, bytes]) -> bytes:
    return b"".join(b"%d 0 obj\n%s\nendobj\n" % (n, body) for n, body in objects.items())


def packed(objects: dict[int, bytes]) -> bytes:
    """객체 스트림 하나 — 압축해 넣은 객체들 (LaTeX · 최근 PDF). 앞에는 '번호 자리' 짝이 있다."""
    pairs, body = [], b""
    for n, obj in objects.items():
        pairs.append(b"%d %d" % (n, len(body)))
        body += obj + b"\n"
    head = b" ".join(pairs) + b"\n"
    return (b"90 0 obj\n<< /Type /ObjStm /N %d /First %d /Filter /FlateDecode >>\nstream\n" % (len(objects), len(head))
            + zlib.compress(head + body) + b"\nendstream\nendobj\n")


PAGES = {n: page(n) for n in range(3, 23)}                       # 20쪽


@pytest.mark.parametrize("first", [raw, packed])
@pytest.mark.parametrize("again", [raw, packed])
def test_saved_again_with_notes_keeps_the_page_count(first, again):
    """예전에는 페이지 객체를 모두 세어, 20쪽짜리에 메모를 적으면 40쪽이 되거나(그대로 덧붙임) 메모한 쪽만 센 3쪽이 됐다."""
    pdf = b"%PDF-1.5\n" + first({**PAGES, 2: tree(20)}) + END
    assert docmeta.pdf(pdf)["pages"] == 20
    for noted in (PAGES, {n: PAGES[n] for n in (3, 7, 12)}):
        assert docmeta.pdf(pdf + again(noted) + END)["pages"] == 20


@pytest.mark.parametrize("first", [raw, packed])
@pytest.mark.parametrize("again", [raw, packed])
def test_pages_removed_in_a_later_save(first, again):
    pdf = b"%PDF-1.5\n" + first({**PAGES, 2: tree(20)}) + END + again({2: tree(18)}) + END
    assert docmeta.pdf(pdf)["pages"] == 18


def test_branches_of_the_page_tree_are_not_the_total():
    """쪽이 많으면 페이지 트리가 여러 단이다 — 가지의 /Count 가 아니라 뿌리의 것을 쓴다."""
    branch = b"<< /Type /Pages /Parent 2 0 R /Count 10 /Kids [3 0 R] >>"
    objects = {**PAGES, 2: tree(20), 40: branch, 41: branch}
    assert docmeta.pdf(b"%PDF-1.5\n" + raw(objects) + END)["pages"] == 20
    assert docmeta.pdf(b"%PDF-1.5\n" + packed(objects) + END)["pages"] == 20


def test_count_kept_in_another_object_is_not_a_number():
    """'/Count 12 0 R' 은 12번 객체에 적어 두었다는 뜻이다 — 이때는 페이지 객체를 센다."""
    node = b"<< /Type /Pages /Count 12 0 R /Kids [3 0 R] >>"
    assert docmeta.pdf(b"%PDF-1.4\n" + raw({2: node, 3: page(3), 4: page(4)}) + END)["pages"] == 2
