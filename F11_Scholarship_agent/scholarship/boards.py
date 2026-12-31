"""게시판 하나를 읽는 절차 — F11·F12 의 collect_source 가 같이 쓴다. 무엇을 모을지(장학 / 그 나머지)는 각자 고른다.

  list_posts   목록. 며칠 만에 앱을 켰으면 지난번 수집한 날까지 거슬러 올라간다 — 두 쪽만 보면 학교 전체 공지(하루 10건 넘게)는 그 사이 글을 놓친다
  pick         상세를 받을 글 — 처음 보는 글 · 최근 글 다시 보기(수정 여부) · 예전 판으로 읽어 못 읽은 글
  read_posts   상세를 하나씩 받아 저장을 맡긴다. 글 하나가 안 되는 것은 넘기고, 게시판이 통째로 안 되는 것은 실패로 알린다

홈페이지 모양이 바뀌면 오류 없이 '새 글 0건' 이나 '빈 글' 로 보이기 쉽다 — 둘 다 형식 변경(FormatChanged)으로 다룬다 (2026-12-31).
"""
from __future__ import annotations

import math
import traceback
from datetime import date, timedelta
from typing import Callable, Optional

from . import attachments, config as C
from .sources.base import FormatChanged, Lost, Post, SourceError
from .textutil import to_date

MAY_BE_EMPTY = ("events", "coss_apply")      # 진행 중인 것만 보여 주는 목록 — 비어 있어도 고장이 아니고, 적힌 날짜도 올린 날이 아니다


def host_key(cfg: dict) -> str:
    """같은 게시판이면 같은 글 id 가 되게 — 'www:70601' · 'aisw:937224' · 'aicoss:4117' · 'ile:division-notice-11049'."""
    if cfg.get("site"):
        return cfg["site"]
    host = cfg["base"].split("//", 1)[-1].split("/")[0]
    return host.split(".")[0] if not host.startswith("jnu.") else host.split(".")[1]


def _pages_back(posts: list[Post], pages: int, since: date, today: date) -> int:
    """지난번 수집한 날까지 보려면 몇 쪽이 필요한가 — 지금 받은 목록의 하루 글 수로 어림한다."""
    last: dict[str, date] = {}
    for p in posts:                                         # 목록 순서대로 — 게시판마다(원천 하나가 여럿을 읽기도 한다) 맨 끝 글의 날짜
        d = to_date(p.posted_at)
        if d and not p.pinned:
            last[p.native_id.rpartition("-")[0]] = d
    need = pages
    for d in last.values():
        if d >= since:
            need = max(need, pages + 1, math.ceil(pages * (today - since).days / max(1, (today - d).days)) + 1)
    return min(need, max(pages, C.GAP_LIST_PAGES))


def list_posts(mod, cfg: dict, http, pages: int, *, known: dict, last_ok: Optional[str],
               today: Optional[date] = None) -> tuple[list[Post], bool]:
    """(목록, 거슬러 올라갔는가). 모아 둔 글이 있는 게시판의 목록이 통째로 비면 형식이 바뀐 것이다."""
    posts = mod.list_posts(cfg, http, pages)
    if cfg["kind"] in MAY_BE_EMPTY:
        return posts, False
    if not posts and known:
        raise FormatChanged("목록은 열렸는데 글이 하나도 없습니다")
    since = to_date(last_ok)
    need = _pages_back(posts, pages, since, today or date.today()) if since else pages
    if need > pages:
        posts = mod.list_posts(cfg, http, need)
    return posts, need > pages


def _empty(row) -> bool:
    """본문을 못 읽은 채 저장된 공지 — 다시 볼 차례를 먼저 준다."""
    return not (row["body"] or "").strip() and not (row["attach_text"] or "").strip() and not row["image_only"]


def pick(posts: list[Post], known: dict, hk: str, ver: int, *, limit: int, recheck_days: int, recheck_max: int,
         reread_max: int, body_short: Optional[int] = None, today: Optional[date] = None) -> tuple[list[Post], list[Post], list[Post]]:
    """(새 글, 다시 볼 글, 다시 읽을 글)."""
    old = lambda p: known.get(f"{hk}:{p.native_id}")          # noqa: E731
    new = [p for p in posts if old(p) is None][:limit]
    recent = (today or date.today()) - timedelta(days=recheck_days)
    recheck = [p for p in posts if old(p) is not None and to_date(p.posted_at) and to_date(p.posted_at) >= recent]
    recheck = sorted(recheck, key=lambda p: not _empty(old(p)))[:recheck_max]
    reread = [p for p in posts if old(p) is not None and p not in recheck
              and attachments.needs_reread(old(p), ver, body_short)][:reread_max]
    return new, recheck, reread


def read_posts(mod, cfg: dict, http, posts: list[Post], known: dict, hk: str, save: Callable[[Post], Optional[str]],
               log: Callable[[str], None]) -> dict:
    """posts 의 상세를 차례로 받아 save(글) 에 맡긴다. save 는 new·changed·same, 모으지 않을 글이면 None 을 돌려준다.
    - 접속이 MAX_LOST 번 잇달아 안 되거나, 받은 것이 하나도 없이 둘 넘게 실패하면 그 게시판의 실패로 알린다
    - 본문이 비어 오면 예전에 읽어 둔 내용을 덮지 않는다. 받은 글이 모두 비었으면 형식 변경이다"""
    counts = {"new": 0, "changed": 0}
    read = failed = lost = 0
    empty: list[Post] = []
    for p in posts:
        try:
            p = mod.fetch_detail(p, cfg, http)
            lost = 0
            if not (p.body.strip() or p.images or p.attachments):
                outside = p.extra.get("external") or p.extra.get("login")      # 다른 사이트 글 · 로그인해야 보이는 글 — 제목만 남긴다
                old = known.get(f"{hk}:{p.native_id}")
                if not outside:
                    empty.append(p)
                    continue
                if old is not None and not _empty(old):
                    read += 1
                    continue
            res = save(p)
        except Exception as e:                   # noqa: BLE001 — 글 하나 실패로 원천 전체를 버리지 않는다
            failed += 1
            log(f"  ! [{cfg['key']}] 상세 실패 {p.url}: {type(e).__name__}: {e}")
            if isinstance(e, Lost):
                lost += 1
                if lost >= C.MAX_LOST:
                    raise
            elif not isinstance(e, SourceError):
                log(traceback.format_exc(limit=3))
            continue
        read += 1
        if res in counts:
            counts[res] += 1
    if not read and len(empty) >= 2:
        raise FormatChanged("글은 열렸는데 내용이 없습니다")
    if not read and not empty and failed >= 2:
        raise SourceError(f"글 {failed}건을 하나도 받지 못했습니다")
    for p in empty:
        old = known.get(f"{hk}:{p.native_id}")
        if old is None or _empty(old):
            res = save(p)
            if res in counts:
                counts[res] += 1
    return counts
