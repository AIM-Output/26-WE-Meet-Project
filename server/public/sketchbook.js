/* 스케치북 — 넓은 화면에서는 넘기는 책, 좁은 화면에서는 옆으로 미는 낱장.
   쪽 순서는 index.html 의 .leaf(종이 한 장 = 앞쪽·뒤쪽) 순서 그대로다. 장 수는 여기서 세지 않고 HTML 에서 읽는다.
   이 파일이 없어도 페이지는 낱장 모드로 읽힌다. */
(() => {
  const root = document.documentElement;
  root.classList.add('js');

  const TURN = 560;
  const TURN_FAST = 420;
  const STAGGER = 80;
  // 들어올 때 한 번: 맨 뒤 면을 잠깐(hold) 보여 준 뒤, 종이가 차례로 되넘어와 첫 면에 닿는다.
  // total 은 첫 종이가 뜨는 순간부터 마지막 종이가 내려앉기까지, turn 은 종이 한 장이 넘어가는 시간.
  // 종이 사이 간격은 장 수에 맞춰 계산하므로 장이 늘어도 전체 시간은 그대로다
  const INTRO = { total: 2000, turn: 800, hold: 300 };

  const start = () => {
    const book = document.querySelector('[data-book]');
    if (!book) return;

    const leaves = [...book.querySelectorAll('.leaf')];
    const pages = [...book.querySelectorAll('.page:not(.page--blank)')];
    const edges = [...book.querySelectorAll('[data-edge]')];
    const pager = document.querySelector('[data-pager]');
    const prevButton = document.querySelector('[data-prev]');
    const nextButton = document.querySelector('[data-next]');
    const rail = document.querySelector('[data-rail]');
    const live = document.querySelector('[data-live]');

    const wide = matchMedia('(min-width: 960px)');
    const calm = matchMedia('(prefers-reduced-motion: reduce)');
    const lastSpread = leaves.length - 1;
    const spreadOf = (pageIndex) => Math.floor(pageIndex / 2) + 1;
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

    let mode = '';
    let spread = 1; // 책: 지금 펼친 면 (1 = 표지 안쪽 + 첫 그림)
    let pageIndex = 0; // 낱장: 지금 가운데 있는 쪽
    let observer = null;
    let inkTimer = 0;
    let introTimer = 0;

    // 펜으로 그려지는 순서 — 선마다 번호를 매기고 길이를 1로 맞춘다(CSS 의 ink-draw 가 쓴다)
    for (const group of book.querySelectorAll('.ink')) {
      group.querySelectorAll('path').forEach((path, order) => {
        path.setAttribute('pathLength', '1');
        path.style.setProperty('--k', String(order));
      });
    }
    const ink = (page) => {
      // 첫 진입 넘김 동안 이미 그림이 보이고 있던 쪽은 다시 그리지 않는다
      const showing = book.classList.contains('is-intro') && !page.classList.contains('is-arriving');
      if (showing && !page.classList.contains('is-inked')) page.classList.add('is-instant');
      page.classList.add('is-inked');
    };

    // 책 아래로 나온 색인표 — 쪽마다 하나, 누르면 그 쪽을 편다. 그림은 그 쪽 제목 옆의 것을 그대로 베끼고(표지는 로고),
    // 이름은 data-title 에서 가져온다. 그래서 쪽을 더해도 여기는 고칠 것이 없다
    const logo = document.querySelector('.brand img');
    const tabs = pages.map((page, i) => {
      const state = page.querySelector('.plate__state')?.textContent;
      const tab = document.createElement('button');
      tab.type = 'button';
      tab.className = state ? 'pager__tab pager__tab--draft' : 'pager__tab';
      const name = document.createElement('span');
      name.className = 'pager__name';
      name.textContent = state ? `${page.dataset.title} (${state})` : page.dataset.title;
      tab.append((page.querySelector('.mark') ?? logo).cloneNode(true), name);
      tab.addEventListener('click', () => (mode === 'book' ? goSpread(spreadOf(i)) : goPage(i)));
      return tab;
    });
    rail.replaceChildren(...tabs);

    const shown = () => (mode === 'book' ? [2 * spread - 2, 2 * spread - 1] : [pageIndex]);

    const render = () => {
      const on = shown();
      const atStart = on[0] === 0;
      const atEnd = on[on.length - 1] === pages.length - 1;
      // Tab 키로는 펼친 쪽의 것 하나만 들른다. 거기서 ← → 로 장을 넘기면 초점도 따라간다
      const focused = tabs.indexOf(document.activeElement);
      tabs.forEach((tab, i) => {
        const open = on.includes(i);
        tab.classList.toggle('is-on', open);
        if (open) tab.setAttribute('aria-current', 'true');
        else tab.removeAttribute('aria-current');
        tab.tabIndex = i === on[0] ? 0 : -1;
      });
      if (focused >= 0 && !on.includes(focused)) tabs[on[0]].focus({ preventScroll: true });
      prevButton.disabled = atStart;
      nextButton.disabled = atEnd;
      for (const edge of edges) {
        edge.hidden = mode !== 'book' || (edge.dataset.edge === 'prev' ? atStart : atEnd);
      }
      const numbers = on.map((i) => i + 1).join(', ');
      const titles = on.map((i) => pages[i].dataset.title).join(', ');
      live.textContent = `${pages.length}쪽 가운데 ${numbers}쪽. ${titles}`;
    };

    // ---------- 책 ----------
    // pace: 넘기는 빠르기를 따로 줄 때. quiet: 면을 놓기만 하고 그리기·안내는 하지 않을 때(첫 진입의 맨 뒤 면)
    const applyBook = (from, { pace = null, quiet = false } = {}) => {
      const changed = leaves.filter((leaf, i) => leaf.classList.contains('is-flipped') !== i < spread);
      const animated = book.classList.contains('is-ready') && !calm.matches;
      const forward = spread >= from;
      const duration = pace?.turn ?? (changed.length > 1 ? TURN_FAST : TURN);
      const stagger = pace?.stagger ?? STAGGER;

      // 빠르기(--turn)와 차례(--d)는 이번에 넘길 종이에만 적는다 — 다른 종이의 값까지 바꾸면,
      // 아직 넘어가는 중이거나 차례를 기다리던 종이의 그늘이 엉뚱한 때에 진다
      changed.forEach((leaf, order) => {
        // 앞으로 넘길 때는 위에 있는 종이부터, 되넘길 때는 마지막에 넘긴 종이부터
        const step = forward ? order : changed.length - 1 - order;
        leaf.style.setProperty('--turn', `${duration}ms`);
        leaf.style.setProperty('--d', `${step * stagger}ms`);
        if (animated) leaf.classList.add('is-turning');
      });
      leaves.forEach((leaf, i) => leaf.classList.toggle('is-flipped', i < spread));

      // 지금 펼친 두 쪽만 조작·읽기 대상이다
      pages.forEach((page, i) => {
        page.inert = spreadOf(i) !== spread;
      });

      clearTimeout(inkTimer);
      if (quiet) return;
      // 마지막 종이가 세워지는 순간(넘김의 절반)부터 그리기 시작한다
      const wait = animated && changed.length ? (changed.length - 1) * stagger + duration * 0.5 : 0;
      inkTimer = setTimeout(() => shown().forEach((i) => ink(pages[i])), wait);
      render();
    };

    // ---------- 첫 진입: 맨 뒤 면에서 첫 면까지 되넘어오기 ----------
    const endIntro = () => {
      clearTimeout(introTimer);
      if (!book.classList.contains('is-intro')) return;
      // 지금 펼쳐진 쪽은 그림이 이미 보이고 있었다 — 그려진 것으로 쳐 두어야 사라졌다가 다시 그려지지 않는다
      if (mode === 'book') for (const i of shown()) ink(pages[i]);
      book.classList.remove('is-intro');
      for (const page of pages) page.classList.remove('is-arriving');
    };

    // 떠 있는 종이가 더 없으면 첫 진입 넘김을 끝낸다. 타이머로 재지 않는 까닭: 화면이 버벅이면 넘김이 늦게 시작해
    // 타이머보다 늦게 끝나고, 도중에 사용자가 넘기면 끝나는 때가 달라진다
    const settleIntro = () => {
      if (book.classList.contains('is-intro') && !book.querySelector('.is-turning')) endIntro();
    };

    const playIntro = () => {
      if (mode !== 'book') return endIntro();
      // 종이가 내려앉았다는 신호가 오지 않는 브라우저에서도 끝은 낸다
      introTimer = setTimeout(endIntro, INTRO.total + 4000);
      // 기다리는 사이에 사용자가 먼저 넘겼으면 되넘기지 않는다 — 그 넘김이 내려앉을 때 끝난다
      if (spread !== lastSpread) return settleIntro();
      const from = spread;
      spread = 1;
      pageIndex = 0;
      for (const i of shown()) pages[i].classList.add('is-arriving');
      const count = from - spread; // 넘어올 종이 수
      const stagger = count > 1 ? Math.round((INTRO.total - INTRO.turn) / (count - 1)) : 0;
      applyBook(from, { pace: { turn: INTRO.turn, stagger } });
    };

    const goSpread = (target, { remember = true } = {}) => {
      const next = clamp(target, 1, lastSpread);
      if (next === spread) return;
      const from = spread;
      spread = next;
      pageIndex = 2 * spread - 2;
      applyBook(from);
      if (remember) history.replaceState(null, '', `#${pages[pageIndex].id}`);
    };

    // ---------- 낱장 ----------
    const goPage = (target, smooth = true) => {
      const page = pages[clamp(target, 0, pages.length - 1)];
      book.scrollTo({
        left: page.offsetLeft - (book.clientWidth - page.offsetWidth) / 2,
        behavior: smooth && !calm.matches ? 'smooth' : 'instant',
      });
    };

    const watchStrip = () => {
      observer = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (!entry.isIntersecting) continue;
            ink(entry.target);
            if (entry.intersectionRatio >= 0.6) {
              pageIndex = pages.indexOf(entry.target);
              render();
            }
          }
        },
        { root: book, threshold: [0.2, 0.6] },
      );
      pages.forEach((page) => observer.observe(page));
    };

    const step = (direction) => {
      if (mode === 'book') goSpread(spread + direction);
      else goPage(pageIndex + direction);
    };

    // ---------- 책 ↔ 낱장 ----------
    const setMode = () => {
      const next = wide.matches ? 'book' : 'strip';
      if (next === mode) return;
      const firstTime = mode === '';
      mode = next;

      if (mode === 'book') {
        observer?.disconnect();
        observer = null;
        // 처음 들어왔고, 특정 쪽을 가리키는 주소가 아니고, 움직임을 줄이라는 설정이 아니면 맨 뒤 면에서 시작한다
        const intro = firstTime && pageIndex === 0 && lastSpread > 1 && !calm.matches;
        spread = intro ? lastSpread : spreadOf(pageIndex);
        book.classList.remove('is-ready');
        book.classList.add('is-book');
        book.classList.toggle('is-intro', intro);
        book.scrollLeft = 0;
        book.style.setProperty('--n', String(leaves.length));
        leaves.forEach((leaf, i) => {
          leaf.style.setProperty('--i', String(i));
          leaf.classList.remove('is-turning');
        });
        applyBook(spread, { quiet: intro });
        // 처음 펼친 상태는 넘김 없이 놓고, 그다음부터 넘긴다
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            book.classList.add('is-ready');
            if (intro) introTimer = setTimeout(playIntro, INTRO.hold);
          }),
        );
      } else {
        clearTimeout(inkTimer);
        endIntro();
        book.classList.remove('is-book', 'is-ready');
        leaves.forEach((leaf) => leaf.classList.remove('is-flipped', 'is-turning'));
        pages.forEach((page) => {
          page.inert = false;
        });
        pageIndex = 2 * spread - 2;
        watchStrip();
        if (pageIndex > 0) goPage(pageIndex, false);
        render();
      }
    };

    // ---------- 조작 ----------
    prevButton.addEventListener('click', () => step(-1));
    nextButton.addEventListener('click', () => step(1));
    for (const edge of edges) {
      edge.addEventListener('click', () => step(edge.dataset.edge === 'prev' ? -1 : 1));
    }

    const landed = (leaf) => {
      leaf.classList.remove('is-turning');
      settleIntro();
    };
    const turnOf = (event) => (event.propertyName === 'transform' && event.target.classList.contains('leaf') ? event.target : null);

    book.addEventListener('transitionend', (event) => {
      const leaf = turnOf(event);
      if (leaf) landed(leaf);
    });
    // 차례를 기다리던 종이를 제자리에 두게 되면(여러 장이 넘어가는 중에 다시 넘겼을 때) 전환이 취소만 되고
    // 끝났다는 신호는 오지 않는다. 방향만 바뀐 종이는 새 전환이 이어받았으므로 그대로 둔다
    book.addEventListener('transitioncancel', (event) => {
      const leaf = turnOf(event);
      if (leaf && !leaf.getAnimations?.().some((animation) => animation.transitionProperty === 'transform')) landed(leaf);
    });

    // ← → 로 넘긴다. 글자를 치는 중이 아닐 때, 초점이 책 근처이거나 아무 데도 없을 때만
    const stage = book.closest('.stage');
    document.addEventListener('keydown', (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const target = event.target;
      const free = target === document.body || stage.contains(target);
      if (!free || target.closest?.('input, textarea, select, [contenteditable]')) return;
      if (event.key === 'ArrowRight') step(1);
      else if (event.key === 'ArrowLeft') step(-1);
      else return;
      event.preventDefault();
    });

    // 터치로 책을 쓸어 넘기기 (낱장 모드는 브라우저의 가로 스크롤이 한다)
    let touch = null;
    book.addEventListener('pointerdown', (event) => {
      touch = mode === 'book' && event.pointerType !== 'mouse' ? { id: event.pointerId, x: event.clientX, y: event.clientY } : null;
    });
    book.addEventListener('pointerup', (event) => {
      if (!touch || touch.id !== event.pointerId) return;
      const dx = event.clientX - touch.x;
      const dy = event.clientY - touch.y;
      touch = null;
      if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.5) step(dx < 0 ? 1 : -1);
    });
    book.addEventListener('pointercancel', () => {
      touch = null;
    });

    // 주소의 #쪽id(#calendar …) · 뒤로 가기 · 페이지 안의 # 링크 → 그 장을 편다.
    // 낱장 모드에서는 브라우저가 알아서 그 쪽으로 민다.
    const pageOfHash = (hash) => pages.findIndex((page) => `#${page.id}` === decodeURIComponent(hash));
    const openHash = (hash) => {
      const index = pageOfHash(hash);
      if (index >= 0 && mode === 'book') goSpread(spreadOf(index), { remember: false });
    };
    addEventListener('hashchange', () => openHash(location.hash));
    document.addEventListener('click', (event) => {
      const link = event.target.closest?.('a[href^="#"]');
      if (link) openHash(link.getAttribute('href'));
    });

    wide.addEventListener('change', setMode);

    const first = pageOfHash(location.hash);
    if (first > 0) pageIndex = first;
    pager.hidden = false;
    setMode();
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
