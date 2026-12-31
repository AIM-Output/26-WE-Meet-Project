import type { Topic } from "../types";

// 기회 — 장학 · 대외활동

export const SCHOLARSHIPS: Topic = {
  key: "scholarships",
  label: "장학",
  title: "장학",
  mark: "feature.scholarships",
  line: "학교 곳곳의 장학 공지를 모아 내 조건과 하나씩 견줍니다.",
  paths: ["/scholarships"],
  open: { label: "장학 열기", href: "/scholarships" },
  howto: [
    {
      id: "read",
      ask: "내가 받을 수 있는 장학 보기",
      text: "'해당'이 맨 위에 모입니다. 하나를 누르면 [[판정]]에서 조건마다 공지의 기준, 내 값, 근거가 된 글을 나란히 보여 줍니다.",
      search: "장학금 자격 조건 신청 가능",
    },
    {
      id: "unknown",
      ask: "'확인 필요'를 줄이기",
      text: "판정 표의 '모름' 칸에 학자금 지원구간, 거주 지역, 출신 고교 지역을 바로 적고 저장합니다. 모아 둔 장학을 모두 다시 판정합니다.",
      tip: "이 값은 이 PC 밖으로 나가지 않습니다. [내 프로필](/settings/profile)에서 언제든 지울 수 있습니다.",
      search: "소득분위 소득구간 지역 모름 확인 필요",
    },
    {
      id: "plan",
      ask: "신청하기로 한 장학 챙기기",
      steps: [
        "[[제출 준비]]에서 [[신청 예정]]을 누릅니다. 마감 3일 전과 하루 전에 알려 줍니다.",
        "마감은 [[캘린더에 넣기]], 서류는 [[할 일로 보내기]]를 누릅니다.",
        "직접 신청한 뒤 [[신청했어요]]를 누릅니다.",
      ],
      search: "신청 방법 서류 마감 알림",
    },
    {
      id: "result",
      ask: "결과 적어 두기",
      text: "신청한 장학을 열어 [[선정]]이나 [[탈락]]을 누릅니다. [[이력]]에서 받은 금액을 적으면 학기마다 합쳐 보여 줍니다.",
      open: { label: "이력 열기", href: "/scholarships?tab=history" },
      search: "붙음 떨어짐 받은 금액 기록",
    },
    {
      id: "fix",
      ask: "판정이 틀렸을 때",
      text: "[[해당으로 표시]]나 [[비해당으로 표시]]로 바꿉니다. [[판정 되돌리기]]를 누르면 앱의 판정으로 돌아갑니다.",
      search: "잘못 분류 고치기",
    },
    {
      id: "drop",
      ask: "안 볼 공지 치우기",
      text: "[[관심 없음]]을 누르면 목록에서 사라집니다. [[이력]]에서 [[되돌리기]]를 누르면 다시 나옵니다.",
      search: "숨기기 삭제",
    },
    {
      id: "catalog",
      ask: "공지 없이 뽑는 장학 알아보기",
      text: "[[상시 장학]]을 고릅니다. 학교가 매 학기 뽑지만 따로 공지하지 않는 장학의 조건을 모아 두었습니다.",
      open: { label: "상시 장학 열기", href: "/scholarships?kind=catalog" },
      search: "교내 장학 성적 우수 늘",
    },
    {
      id: "source",
      ask: "모으는 게시판 고르기",
      text: "[[원천]]에서 켜고 끕니다. 내 단과대학과 학과 게시판은 프로필의 소속에 맞춰 저절로 켜집니다.",
      tip: "'읽지 못하고 있는 게시판이 있습니다'라고 나오면 그 게시판의 새 공지는 여기에 나오지 않습니다. 고쳐질 때까지 그 게시판에서 직접 확인하세요.",
      open: { label: "원천 열기", href: "/scholarships?tab=sources" },
      search: "게시판 추가 어디서 가져와",
    },
  ],
  signs: [
    { text: "충족", look: { as: "badge", tone: "ok" }, means: "이 조건은 채웠습니다." },
    { text: "미달", look: { as: "badge", tone: "danger" }, means: "이 조건에 모자랍니다. 하나라도 있으면 '비해당'으로 갑니다." },
    { text: "모름", look: { as: "badge", tone: "warn", unknown: true }, means: "내 값이 없거나 공지에서 읽지 못했습니다." },
    { text: "내가 바꿈", look: { as: "chip", tone: "accent" }, means: "앱의 판정을 내가 고쳤습니다." },
    { text: "새 글", look: { as: "chip", tone: "primary", square: true }, means: "아직 열어 보지 않은 새 공지입니다." },
  ],
  auto: ["앱이 켜져 있으면 매일 오전 6시와 오후 6시에 모읍니다. 꺼져 있었으면 켤 때 한 번 모읍니다.", "새 공지가 '해당'이나 '확인 필요'면 알려 줍니다."],
  notes: ["신청은 앱이 대신하지 않습니다. 공지에 적힌 방법대로 직접 내세요.", "판정은 공지 글을 읽어 낸 결과라 틀릴 수 있습니다. 내기 전에 [[원문]]을 꼭 확인하세요."],
};

export const OPPORTUNITIES: Topic = {
  key: "opportunities",
  label: "대외활동",
  title: "대외활동",
  mark: "feature.opportunities",
  line: "교내 프로그램, 공모전, 대여 공지에서 내 관심사에 맞는 것을 골라 줍니다.",
  paths: ["/opportunities"],
  open: { label: "대외활동 열기", href: "/opportunities" },
  howto: [
    {
      id: "interests",
      ask: "관심사 정하기",
      steps: ["[[관심사 설정]]을 누르고 태그를 고릅니다.", "찾고 싶은 낱말은 '키워드'에, 보기 싫은 낱말은 '제외'에 더합니다.", "[[저장]]을 누르면 모아 둔 공지를 다시 나눕니다."],
      tip: "키워드는 제목이든 본문이든 걸리면 '내 관심사'가 됩니다. 너무 넓은 낱말은 알림이 많아집니다.",
      open: { label: "관심사 설정 열기", href: "/opportunities?interests=1" },
      search: "태그 키워드 제외어 추천",
    },
    {
      id: "save",
      ask: "마음에 드는 것 담아 두기",
      text: "[[담기]]를 누르면 신청 마감이(행사 안내면 행사 날짜가) 캘린더에 들어가고 3일 전에 알려 줍니다. '담은 것만'을 누르면 담은 공지만 모아 봅니다.",
      search: "저장 찜 북마크 마감",
    },
    {
      id: "filter",
      ask: "분류로 좁혀 보기",
      text: "목록 위의 공모전, 취업·인턴, 기자재 대여 같은 분류를 누릅니다. '관심 밖'은 접혀 있으니 놓친 것이 없는지 가끔 펼쳐 보세요.",
      search: "공모전만 인턴만 대여 필터",
    },
    {
      id: "grade",
      ask: "잘못 나뉘었을 때",
      text: "공지를 열어 [[내 관심사로 표시]]나 [[관심 밖으로]]를 누릅니다. [[등급 되돌리기]]로 돌아갑니다.",
      search: "분류 틀림 고치기",
    },
    {
      id: "apply",
      ask: "지원한 것 기록하기",
      text: "공지를 열어 [[지원했어요]]를 누르고, 결과가 나오면 [[선정]]이나 [[탈락]]을 누릅니다. [[이력]]에 학기별로 남습니다.",
      open: { label: "이력 열기", href: "/opportunities?tab=history" },
      search: "지원 결과 합격 스펙 기록",
    },
    {
      id: "program",
      ask: "사업단 프로그램만 보기",
      text: "[[사업단]]을 고릅니다. 사업단 게시판과, 사업단이 학교 공지에 올린 글만 모아 둔 곳입니다.",
      open: { label: "사업단 열기", href: "/opportunities?tab=program" },
      search: "비교과 특강 교육",
    },
  ],
  auto: [
    "앱이 켜져 있으면 매일 오전 6시와 오후 6시에, 장학을 모은 다음 이어서 모읍니다.",
    "'내 관심사'에 든 새 공지만 알려 주고, 하루에 다섯 건을 넘기지 않습니다.",
  ],
  notes: ["관심사를 정하지 않으면 모든 공지를 최신순으로 보여 주고 알림은 보내지 않습니다.", "신청은 앱이 대신하지 않습니다. 공지에 적힌 방법대로 직접 내세요."],
};
