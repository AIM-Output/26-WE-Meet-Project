"""화면이 받는 모양 — 과목 요약 · 자료 한 줄 · 직접 추가 · 삭제 · 파일 열기 (F4-S01·S02·S05 · R02·R08)."""
from datetime import datetime
from pathlib import Path

import pytest

from textbook import catalog, config as C, service, store

from conftest import COURSES, make_pdf


OCT = datetime(2026, 10, 5, 9, 0)          # 2학기 중 — 타일 숫자는 지금 학기 것만 센다


def courses_getter():
    return [{"id": c["id"], "name": c["name"], "short": c["name"].split("[")[0], "code": "", "section": "",
             "color": "#4f46e5"} for c in COURSES]


def _scan(db):
    return catalog.scan(db)


# ---------------------------------------------------------------- 목록

def test_overview_groups_by_course(db):
    _scan(db)
    o = service.overview(db, courses_getter)
    assert [c["id"] for c in o["courses"]] == ["100", "200"]
    os_course = o["courses"][0]
    assert os_course["files"] == 3 and os_course["byKind"] == {"lecture": 1, "board": 1, "assignment": 1, "upload": 0}
    assert os_course["pages"] == 18 + 7 + 4
    assert os_course["color"] == "#4f46e5"                      # 색은 e클래스 과목 목록(F6)에서 받는다
    assert o["totals"]["files"] == 4 and o["totals"]["courses"] == 2
    assert "analysis" not in o                                  # 요약·문제·질문은 2026-11-28 폐기 — 자리도 없다
    assert os_course["lastUploadedAt"] == "2026-09-15T10:05:00"  # 이 과목에 가장 최근 올라온 자료 (게시글 작성일)


def test_overview_filters(db):
    _scan(db)
    assert len(service.overview(db, courses_getter, course="200")["materials"]) == 1
    assert len(service.overview(db, courses_getter, kind="board")["materials"]) == 1
    assert len(service.overview(db, courses_getter, q="week")["materials"]) == 1
    assert service.overview(db, courses_getter, course="200")["courses"][0]["files"] == 3   # 요약은 전부 그대로


def test_view_fields(db):
    _scan(db)
    row = store.row(db, catalog.material_id("/k1"))
    v = service.view(row)
    assert v["id"].startswith("mt:")
    assert (v["source"], v["kind"], v["kindLabel"]) == ("eclass", "lecture", "강의자료")
    assert v["pages"] == 18 and v["state"] == "ok" and v["stateLabel"] == "" and v["note"] == ""
    assert v["viewable"] and not v["canDelete"]                   # e클래스 수집분은 삭제 잠금 (9-3)
    assert v["fileUrl"] == f"/api/materials/{v['id']}/file"
    assert v["downloadUrl"].endswith("?download=1")
    # 분석(RAG) 자리와 '주차(추정)'는 화면 모양에서 빠졌다 (2026-11-28)
    assert not {"indexable", "week", "weekGuess"} & set(v)


def test_view_time_info(db):
    """자료 줄의 시간 정보 — e클래스에 올라온 시각, 모르면 근거를 밝힌 대신값 (F4-R50)."""
    _scan(db)
    v = {k: service.view(store.row(db, catalog.material_id(k))) for k in ("/k1", "/k2", "/k3")}
    # 파일의 올린 시각(Last-Modified)
    assert (v["/k1"]["uploadedAt"], v["/k1"]["uploadedFrom"]) == ("2026-09-01T16:26:04", "file")
    assert (v["/k1"]["timeAt"], v["/k1"]["timeBasis"]) == ("2026-09-01T16:26:04", "uploaded")
    # 게시판 첨부는 글 작성일
    assert (v["/k2"]["uploadedAt"], v["/k2"]["uploadedFrom"]) == ("2026-09-15T10:05:00", "post")
    assert v["/k2"]["timeBasis"] == "uploaded"
    # 올라온 시각을 모르면 받은 시각 — 화면이 '받음'이라고 밝힌다
    assert v["/k3"]["uploadedAt"] is None and v["/k3"]["uploadedFrom"] is None
    assert (v["/k3"]["timeAt"], v["/k3"]["timeBasis"]) == ("2026-09-13T00:24:26", "collected")


def test_upload_time_is_when_it_was_added(db):
    _scan(db)
    dest = service.upload_target(db, "100", "보충자료.pdf", courses_getter)
    dest.write_bytes(make_pdf(3))
    m = service.finish_upload(db, dest, courses_getter)
    assert m["uploadedAt"] is None and m["timeBasis"] == "added" and m["timeAt"] == m["addedAt"]


def test_overview_lists_materials_in_time_order(db):
    """기본 보기 '시간순' — 먼저 올라온 것이 위, 시각을 모르는 자료가 맨 아래가 아니라 받은 시각 자리에."""
    _scan(db)
    titles = [m["title"] for m in service.overview(db, courses_getter, course="100")["materials"]]
    # os01 9/1(파일) → 과제안내 9/13(받은 시각) → 3주차 보충 9/15(글 작성일)
    assert titles == ["os01_orientation.pdf", "과제안내.docx", "3주차 보충.pdf"]


def test_same_time_falls_back_to_natural_name_order(db):
    """한 글에 여러 파일이 붙으면 시각이 같다 — 그때는 이름순, 숫자는 숫자로 ('2강' < '10강')."""
    from conftest import BASIC, eclass_file, entry, post_entry, write_manifest
    m = dict(BASIC)
    names = ["10강 고급.pdf", "2강 기초.pdf", "1강 소개.pdf"]
    paths = [f"data/운영체제[2] (CIS2001)/게시판/자료실 게시판/{n}" for n in names]
    for i, (n, p) in enumerate(zip(names, paths)):
        m[f"/s{i}"] = entry(p, cmid="12", activity="자료실 게시판", post="강의자료 모음")
        eclass_file(p, make_pdf(i + 2))
    write_manifest(m, {**post_entry("777", "강의자료 모음", "2026-09-03 13:21", paths)})
    _scan(db)
    titles = [x["title"] for x in service.overview(db, courses_getter, course="100")["materials"]]
    assert titles[:3] == ["os01_orientation.pdf", "1강 소개.pdf", "2강 기초.pdf"]
    assert titles.index("10강 고급.pdf") == 3


def test_name_key_puts_the_base_file_before_its_update():
    """확장자를 뺀 이름이 먼저 — 확장자까지 비교하면 '_' 가 '.' 보다 앞이라 업데이트본이 먼저 온다 (화면 이름순과 같은 규칙)."""
    names = ["8강 서브모듈_업데이트.pdf", "10강 고급.pdf", "8강 서브모듈.pdf", "Week 2_2.ppt", "week1.pptx"]
    assert sorted(names, key=service.name_key) == \
        ["8강 서브모듈.pdf", "8강 서브모듈_업데이트.pdf", "10강 고급.pdf", "week1.pptx", "Week 2_2.ppt"]


def test_scan_pdf_is_just_a_file(db):
    """글자가 없는 이미지 PDF 도 열어 보는 데는 문제가 없다 — 요약·문제 폐기로 따로 표시하지 않는다 (2026-11-28)."""
    from conftest import eclass_file, BASIC
    eclass_file(BASIC["/k1"]["path"].replace("\\", "/"), make_pdf(9, with_font=False))
    _scan(db)
    v = service.view(store.row(db, catalog.material_id("/k1")))
    assert v["state"] == "ok" and v["note"] == "" and v["textState"] == "none"
    assert service.status_summary(db, now=OCT)["attention"] == 0


def test_locked_file_needs_attention(db):
    """암호가 걸린 파일 — '암호' 배지와 한 줄 안내, 확인 필요로 센다 (암호를 받아야 연다)."""
    from conftest import eclass_file, BASIC
    eclass_file(BASIC["/k1"]["path"].replace("\\", "/"), make_pdf(3) + b"\n/Encrypt 9 0 R\n")
    _scan(db)
    v = service.view(store.row(db, catalog.material_id("/k1")))
    assert (v["state"], v["stateLabel"]) == ("locked", "암호") and "암호" in v["note"]
    assert service.status_summary(db, now=OCT)["attention"] == 1
    assert service.overview(db, courses_getter)["courses"][0]["attention"] == 1


def test_duplicate_state(db):
    from conftest import BASIC, eclass_file, entry, write_manifest
    m = dict(BASIC)
    m["/k9"] = entry("data/운영체제[2] (CIS2001)/게시판/자료실 게시판/사본.pdf", cmid="12",
                     activity="자료실 게시판", post="다시 올립니다")
    eclass_file("data/운영체제[2] (CIS2001)/게시판/자료실 게시판/사본.pdf", make_pdf(18))   # /k1 과 같은 내용
    write_manifest(m)
    _scan(db)
    v = service.view(store.row(db, catalog.material_id("/k9")))
    assert (v["state"], v["stateLabel"]) == ("duplicate", "중복") and v["dupOf"] == catalog.material_id("/k1")
    assert service.status_summary(db, now=OCT)["attention"] == 0            # 중복은 안내만 한다


def test_status_summary(db):
    _scan(db)
    s = service.status_summary(db, now=OCT)
    assert s["available"] and s["files"] == 4 and s["pages"] == 18 + 7 + 4 + 9 and s["courses"] == 2


# ---------------------------------------------------------------- 직접 추가

def test_upload_target_and_finish(db):
    _scan(db)
    dest = service.upload_target(db, "100", "보충자료.pdf", courses_getter)
    dest.write_bytes(make_pdf(3))
    m = service.finish_upload(db, dest, courses_getter)
    assert m["source"] == "upload" and m["kindLabel"] == "직접 추가" and m["pages"] == 3 and m["canDelete"]
    assert dest.parent == C.UPLOAD_DIR / "100"


def test_upload_rejects_bad_input(db):
    _scan(db)
    with pytest.raises(service.Invalid):
        service.upload_target(db, "100", "바이러스.exe", courses_getter)
    with pytest.raises(service.Invalid):
        service.upload_target(db, "../etc", "a.pdf", courses_getter)
    with pytest.raises(service.Invalid):
        service.upload_target(db, "999", "a.pdf", courses_getter)       # 모르는 과목
    with pytest.raises(service.Invalid):
        service.upload_target(db, "", "a.pdf", courses_getter)


def test_upload_name_is_sanitized_and_deduped(db):
    _scan(db)
    dest = service.upload_target(db, "100", "../../몰래.pdf", courses_getter)
    assert dest.parent == C.UPLOAD_DIR / "100" and dest.name == "몰래.pdf"
    dest.write_bytes(make_pdf(1))
    second = service.upload_target(db, "100", "몰래.pdf", courses_getter)
    assert second.name == "몰래 (2).pdf"


# ---------------------------------------------------------------- 삭제·파일

def test_delete_only_uploads(db):
    _scan(db)
    with pytest.raises(service.Conflict):
        service.delete(db, catalog.material_id("/k1"))              # e클래스 수집분 (F4-R08 · 9-3)
    dest = service.upload_target(db, "100", "내필기.pdf", courses_getter)
    dest.write_bytes(make_pdf(2))
    m = service.finish_upload(db, dest, courses_getter)
    service.delete(db, m["id"])
    assert store.row(db, m["id"]) is None and not dest.exists()


def test_delete_detached_material(db):
    """e클래스에서 내려간 보관본은 내 것이므로 지울 수 있다 (2026-09-30)."""
    from conftest import BASIC, write_manifest
    _scan(db)
    write_manifest({k: v for k, v in BASIC.items() if k != "/k4"})
    _scan(db)
    mid = catalog.material_id("/k4")
    v = service.view(store.row(db, mid))
    assert v["detached"] and v["canDelete"] and "내려갔" in v["note"]
    assert (v["state"], v["stateLabel"]) == ("detached", "e클래스에서 내려감")
    path = catalog.material_path(store.row(db, mid))
    service.delete(db, mid)
    assert store.row(db, mid) is None and not path.exists()


def test_view_says_where_the_file_is_kept(db):
    _scan(db)
    v = service.view(store.row(db, catalog.material_id("/k1")))
    assert v["stored"] in ("link", "copy") and not v["detached"]
    d = service.detail(db, catalog.material_id("/k1"))
    assert "materials" in d["path"] and d["originPath"].endswith("os01_orientation.pdf")


def test_delete_unknown(db):
    with pytest.raises(service.NotFound):
        service.delete(db, "mt:없는것")


def test_file_target(db):
    _scan(db)
    path, name, mime = service.file_target(db, catalog.material_id("/k1"))
    assert path.is_file() and name == "os01_orientation.pdf" and mime == "application/pdf"


def test_file_target_when_file_vanished(db):
    _scan(db)
    path, _, _ = service.file_target(db, catalog.material_id("/k1"))
    path.unlink()
    with pytest.raises(service.NotFound):
        service.file_target(db, catalog.material_id("/k1"))


def test_detail_lists_same_activity(db):
    from conftest import BASIC, eclass_file, entry, write_manifest
    m = dict(BASIC)
    m["/k1b"] = entry("data/운영체제[2] (CIS2001)/os01 파일/os01_부록.pdf")
    eclass_file("data/운영체제[2] (CIS2001)/os01 파일/os01_부록.pdf", make_pdf(2))
    write_manifest(m)
    _scan(db)
    d = service.detail(db, catalog.material_id("/k1"))
    assert [x["title"] for x in d["sameActivity"]] == ["os01_부록.pdf"]
    assert d["path"].endswith("os01_orientation.pdf")


def test_media_types():
    assert service.media_type(Path("없는 파일"), ".pdf") == "application/pdf"          # 글자 파일만 열어 본다
    assert service.media_type(Path("없는 파일"), ".hwp") == "application/x-hwp"
    assert service.media_type(Path("없는 파일"), ".unknown") == "application/octet-stream"


@pytest.mark.parametrize("ext", sorted(service._TEXTY))
def test_text_files_open_as_text_in_their_own_charset(tmp_path, ext):
    """글자 파일은 언제나 text/plain — text/csv 로 주면 Windows 앱 창이 그리지 않고 내려받는다. 메모장으로 만든 한글(CP949)도 깨지지 않게."""
    f = tmp_path / f"자료{ext}"
    f.write_text("이름,점수\n홍길동,95\n", encoding="utf-8")
    assert service.media_type(f, ext) == "text/plain; charset=utf-8"
    f.write_text("이름,점수\n홍길동,95\n", encoding="cp949")
    assert service.media_type(f, ext) == "text/plain; charset=euc-kr"
    f.write_text("이름,점수\n", encoding="utf-16")
    assert service.media_type(f, ext) == "text/plain; charset=utf-16"


def test_charset_is_right_when_the_sample_ends_inside_a_letter(tmp_path):
    f = tmp_path / "긴 글.txt"
    for codec, charset in (("utf-8", "utf-8"), ("cp949", "euc-kr")):
        for pad in range(3):                                   # 앞 64KB 의 끝이 한글 한 글자의 가운데에 걸리는 경우
            f.write_bytes(b"a" * pad + ("가" * 40000).encode(codec))
            assert service.media_type(f, ".txt") == f"text/plain; charset={charset}"


def test_safe_name_nfc():
    import unicodedata
    assert service.safe_name(unicodedata.normalize("NFD", "강의자료.pdf")) == "강의자료.pdf"


# ---------------------------------------------------------------- 학기 (F4-R09, 전역 결정 G8)

ALL_COURSES = [
    {"id": "900", "name": "기초수학[1] (MAT1001)", "short": "기초수학", "semester": "2026-W", "color": "#3d6b8c"},
    {"id": "100", "name": "운영체제[2] (CIS2001)", "short": "운영체제", "semester": "2026-2", "color": "#3d6b8c"},
    {"id": "200", "name": "컴퓨터네트워크[1] (ECE3026)", "short": "컴퓨터네트워크", "semester": "2026-2", "color": "#a0522d"},
]


def test_overview_shows_this_term_and_keeps_the_last_one(db):
    catalog.scan(db)
    winter = datetime(2027, 1, 5, 9, 0)
    o = service.overview(db, lambda: ALL_COURSES, semester=None, now=winter)
    assert o["semester"] == "2026-W" and o["totals"]["files"] == 0 and o["materials"] == []
    assert [(c["id"], c["files"]) for c in o["courses"]] == [("900", 0)]                    # 자료가 없는 과목도 보여 준다
    assert [(s["id"], s["count"], s["current"]) for s in o["semesters"]] == [("2026-W", 0, True), ("2026-2", 4, False)]
    past = service.overview(db, lambda: ALL_COURSES, semester="2026-2", now=winter)
    assert {c["id"] for c in past["courses"]} == {"100", "200"} and past["totals"]["files"] == 4
    assert past["courses"][0]["semesterName"] == "2학기"
    # 과목 화면은 학기를 고르지 않아도 그 과목의 학기로 열린다
    one = service.overview(db, lambda: ALL_COURSES, course="100", semester=None, now=winter)
    assert one["semester"] == "2026-2" and len(one["materials"]) == 3
    assert service.overview(db, lambda: ALL_COURSES, now=winter)["semester"] is None        # 'all'


def test_semester_from_upload_dates_when_eclass_does_not_know_the_course(db):
    catalog.scan(db)
    o = service.overview(db, lambda: [], now=datetime(2027, 1, 5, 9, 0))
    # 200 은 개강 전(8/25)에 올라온 자료뿐이다 — 학기와 학기 사이는 다음 학기로 본다
    assert {c["id"]: c["semester"] for c in o["courses"]} == {"100": "2026-2", "200": "2026-2"}


def test_status_counts_this_term(db):
    catalog.scan(db)
    s = service.status_summary(db, lambda: ALL_COURSES, now=datetime(2027, 1, 5, 9, 0))
    assert (s["semester"], s["files"], s["allFiles"]) == ("2026-W", 0, 4)
    s = service.status_summary(db, lambda: ALL_COURSES, now=datetime(2026, 10, 5, 9, 0))
    assert (s["semester"], s["files"], s["courses"]) == ("2026-2", 4, 2)
