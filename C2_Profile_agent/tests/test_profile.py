"""프로필 저장 — 검사 · 소속(마스터 코드) · 자동/내가 입력 · 가져오기 · 민감정보 · 다른 기능용 모양 · 옛 데이터 옮기기."""
import pytest

from student import service
from student.hakstd import parse_dashboard, parse_grades
from student.schema import Invalid

AFF = {"affiliation": {"deptCode": "30001265", "majorCode": "30001267"}}


def test_required_and_affiliation(db):
    doc = service.get(db)
    assert not doc["exists"] and doc["missing"] == ["deptCode", "admissionYear", "track"]
    service.patch(db, {**AFF, "admissionYear": 2024, "track": "single"})
    doc = service.get(db)
    p = doc["profile"]
    assert doc["complete"] and p["deptPath"] == "AI융합대학 › 인공지능학부 › 인공지능전공"
    assert (p["collegeCode"], p["department"], p["major"]) == ("30001229", "인공지능학부", "인공지능전공")
    assert doc["filledBy"]["deptCode"] == "user"


@pytest.mark.parametrize("bad", [
    {"name": "홍길동"}, {"studentId": "2024"},                         # 식별정보 (C2-D5)
    {"affiliation": {"deptCode": "12345678"}},                       # 마스터에 없는 코드 (C2-D1)
    {"affiliation": "인공지능학부"},                                   # 자유 입력 금지
    {"grade": 9}, {"track": "triple"}, {"enrollmentStatus": "재적"},
    {"gpa": {"value": 4.7, "scale": 4.5}}, {"residenceRegion": "경기도 수원"},
    {"flags": {"rich": True}}, {"unknownField": 1},
    {"grade": float("nan")}, {"grade": float("inf")}, {"grade": 2.5},  # 숫자처럼 온 이상한 값 — 거절이지 서버 오류가 아니다
    {"earnedCredits": float("nan")}, {"earnedCredits": 400.5}, {"earnedCredits": "98"},
    {"gpa": {"value": 3, "scale": "x"}}, {"gpa": {"value": 3, "scale": [4.5]}},
])
def test_rejects(db, bad):
    with pytest.raises(Invalid):
        service.patch(db, bad)
    assert not service.get(db)["exists"]


def test_auto_vs_user(db):
    service.patch(db, {"grade": 2}, by="user")
    res = service.patch(db, {"grade": 3, "earnedCredits": 98}, by="auto")       # 사용자 값은 덮지 않는다 (C2-R05)
    assert res == {"changed": ["earnedCredits"], "skipped": ["grade"]}
    service.patch(db, {"earnedCredits": 101}, by="user")                        # 자동값을 고치면 '수정함'
    doc = service.get(db)
    assert doc["profile"]["grade"] == 2 and doc["filledBy"]["earnedCredits"] == "user"
    assert "earnedCredits" in doc["edited"] and "grade" not in doc["edited"]
    service.patch(db, {"grade": None})                                          # null = 지우기
    assert service.get(db)["profile"]["grade"] is None


def test_apply_import(db):
    fetched = {"grade": 3, "enrollment_status": "재학", "college": "AI융합대학", "department": "인공지능학부",
               "gpa": {"value": 3.42, "scale": 4.5, "basis": "전체"}, "earned_credits": 98, "semesters_completed": 5,
               "last_semester_credits": 18}
    res = service.apply_import(db, fetched)
    doc = service.get(db)
    assert set(res["found"]) == {"grade", "enrollmentStatus", "gpa", "earnedCredits", "semestersCompleted", "lastSemesterCredits"}
    assert res["affiliationFound"] == "AI융합대학 › 인공지능학부"
    assert doc["filledBy"]["deptCode"] == "auto" and doc["profile"]["majorCode"] is None
    # 사용자가 전공을 고르고 다시 가져와도 소속은 그대로
    service.patch(db, AFF)
    res = service.apply_import(db, {**fetched, "grade": 4, "enrollment_status": "졸업"})
    doc = service.get(db)
    assert doc["profile"]["major"] == "인공지능전공" and "deptCode" in res["skipped"]
    assert doc["profile"]["grade"] == 4 and res["invalid"] == ["enrollmentStatus"]


def test_half_credits_are_kept(db):
    """0.5학점 과목이 있는 학생 — 예전에는 '정수여야 합니다'로 취득학점이 통째로 빠졌다 (2026-12-31)."""
    res = service.apply_import(db, {"earned_credits": 98.5, "last_semester_credits": 17.5})
    p = service.get(db)["profile"]
    assert res["invalid"] == [] and (p["earnedCredits"], p["lastSemesterCredits"]) == (98.5, 17.5)
    service.patch(db, {"earnedCredits": 98.0})
    assert repr(service.get(db)["profile"]["earnedCredits"]) == "98"            # 딱 떨어지면 정수 그대로 — 화면에 98.0 으로 나오지 않게


def test_sensitive_and_matching_view(db):
    service.patch(db, {**AFF, "grade": 3, "enrollmentStatus": "재학", "incomeBracket": 4, "residenceRegion": "광주",
                       "flags": {"veteranFamily": True, "disability": False}})
    assert service.get(db)["profile"]["flags"] == {"veteranFamily": True}
    mv = service.matching_view(db)
    assert (mv["grade"], mv["enrollment"], mv["college"], mv["department"]) == (3, "재학", "AI융합대학", "인공지능학부")
    service.delete_sensitive(db)
    p = service.get(db)["profile"]
    assert p["incomeBracket"] is None and p["flags"] is None and p["grade"] == 3
    service.delete_all(db)
    assert service.matching_view(db) is None


def test_migrate_legacy(db):
    legacy = {"deptCode": "30001267", "admissionYear": 2024, "track": "single", "grade": 3, "enrollment": "재학",
              "gpa": 3.42, "credits": 98, "semesters": 5, "auto": ["grade", "gpa", "credits"], "edited": ["credits"],
              "sensitive": {"income": "4", "region": "광주", "school": "서울특별시"}, "onboardingSkipped": False,
              "college": "AI융합대학", "department": "인공지능학부"}
    res = service.migrate_legacy(db, legacy)
    doc = service.get(db)
    assert res["migrated"] and doc["complete"]
    assert doc["filledBy"]["grade"] == "auto" and doc["filledBy"]["earnedCredits"] == "user"
    assert doc["profile"]["incomeBracket"] == 4 and doc["profile"]["highSchoolRegion"] is None   # 목록 밖 지역은 버린다
    assert service.migrate_legacy(db, legacy) == {"migrated": False}                              # 이미 있으면 안 옮긴다
    assert doc["profile"]["deptPath"] == "AI융합대학 › 인공지능학부 › 인공지능전공"                # 옛 화면은 전공 코드를 deptCode 에 넣었다


def test_migrate_legacy_with_odd_shapes(db):
    """브라우저에 남아 있던 값은 모양을 믿을 수 없다 — 읽을 수 있는 것만 옮긴다."""
    res = service.migrate_legacy(db, {"grade": 2, "auto": [{}, "grade"], "edited": 3, "sensitive": ["x"]})
    assert res == {"migrated": True, "dropped": []} and service.get(db)["filledBy"] == {"grade": "auto"}


def test_import_problem(monkeypatch, tmp_path):
    from student import config as C, jobs
    monkeypatch.setattr(C, "C3_BROWSERS", tmp_path / "pw-browsers")
    assert "브라우저" in jobs.import_problem(False)           # Chromium 아직 없음 (앱이 처음 실행 때 받는다)
    monkeypatch.setattr(C, "C3_BROWSERS", tmp_path)
    for attr in ("C3_STATE", "C3_CRED", "HAKSTD_STATE"):
        monkeypatch.setattr(C, attr, tmp_path / f"{attr}.missing")
    assert "로그인" in jobs.import_problem(False)          # 로그인 기록 없음 → 409 needLogin
    assert jobs.import_problem(True) is None               # 로그인 창을 여는 경우는 시작해도 된다


DASH = """<div class="infotext"><span>홍길동</span> | <span>2024123456</span> | <span>3 학년</span> | <span>재학</span> |
<span>남</span> | <span>주전공 : AI융합대학 / 인공지능학부</span></div><div id="Score">성적(비교) | 3.42 | / 4.5</div>"""
GRADES = """<table id="ctl00_gvData"><tr><th>년도</th><th>학기</th><th>교과구분</th><th>교과목명</th><th>성적</th><th>학점</th><th>교과목상태</th></tr>
<tr><td>2025</td><td>1</td><td>전필</td><td>A</td><td>A+</td><td>3</td><td></td></tr>
<tr><td>2025</td><td>1</td><td>전선</td><td>B</td><td>F</td><td>3</td><td></td></tr>
<tr><td>2025</td><td>하계 계절</td><td>교선</td><td>C</td><td>B0</td><td>2</td><td></td></tr>
<tr><td>2025</td><td>2</td><td>전필</td><td>D</td><td>A0</td><td>3</td><td></td></tr>
<tr><td>학기 평점</td><td></td><td></td><td></td><td></td><td>6</td><td></td></tr></table>"""


def test_hakstd_parsers_never_read_name():
    d = parse_dashboard(DASH)
    assert d == {"grade": 3, "enrollment_status": "재학", "college": "AI융합대학", "department": "인공지능학부",
                 "gpa": {"value": 3.42, "scale": 4.5, "basis": "전체"}}
    assert "홍길동" not in str(d) and "2024123456" not in str(d)
    assert parse_grades(GRADES) == {"earned_credits": 8, "semesters_completed": 2, "last_semester_credits": 3}


def _table(*rows) -> str:
    """기이수성적 표 — 줄마다 (년도, 학기, 학수번호, 과목명, 성적, 학점, 상태, 재이수). 뒤쪽은 줄여 쓸 수 있다."""
    heads = ("년도", "학기", "교과목번호", "교과목명", "성적", "학점", "교과목상태", "재이수학년도/학기/교과목")
    body = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in (*r, *[""] * (len(heads) - len(r)))) + "</tr>" for r in rows)
    return f'<table id="x_gvData"><tr>{"".join(f"<th>{h}</th>" for h in heads)}</tr>{body}</table>'


@pytest.mark.parametrize("rows, earned", [
    ([("2025", "1", "A1", "가", "C+", "3"), ("2026", "1", "A1", "가", "A0", "3")], 3),                    # 재수강 — 마지막 것만
    ([("2025", "1", "A1", "가", "C+", "3"), ("2026", "1", "A1", "가", "F", "3")], 0),                     # 재수강에서 F — 원래 학점도 무효
    ([("2025", "1", "A1", "가", "C+", "3"), ("2026", "1", "A1", "가", "W", "3")], 3),                     # 재수강을 철회 — 원래 학점 그대로
    ([("2025", "1", "A1", "가", "C+", "3"), ("2026", "1", "B7", "나", "A0", "3", "", "2025/1/A1")], 3),    # 학수번호가 바뀐 재수강
    ([("2025", "1", "", "봉사", "P", "0.5"), ("2025", "2", "", "체험", "P", "1.5")], 2),                  # 반 학점
    ([("", "", "", "편입학점인정", "P", "60"), ("2025", "1", "A1", "가", "A0", "3"),
      ("학기 평점", "", "", "", "3.9", "63")], 63),                                                      # 년도 없는 인정 학점은 세고 합계 줄은 뺀다
])
def test_earned_credits_follow_the_graduation_rules(rows, earned):
    """취득학점은 졸업요건과 같은 규칙으로 센다 (2026-12-31 — 재수강을 두 번 세고 반 학점을 버렸다)."""
    assert parse_grades(_table(*rows))["earned_credits"] == earned


def test_this_semester_without_grades_is_not_counted():
    """성적이 아직 없는 이번 학기 과목 — 취득학점에도 '직전 학기 학점'에도 넣지 않는다."""
    got = parse_grades(_table(("2025", "2", "A1", "가", "A0", "3"), ("2026", "1", "A2", "나", "", "3"), ("2026", "1", "A3", "다", "미입력", "3")))
    assert got == {"earned_credits": 3, "semesters_completed": 1, "last_semester_credits": 3}


def test_interests_shape(db):
    service.patch(db, {"interests": {"tags": ["AI·SW"], "keywords": ["반도체  공정", "반도체 공정"], "exclude": ["대학원생"]}})
    assert service.get(db)["profile"]["interests"] == {"tags": ["AI·SW"], "keywords": ["반도체 공정"], "exclude": ["대학원생"]}
    service.patch(db, {"interests": ["창업"]})                                  # 예전 모양(목록)은 키워드로
    assert service.get(db)["profile"]["interests"] == {"tags": [], "keywords": ["창업"], "exclude": []}
    for bad in ({"keywords": ["a"]}, {"likes": ["AI"]}, {"tags": "AI"}):      # 1글자 거부 (F12 8절)
        with pytest.raises(Invalid):
            service.patch(db, {"interests": bad})


def test_draft_context_retired(db):
    """2026-11-19 신청서 초안 폐기 — 프로필의 '신청서 초안 재료'(draftContext) 항목을 뺐다. 저장돼 있던 값은 다음 시작 때 지운다."""
    from student import config as C, store
    with pytest.raises(Invalid):
        service.patch(db, {"draftContext": {"careerGoal": "연구원"}})
    db.execute("INSERT INTO fields(key, value, filled_by, updated_at) VALUES ('draftContext', ?, 'user', '2026-10-01T00:00:00')",
               ('{"hardship": "가정 형편 메모 2099"}',))
    db.commit()
    store._initialized.clear()                                   # 앱을 새 판으로 다시 띄운 것처럼
    with store.connect() as con:
        doc = service.get(con)
        assert "draftContext" not in doc["profile"] and "draftContext" not in doc["filledBy"]
        assert con.execute("SELECT 1 FROM fields WHERE key = 'draftContext'").fetchone() is None
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")                # 로그(-wal)를 파일에 합치고 비운다 — 앱을 닫을 때와 같다
    raw = b"".join(p.read_bytes() for p in C.DB_PATH.parent.glob("profile.db*"))
    assert "가정 형편 메모 2099".encode() not in raw


def _file_text(db) -> bytes:
    from student import config as C
    db.commit()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")                # 로그(-wal)를 파일에 합치고 비운다 — 앱을 닫을 때와 같다
    return b"".join(p.read_bytes() for p in C.DB_PATH.parent.glob("profile.db*"))


def test_delete_leaves_no_text_in_the_file(db):
    """지운 값도, 예전에 고치기 전의 값도 파일에 글자로 남지 않는다 (2026-12-31 — DELETE 만으로는 그대로 남아 있었다)."""
    for i in range(40):                                          # 관심사를 여러 번 고쳤다 — 옛 글이 파일의 빈자리에 남는다
        service.patch(db, {"interests": {"keywords": [f"옛 키워드 {i} 번 {k}" for k in range(20)]}})
        db.commit()
    service.patch(db, {"grade": 3, "residenceRegion": "제주", "flags": {"singleParent": True}, "interests": {"keywords": ["지금 키워드"]}})
    assert b"singleParent" in _file_text(db)
    service.delete_sensitive(db)
    raw = _file_text(db)
    assert b"singleParent" not in raw and "제주".encode() not in raw and "지금 키워드".encode() in raw
    service.delete_all(db)
    raw = _file_text(db)
    assert "키워드".encode() not in raw and not service.get(db)["exists"]


def test_delete_all_starts_with_the_grades_kept_elsewhere(db):
    """'내 정보 전부 지우기' — 다른 기능에 있는 내 성적(on_delete)부터 지운다. 거기서 막히면 프로필도 그대로 둔다."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from student import api, store

    def client(on_delete):
        app = FastAPI()
        app.include_router(api.build_router(lambda: seen.append("change"), on_delete))
        return TestClient(app, raise_server_exceptions=False)

    def busy():
        raise RuntimeError("잠겨 있음")
    seen: list[str] = []
    service.patch(db, {"grade": 3})
    db.commit()
    assert client(busy).delete("/api/profile").status_code == 500 and seen == []
    with store.connect() as con:
        assert service.get(con)["profile"]["grade"] == 3
    assert client(lambda: seen.append("grades")).delete("/api/profile").status_code == 204 and seen == ["grades", "change"]
    with store.connect() as con:
        assert not service.get(con)["exists"]


def test_recheck_when_a_new_semester_starts(db):
    """새 학기가 시작되면 학년·학적이 옛 값일 수 있다고 알린다 (C2-R13 · 전역 결정 G8)."""
    from datetime import date
    from student import store
    assert service.recheck(db, date(2027, 3, 10)) is None                      # 넣은 값이 없다
    service.patch(db, {"grade": 2, "enrollmentStatus": "재학"})
    db.execute("UPDATE fields SET updated_at = '2026-09-28T10:00:00'")
    assert service.recheck(db, date(2026, 12, 26)) is None                     # 2학기 개강 뒤에 넣은 값 — 겨울방학에도 그대로 맞다
    assert service.recheck(db, date(2027, 2, 10)) is None                      # 1학기 개강 전
    r = service.recheck(db, date(2027, 3, 10))
    assert (r["semester"], r["since"]) == ("2027-1", "2026-09-28") and "9월 28일" in r["text"]
    store.set_meta(db, "imported_at", "2027-03-05T09:00:00")                   # 다시 가져왔으면(값이 같아도) 확인한 것이다
    assert service.recheck(db, date(2027, 3, 10)) is None
    store.set_meta(db, "imported_at", None)
    assert service.patch(db, {"confirmed": True})["changed"] == [] and store.get_meta(db, "checked_at")   # '그대로입니다' — 값·출처는 그대로
    store.set_meta(db, "checked_at", "2027-03-06T09:00:00")
    assert service.recheck(db, date(2027, 3, 10)) is None and service.recheck(db, date(2027, 9, 10)) is not None
    assert "recheck" in service.get(db)
