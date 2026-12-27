import assert from 'node:assert/strict';
import {test} from 'node:test';
import {loadTs} from './support/load-ts.mjs';
import {sourceFiles, sourceText, texts} from './support/ui-text.mjs';

// 화면 글에는 기능 번호(F1 · C2 · F5-R11 · F6_Eclass_agent …)를 쓰지 않는다 — 코드와 문서의 분류일 뿐 사용자에게는 뜻이 없다 (2026-12-27 사용자 요청).
// 문자열 · 템플릿 · JSX 글자만 본다. 주석에는 써도 된다. 서버가 보내는 글은 backend/tests/test_plain_words.py 가 본다.
const CODE = /(^|[^A-Za-z0-9])[CF]\d{1,2}(?![0-9A-Za-z])/;

test('화면 글에 기능 번호가 없다', () => {
  const files = sourceFiles();
  assert.ok(files.length > 80, `화면 파일을 찾지 못했다 (${files.length}개)`);
  const bad = files.flatMap((f) => texts(f).filter((t) => CODE.test(t.text)).map((t) => `${f}:${t.line} ${t.text.trim().slice(0, 80)}`));
  assert.deepEqual(bad, []);
});

// 개발할 때 쓰는 말 — 학생이 알 수 없는 말은 화면에 쓰지 않는다 (2026-12-27 사용자 요청). 바꿔 쓸 말은 옆에 적는다.
//   로컬 서버 → 유니버스 · 세션 만료 → 로그인이 풀림 · LLM → AI · 룰셋 → 졸업 기준 · 매핑 → 연결 · 스냅샷 → 만든 때의 내용 · 스케줄러 → 예약 실행
// 남이 붙인 이름(e클래스 서버 · 내 PC 의 모델 서버 · API 키)은 그대로 쓴다.
const DEV = /백엔드|프론트엔드|프런트엔드|사이드카|LLM|룰셋|스냅샷|매핑|JSON|엔드포인트|데이터베이스|스케줄러|launchd|환경변수|개발 모드|분석 서비스|로컬 서버|이 서버|세션|쿠키|토큰|파싱|크롤링|\bAPI(?! 키)|localhost(?!\))/;
// 설명서의 찾기 낱말 — 화면에 나오지 않고, 이런 말로 찾는 사람도 있다
const isSearchWords = (file, line) => file.startsWith('lib/guide/topics/') && /^\s*search:/.test(sourceText(file).split('\n')[line - 1]);

test('화면 글에 개발할 때 쓰는 말이 없다', () => {
  const bad = sourceFiles().flatMap((f) =>
    texts(f)
      .filter((t) => /[가-힣]/.test(t.text) && DEV.test(t.text) && !isSearchWords(f, t.line))
      .map((t) => `${f}:${t.line} ${t.text.trim().slice(0, 80)}`),
  );
  assert.deepEqual(bad, []);
});

test('실행 기록에 이미 남은 번호와 폴더 이름도 보일 때 뺀다', () => {
  const {plainLog} = loadTs('lib/plainLog.ts');
  assert.equal(plainLog('자동 재로그인 시도 (C3_Login_agent) ...'), '자동 재로그인 시도 ...');
  assert.equal(plainLog('대외활동(F12) 수집이 끝나기를 기다립니다'), '대외활동 수집이 끝나기를 기다립니다');
  assert.equal(plainLog('  File "C:\\app\\F6_Eclass_agent\\eclass\\collect.py", line 10'), '  File "C:\\app\\…\\eclass\\collect.py", line 10');
  assert.equal(plainLog('/api/status 200 · 과목 7개 · 평점 C0'), '/api/status 200 · 과목 7개 · 평점 C0');
});
