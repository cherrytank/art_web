const menuButton = document.querySelector('.menu-toggle');
const siteNav = document.querySelector('.site-nav');

// 主標題保留一般連結；手機直接顯示子項目，避免點擊連結時攔截導覽。
const navGroups = [...document.querySelectorAll('.nav-group')];
const touchNavigation = window.matchMedia('(hover: none)');
const showAllSubmenus = () => window.innerWidth <= 1050 || touchNavigation.matches;
function closeSubmenus() {
  navGroups.forEach(group => {
    group.querySelector('.submenu-toggle').setAttribute('aria-expanded', String(showAllSubmenus()));
    group.querySelector('.nav-submenu').hidden = !showAllSubmenus();
  });
}
navGroups.forEach(group => {
  const button = group.querySelector('.submenu-toggle');
  const submenu = group.querySelector('.nav-submenu');
  let pointerInside = false;
  let closeTimer;
  const cancelClose = () => { clearTimeout(closeTimer); };
  const open = () => { cancelClose(); closeSubmenus(); button.setAttribute('aria-expanded', 'true'); submenu.hidden = false; };
  // 離開某一組時只關閉該組，避免舊焦點事件關閉正在點擊的新選單。
  const close = () => {
    cancelClose();
    button.setAttribute('aria-expanded', String(showAllSubmenus()));
    submenu.hidden = !showAllSubmenus();
  };
  // 焦點在滑鼠按下時可能先變成空值；等焦點穩定後再判斷，避免吃掉 click。
  const scheduleClose = () => {
    cancelClose();
    closeTimer = setTimeout(() => {
      if (!pointerInside && !group.contains(document.activeElement)) close();
    }, 180);
  };
  button.addEventListener('focus', () => { if (!showAllSubmenus()) open(); });
  button.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown') {
      event.preventDefault(); open(); submenu.querySelector('a').focus();
    }
  });
  group.addEventListener('pointerenter', event => {
    if (event.pointerType === 'mouse') { pointerInside = true; if (!showAllSubmenus()) open(); }
  });
  group.addEventListener('pointerleave', event => {
    if (event.pointerType === 'mouse') { pointerInside = false; scheduleClose(); }
  });
  group.addEventListener('focusin', cancelClose);
  group.addEventListener('focusout', event => { if (!group.contains(event.relatedTarget)) scheduleClose(); });
  group.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.stopPropagation(); button.focus(); close(); }
  });
});
closeSubmenus();
// 只有跨越手機／桌面模式時才重設，避免瀏覽器工具列伸縮造成選單突然消失。
let expandedNavigation = showAllSubmenus();
function updateNavigationMode() {
  const next = showAllSubmenus();
  if (next !== expandedNavigation) { expandedNavigation = next; closeSubmenus(); }
}
window.addEventListener('resize', updateNavigationMode);
touchNavigation.addEventListener('change', updateNavigationMode);
document.addEventListener('click', event => { if (!event.target.closest('.nav-group')) closeSubmenus(); });

if (menuButton && siteNav) {
  // 錨點可能留在同一頁；點選後仍須收起主選單，讓目標內容露出。
  siteNav.addEventListener('click', event => {
    if (!event.target.closest('a[href]')) return;
    siteNav.classList.remove('is-open');
    menuButton.setAttribute('aria-expanded', 'false');
    closeSubmenus();
  });
  menuButton.addEventListener('click', () => {
    const isOpen = menuButton.getAttribute('aria-expanded') === 'true';
    menuButton.setAttribute('aria-expanded', String(!isOpen));
    siteNav.classList.toggle('is-open', !isOpen);
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && siteNav.classList.contains('is-open')) {
      siteNav.classList.remove('is-open');
      menuButton.setAttribute('aria-expanded', 'false');
      menuButton.focus();
    }
  });
}

const workSearch = document.querySelector('[data-work-search]');
const workSearchForm = document.querySelector('[data-work-search-form]');
const workYear = document.querySelector('[data-work-year]');
const workCards = [...document.querySelectorAll('.work-card')];
const workGrid = document.querySelector('[data-work-grid]');
const workSort = document.querySelector('[data-work-sort]');
let oldestFirst = false;
let oldestFirstCards;

function buildOldestFirstOrder() {
  // 先反轉原始列表，再依年份穩定排序，讓同年作品也能反向瀏覽。
  // 非數字編號仍排在同年最後，避免把 no142 等代碼當成年份編號。
  return [...workCards].reverse()
    .map(card => ({
      card,
      year: Number(card.dataset.year) || Infinity,
      numbered: /^\d+$/.test(card.querySelector('.work-number').textContent.trim()),
    }))
    .sort((a, b) => a.year - b.year || Number(b.numbered) - Number(a.numbered))
    .map(item => item.card);
}

function setWorkOrder(oldest) {
  if (!workSort || !workGrid || oldest === oldestFirst) return;
  oldestFirst = oldest;
  if (oldest && !oldestFirstCards) oldestFirstCards = buildOldestFirstOrder();
  workGrid.append(...(oldest ? oldestFirstCards : workCards));
  workSort.textContent = oldest ? '↑ 舊到新' : '↓ 新到舊';
  workSort.setAttribute('aria-label', oldest
    ? '目前由舊到新，切換為由新到舊'
    : '目前由新到舊，切換為由舊到新');
}

if (workSort && workGrid) {
  workSort.hidden = false;
  workSort.addEventListener('click', () => setWorkOrder(!oldestFirst));
}

function filterWorks() {
  if (!workCards.length) return;
  const query = workSearch?.value.trim().toLocaleLowerCase('zh-Hant') ?? '';
  const year = workYear?.value ?? 'all';
  let visible = 0;
  workCards.forEach((card) => {
    const matchesQuery = !query || card.dataset.search.includes(query);
    const matchesYear = year === 'all' || card.dataset.year === year;
    card.hidden = !(matchesQuery && matchesYear);
    if (!card.hidden) visible += 1;
  });
  const count = document.querySelector('[data-work-count]');
  const empty = document.querySelector('[data-work-empty]');
  if (count) count.textContent = `${visible} 件作品`;
  if (empty) empty.hidden = visible !== 0;
}

workSearch?.addEventListener('input', filterWorks);
workSearchForm?.addEventListener('submit', (event) => {
  event.preventDefault();
  filterWorks();
});
workYear?.addEventListener('change', filterWorks);

const articleFilters = [...document.querySelectorAll('[data-article-filter]')];
const articleRows = [...document.querySelectorAll('.article-row')];

articleFilters.forEach((button) => {
  button.addEventListener('click', () => {
    const category = button.dataset.articleFilter;
    articleFilters.forEach((item) => item.classList.toggle('is-active', item === button));
    articleRows.forEach((row) => {
      row.hidden = category !== 'all' && row.dataset.category !== category;
    });
  });
});

// 下拉選單連到指定分類，重新整理與分享網址時仍保留分類。
const requestedCategory = new URLSearchParams(location.search).get('category');
articleFilters.find(button => button.dataset.articleFilter === requestedCategory)?.click();

const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// Remember the actual source (including an exhibition) rather than jumping to
// the beginning of the works/articles index. Storage is optional in private mode.
function readVisit(key) {
  try { return JSON.parse(sessionStorage.getItem(key) || 'null'); } catch { return null; }
}
document.querySelectorAll('.work-card a, .article-row a').forEach((link) => {
  link.addEventListener('click', () => {
    const card = link.closest('article');
    const visit = {
      url: `${location.pathname}${location.search}#${card.id}`,
      search: workSearch?.value || '', year: workYear?.value || 'all',
      oldestFirst,
      category: document.querySelector('[data-article-filter].is-active')?.dataset.articleFilter || 'all',
    };
    try {
      sessionStorage.setItem(`return:${new URL(link.href).pathname}`, JSON.stringify(visit));
      sessionStorage.setItem(`list:${location.pathname}`, JSON.stringify(visit));
    } catch { /* Browsing still works with the static anchor fallback. */ }
  });
});
const returnLink = document.querySelector('[data-return-link]');
const visit = readVisit(`return:${location.pathname}`);
if (returnLink && visit?.url) {
  const url = new URL(visit.url, location.origin);
  if (url.origin === location.origin && /\/(works|writings|exhibitions)\//.test(url.pathname)) {
    returnLink.href = url.href;
    if (url.pathname.includes('/exhibitions/')) returnLink.textContent = '← 返回展出作品';
  }
}
function restoreList() {
  if (!location.hash) return;
  const saved = readVisit(`list:${location.pathname}`);
  if (saved && saved.url.endsWith(location.hash)) {
    if (workSearch) workSearch.value = saved.search;
    if (workYear) workYear.value = saved.year;
    setWorkOrder(saved.oldestFirst === true);
    filterWorks();
    articleFilters.find(button => button.dataset.articleFilter === saved.category)?.click();
  }
  const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (target?.matches('.work-card, .article-row')) {
    requestAnimationFrame(() => target.scrollIntoView({block: 'start', behavior: 'instant'}));
  }
}
window.addEventListener('pageshow', restoreList);

document.querySelectorAll('[data-gallery]').forEach((gallery) => {
  const track = gallery.querySelector('[data-gallery-track]');
  const slides = track ? [...track.children] : [];
  const current = gallery.querySelector('[data-gallery-current]');
  const previous = gallery.querySelector('[data-gallery-prev]');
  const next = gallery.querySelector('[data-gallery-next]');
  if (!track || slides.length < 2) return;

  let activeIndex = 0;
  let scheduled = false;

  const updateStatus = () => {
    activeIndex = Math.max(0, Math.min(slides.length - 1, Math.round(track.scrollLeft / track.clientWidth)));
    if (current) current.textContent = String(activeIndex + 1);
    scheduled = false;
  };

  const show = (index) => {
    const destination = (index + slides.length) % slides.length;
    track.scrollTo({
      left: destination * track.clientWidth,
      behavior: prefersReducedMotion ? 'auto' : 'smooth',
    });
  };

  previous?.addEventListener('click', () => show(activeIndex - 1));
  next?.addEventListener('click', () => show(activeIndex + 1));
  track.addEventListener('scroll', () => {
    if (!scheduled) {
      scheduled = true;
      window.requestAnimationFrame(updateStatus);
    }
  }, { passive: true });
  gallery.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft') show(activeIndex - 1);
    if (event.key === 'ArrowRight') show(activeIndex + 1);
  });
});

const lightboxDialog = document.querySelector('[data-lightbox-dialog]');
const lightboxMedia = lightboxDialog?.querySelector('[data-lightbox-media]');
const lightboxCaption = lightboxDialog?.querySelector('[data-lightbox-caption]');
const lightboxClose = lightboxDialog?.querySelector('[data-lightbox-close]');
let activeLightboxTrigger = null;

function closeLightbox() {
  if (lightboxDialog?.open) lightboxDialog.close();
}

let lightboxGroup = [];
function openLightbox(trigger) {
  const group = trigger.closest('.exhibition-photo-grid, .exhibition-works-grid, [data-gallery]');
  lightboxGroup = group ? [...group.querySelectorAll('img[data-lightbox-src]')] : [trigger];
  lightboxDialog?.querySelectorAll('[data-step]').forEach(button => {
    button.hidden = lightboxGroup.length < 2;
  });
  if (!lightboxDialog || !lightboxMedia || !lightboxCaption) return;
  activeLightboxTrigger = trigger;
  const enlargedImage = document.createElement('img');
  enlargedImage.className = 'image-lightbox-image';
  enlargedImage.src = trigger.dataset.lightboxSrc;
  enlargedImage.alt = trigger.alt || '';
  enlargedImage.title = '點擊關閉';
  enlargedImage.addEventListener('click', closeLightbox);
  lightboxMedia.replaceChildren(enlargedImage);
  lightboxCaption.textContent = trigger.alt || '';
  document.body.classList.add('lightbox-open');
  if (!lightboxDialog.open) {
    lightboxDialog.showModal();
    lightboxClose?.focus();
  }
}

function stepLightbox(direction) {
  if (lightboxGroup.length < 2) return;
  const index = lightboxGroup.indexOf(activeLightboxTrigger);
  openLightbox(lightboxGroup[(index + direction + lightboxGroup.length) % lightboxGroup.length]);
}
lightboxDialog?.querySelectorAll('[data-step]').forEach(button => {
  button.addEventListener('click', () => stepLightbox(Number(button.dataset.step)));
});
lightboxDialog?.addEventListener('keydown', event => {
  if (event.key === 'ArrowRight') stepLightbox(1);
  if (event.key === 'ArrowLeft') stepLightbox(-1);
});
let swipeStart;
lightboxMedia?.addEventListener('touchstart', event => {
  swipeStart = event.touches.length === 1 ? event.touches[0] : null;
}, { passive: true });
lightboxMedia?.addEventListener('touchend', event => {
  if (!swipeStart || lightboxGroup.length < 2) return;
  const dx = event.changedTouches[0].clientX - swipeStart.clientX;
  const dy = event.changedTouches[0].clientY - swipeStart.clientY;
  swipeStart = null;
  if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) {
    event.preventDefault();
    stepLightbox(dx < 0 ? 1 : -1);
  }
}, { passive: false });

document.querySelectorAll('img[data-lightbox-src]').forEach((image) => {
  image.addEventListener('click', () => openLightbox(image));
  image.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    openLightbox(image);
  });
});

lightboxClose?.addEventListener('click', closeLightbox);
lightboxDialog?.addEventListener('click', (event) => {
  if (event.target === lightboxDialog) closeLightbox();
});
lightboxDialog?.addEventListener('close', () => {
  document.body.classList.remove('lightbox-open');
  lightboxMedia?.replaceChildren();
  activeLightboxTrigger?.focus();
  activeLightboxTrigger = null;
});

const revealSelector = [
  '.page-hero > div',
  '.page-hero > img',
  '.about-intro',
  '.about-portrait',
  '.about-timeline',
  '.philosophy > *',
  '.statement-copy',
  '.catalog-tools',
  '.work-card',
  '.work-detail-grid > *',
  '.section-heading',
  '.current-exhibition-card',
  '.exhibition-row',
  '.exhibition-detail-hero > *',
  '.exhibition-prose',
  '.exhibition-poster',
  '.exhibition-photo-grid > *',
  '.exhibition-works-grid > *',
  '.exhibition-information > *',
  '.class-hero-copy',
  '.course-layout > *',
  '.filter-tabs',
  '.article-row',
  '.article-header > *',
  '.article-body > *',
  '.contact-intro > *',
  '.contact-links > *',
  '.inquiry-grid > *',
  '.contact-signature',
].join(',');

const revealItems = [...document.querySelectorAll(revealSelector)];
revealItems.forEach((item, index) => {
  item.classList.add('reveal');
  item.style.setProperty('--reveal-delay', `${(index % 5) * 70}ms`);
});

if (prefersReducedMotion || !('IntersectionObserver' in window)) {
  revealItems.forEach((item) => item.classList.add('is-visible'));
} else {
  const revealObserver = new IntersectionObserver((entries, observer) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add('is-visible');
        observer.unobserve(entry.target);
      }
    });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });

  revealItems.forEach((item) => revealObserver.observe(item));
}

const topButton = document.querySelector('.back-to-top');
if (topButton) {
  const updateTopButton = () => { topButton.hidden = window.scrollY < 320; };
  window.addEventListener('scroll', updateTopButton, { passive: true });
  window.addEventListener('pageshow', updateTopButton);
  updateTopButton();
  topButton.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: prefersReducedMotion ? 'instant' : 'smooth' });
  });
}
