const topBar = document.getElementById('top-bar');
const brandBtn = document.getElementById('brand-btn');
const scrollHint = document.getElementById('scroll-hint');
const galleryPage = document.getElementById('gallery-page');
const gallery = document.getElementById('gallery');
const lightbox = document.getElementById('lightbox');
const lbStage = document.getElementById('lb-stage');
const lbPlaceholder = document.getElementById('lb-placeholder');
const lbImgs = [document.getElementById('lb-img-a'), document.getElementById('lb-img-b')];
const lbMeta = document.getElementById('lb-meta');
const lbCounter = document.getElementById('lb-counter');
const lbClose = document.getElementById('lb-close');
const lbPrev = document.getElementById('lb-prev');
const lbNext = document.getElementById('lb-next');
const impressum = document.getElementById('impressum');
const impressumOpen = document.getElementById('impressum-open');
const impressumClose = document.getElementById('impressum-close');

const GRID_SIZES = '(max-width: 639px) 33vw, 316px';

let photos = [];
let manifestPromise = null;
let activeIndex = -1;
let activeSlot = 0;
let navToken = 0;
let closeToken = 0;
let closing = false;
let entered = false;
let transitionLockUntil = 0;
let scrollArmed = false;
let observer = null;
let landTouchY = 0;
let touchStartX = 0;
let touchStartY = 0;
let dragAxis = null;
let dragDy = 0;
let lastTrigger = null;
let pushedHistory = false;
let supportsAvif = false;
const decodedCache = new Map();
const decodedReady = new Set();

(function detectAvif() {
  const probe = new Image();
  probe.onload = () => { supportsAvif = probe.width === 1; };
  probe.src = 'data:image/avif;base64,AAAAIGZ0eXBhdmlmAAAAAGF2aWZtaWYxbWlhZk1BMUIAAADybWV0YQAAAAAAAAAoaGRscgAAAAAAAAAAcGljdAAAAAAAAAAAAAAAAGxpYmF2aWYAAAAADnBpdG0AAAAAAAEAAAAeaWxvYwAAAABEAAABAAEAAAABAAABGgAAAB0AAAAoaWluZgAAAAAAAQAAABppbmZlAgAAAAABAABhdjAxQ29sb3IAAAAAamlwcnAAAABLaXBjbwAAABRpc3BlAAAAAAAAAAEAAAABAAAAEHBpeGkAAAAAAwgICAAAAAxhdjFDgQ0MAAAAABNjb2xybmNseAACAAIAAYAAAAAXaXBtYQAAAAAAAAABAAEEAQKDBAAAACVtZGF0EgAKCBgANogQEAwgMg8f8D///8WfhwB8+ErK42A=';
})();

function fullUrl(item) {
  return (supportsAvif && item.fullAvif) ? item.fullAvif : item.full;
}

function syncHash(id, push) {
  const hash = id ? `#${encodeURIComponent(id)}` : '';
  const next = hash || `${window.location.pathname}${window.location.search}`;
  if (hash === window.location.hash) return;
  if (push) {
    history.pushState({ lightbox: true }, '', next);
    pushedHistory = true;
  } else {
    history.replaceState(id ? { lightbox: true } : null, '', next);
  }
}

function loadTileImage(tile, priority) {
  const img = tile.querySelector('img');
  if (!img || img.dataset.loaded) return;
  img.dataset.loaded = '1';
  if (priority) img.fetchPriority = priority;
  const reveal = () => img.classList.add('is-loaded');
  img.addEventListener('load', () => {
    if (img.decode) {
      img.decode().then(reveal, reveal);
    } else {
      reveal();
    }
  }, { once: true });

  tile.querySelectorAll('source').forEach((source) => {
    source.sizes = GRID_SIZES;
    if (source.dataset.srcset) source.srcset = source.dataset.srcset;
  });
  img.sizes = GRID_SIZES;
  if (img.dataset.srcset) img.srcset = img.dataset.srcset;
  img.src = img.dataset.src;
}

function armScrollLoading() {
  const tiles = gallery.querySelectorAll('.tile');
  if (scrollArmed || !tiles.length) return;
  scrollArmed = true;

  observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const idx = Number(entry.target.dataset.index || 0);
      loadTileImage(entry.target, idx < 9 ? 'high' : 'low');
      observer.unobserve(entry.target);
    }
  }, { rootMargin: '240px 0px' });

  tiles.forEach((tile) => observer.observe(tile));
}

function renderError() {
  scrollArmed = false;
  if (gallery.querySelector('.tile')) return;
  gallery.replaceChildren();
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'gallery-error';
  btn.setAttribute('role', 'status');
  btn.textContent = "couldn't load photos — retry";
  btn.addEventListener('click', () => {
    gallery.replaceChildren();
    ensureManifest().then(() => armScrollLoading());
  });
  gallery.appendChild(btn);
}

function ensureManifest() {
  if (!manifestPromise) {
    manifestPromise = fetch('photos.json')
      .then((res) => {
        if (!res.ok) throw new Error(res.statusText);
        return res.json();
      })
      .then((data) => {
        photos = Array.isArray(data) ? data : [];
        renderGrid();
      })
      .catch(() => {
        manifestPromise = null;
        renderError();
      });
  }
  return manifestPromise;
}

function enterGallery() {
  if (entered) return;
  entered = true;
  transitionLockUntil = Date.now() + 850;
  const fromHint = document.activeElement === scrollHint;
  scrollHint.inert = true;
  galleryPage.inert = false;
  brandBtn.disabled = false;
  document.body.classList.remove('is-landing');
  document.body.classList.add('is-gallery');
  window.scrollTo(0, 0);
  if (fromHint) brandBtn.focus({ preventScroll: true });
  ensureManifest().then(() => armScrollLoading());
}

function openFromHash(fromPop = false) {
  const raw = window.location.hash.slice(1);
  if (!raw) return;
  let id = raw;
  try { id = decodeURIComponent(raw); } catch {}
  enterGallery();
  ensureManifest().then(() => {
    const idx = photos.findIndex((p) => p.id === id);
    if (idx === -1) return;
    if (fromPop && history.state && history.state.lightbox) pushedHistory = true;
    const tile = gallery.querySelector(`.tile[data-index="${idx}"]`);
    openLightbox(idx, tile, false);
  });
}

function onLandingWheel(event) {
  if (!entered) {
    if (event.deltaY > 4) {
      event.preventDefault();
      enterGallery();
    }
    return;
  }
  if (Date.now() < transitionLockUntil) {
    event.preventDefault();
  } else {
    window.removeEventListener('wheel', onLandingWheel, { passive: false });
  }
}

function onLandingTouchStart(event) {
  if (entered) return;
  landTouchY = event.touches[0].clientY;
}

function onLandingTouchMove(event) {
  if (!entered) {
    if (landTouchY - event.touches[0].clientY > 14) {
      event.preventDefault();
      enterGallery();
    }
    return;
  }
  if (Date.now() < transitionLockUntil) {
    event.preventDefault();
  } else {
    window.removeEventListener('touchstart', onLandingTouchStart);
    window.removeEventListener('touchmove', onLandingTouchMove, { passive: false });
  }
}

function onGalleryScroll() {
  if (!entered) return;
  topBar.classList.toggle('is-scrolled', window.scrollY > 8);
}

function preloadImage(url, priority) {
  if (decodedCache.has(url)) return decodedCache.get(url);
  const promise = new Promise((resolve) => {
    const img = new Image();
    img.decoding = 'async';
    if (priority) img.fetchPriority = priority;
    img.onload = () => {
      const done = () => {
        decodedReady.add(url);
        resolve(true);
      };
      if (img.decode) {
        img.decode().then(done, done);
      } else {
        done();
      }
    };
    img.onerror = () => {
      decodedCache.delete(url);
      resolve(false);
    };
    img.src = url;
  });
  decodedCache.set(url, promise);
  return promise;
}

function preloadNeighbors(index) {
  [-1, 1, 2].forEach((delta) => {
    const item = photos[(index + delta + photos.length) % photos.length];
    if (item) preloadImage(fullUrl(item), 'low');
  });
}

function swapLightboxImage(url, alt, token) {
  const nextSlot = activeSlot ^ 1;
  const nextImg = lbImgs[nextSlot];
  const prevImg = lbImgs[activeSlot];
  nextImg.src = url;
  nextImg.alt = alt;
  requestAnimationFrame(() => {
    if (token !== navToken || !lightbox.open) return;
    nextImg.classList.add('is-active');
    prevImg.classList.remove('is-active');
    lbPlaceholder.classList.remove('is-visible');
    activeSlot = nextSlot;
  });
}

function showPhoto(index, push) {
  activeIndex = (index + photos.length) % photos.length;
  const item = photos[activeIndex];
  const url = fullUrl(item);
  const token = ++navToken;
  syncHash(item.id, push);
  lbMeta.textContent = [item.location, item.year].filter(Boolean).join(' · ');
  lbCounter.textContent = `${String(activeIndex + 1).padStart(2, '0')} / ${String(photos.length).padStart(2, '0')}`;
  preloadNeighbors(activeIndex);

  if (!decodedReady.has(url)) {
    const ar = (item.width && item.height) ? item.width / item.height : 1.5;
    lbPlaceholder.style.setProperty('--ar', String(ar));
    lbPlaceholder.style.setProperty('--lb-bg', item.bg || '#1a1a1a');
    lbPlaceholder.classList.add('is-visible');
    lbImgs.forEach((img) => img.classList.remove('is-active'));
  } else {
    lbPlaceholder.classList.remove('is-visible');
  }

  preloadImage(url, 'high').then((ok) => {
    if (!ok || token !== navToken || !lightbox.open) return;
    swapLightboxImage(url, item.alt, token);
  });
}

function openLightbox(index, trigger, push = true) {
  closeToken++;
  closing = false;
  lastTrigger = trigger || null;
  lbStage.classList.remove('is-dragging');
  lbStage.style.transform = '';
  lightbox.style.opacity = '';
  lbImgs.forEach((img) => img.classList.remove('is-active'));
  const wasOpen = lightbox.open;
  if (!wasOpen) {
    lightbox.showModal();
    requestAnimationFrame(() => lightbox.classList.add('is-open'));
  } else {
    lightbox.classList.add('is-open');
  }
  showPhoto(index, push && !wasOpen);
}

function finishCloseLightbox() {
  const token = ++closeToken;
  navToken++;
  lbStage.classList.remove('is-dragging');
  lightbox.style.opacity = '';
  lightbox.classList.remove('is-open');
  const finish = () => {
    if (token !== closeToken) return;
    closing = false;
    if (lightbox.open) lightbox.close();
    lbStage.style.transform = '';
    lbImgs.forEach((img) => img.classList.remove('is-active'));
    lbPlaceholder.classList.remove('is-visible');
    const target = lastTrigger || gallery.querySelector(`.tile[data-index="${activeIndex}"]`);
    if (target) target.focus();
  };
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    finish();
  } else {
    setTimeout(finish, 160);
  }
}

function closeLightbox(fromPop) {
  if (!lightbox.open) return;
  if (!fromPop) {
    if (closing) return;
    closing = true;
    if (pushedHistory) {
      pushedHistory = false;
      history.back();
      return;
    }
    syncHash('', false);
    finishCloseLightbox();
    return;
  }
  pushedHistory = false;
  closing = true;
  finishCloseLightbox();
}

function openImpressum() {
  if (impressum.open) return;
  impressum.showModal();
  requestAnimationFrame(() => impressum.classList.add('is-open'));
}

function closeImpressum() {
  if (!impressum.open) return;
  impressum.classList.remove('is-open');
  const finish = () => {
    if (impressum.open) impressum.close();
    impressumOpen.focus();
  };
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    finish();
  } else {
    setTimeout(finish, 160);
  }
}

function renderGrid() {
  if (gallery.querySelector('.tile')) return;
  gallery.replaceChildren();
  const frag = document.createDocumentFragment();
  photos.forEach((item, index) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'tile';
    btn.dataset.index = String(index);
    btn.setAttribute('aria-label', item.alt);
    if (item.bg) btn.style.backgroundColor = item.bg;

    const pic = document.createElement('picture');
    if (item.thumbAvif) {
      const sAvif = document.createElement('source');
      sAvif.type = 'image/avif';
      sAvif.dataset.srcset = item.thumbAvif;
      pic.appendChild(sAvif);
    }
    if (item.thumbWebp) {
      const sWebp = document.createElement('source');
      sWebp.type = 'image/webp';
      sWebp.dataset.srcset = item.thumbWebp;
      pic.appendChild(sWebp);
    }

    const img = document.createElement('img');
    img.alt = item.alt;
    img.width = 720;
    img.height = 720;
    img.decoding = 'async';
    img.dataset.src = item.src;
    if (item.thumbWebp) img.dataset.srcset = item.thumbWebp;

    pic.appendChild(img);
    btn.appendChild(pic);
    const warm = () => preloadImage(fullUrl(item), 'high');
    btn.addEventListener('pointerenter', warm, { passive: true });
    btn.addEventListener('touchstart', warm, { passive: true });
    btn.addEventListener('click', () => openLightbox(index, btn, true));
    frag.appendChild(btn);
  });
  gallery.appendChild(frag);

  if (entered) armScrollLoading();
}

brandBtn.addEventListener('click', () => {
  if (entered) {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
});

scrollHint.addEventListener('click', enterGallery);

lbClose.addEventListener('click', () => closeLightbox(false));
lbPrev.addEventListener('click', () => showPhoto(activeIndex - 1, false));
lbNext.addEventListener('click', () => showPhoto(activeIndex + 1, false));

lightbox.addEventListener('click', (event) => {
  if (event.target === lightbox) closeLightbox(false);
});

lightbox.addEventListener('cancel', (event) => {
  event.preventDefault();
  closeLightbox(false);
});

impressumOpen.addEventListener('click', openImpressum);
impressumClose.addEventListener('click', closeImpressum);
impressum.addEventListener('click', (event) => {
  if (event.target === impressum) closeImpressum();
});
impressum.addEventListener('cancel', (event) => {
  event.preventDefault();
  closeImpressum();
});

document.addEventListener('keydown', (event) => {
  if (lightbox.open) {
    if (event.key === 'ArrowLeft') showPhoto(activeIndex - 1, false);
    else if (event.key === 'ArrowRight') showPhoto(activeIndex + 1, false);
    return;
  }
  if (!entered && (event.key === 'ArrowDown' || event.key === 'PageDown' || event.key === ' ')) {
    event.preventDefault();
    enterGallery();
  }
});

lightbox.addEventListener('touchstart', (event) => {
  if (event.touches.length !== 1) return;
  const touch = event.touches[0];
  touchStartX = touch.clientX;
  touchStartY = touch.clientY;
  dragAxis = null;
  dragDy = 0;
}, { passive: true });

lightbox.addEventListener('touchmove', (event) => {
  if (event.touches.length !== 1) return;
  const touch = event.touches[0];
  const dx = touch.clientX - touchStartX;
  const dy = touch.clientY - touchStartY;
  if (!dragAxis && (Math.abs(dx) > 8 || Math.abs(dy) > 8)) {
    dragAxis = Math.abs(dy) > Math.abs(dx) ? 'y' : 'x';
  }
  if (dragAxis === 'y' && dy > 0) {
    event.preventDefault();
    dragDy = dy;
    lbStage.classList.add('is-dragging');
    lbStage.style.transform = `translate3d(0, ${dy}px, 0)`;
    lightbox.style.opacity = String(Math.max(0.35, 1 - dy / 340));
  }
}, { passive: false });

lightbox.addEventListener('touchend', (event) => {
  const touch = event.changedTouches[0];
  const dx = touch.clientX - touchStartX;
  const dy = touch.clientY - touchStartY;
  if (dragAxis === 'y') {
    lbStage.classList.remove('is-dragging');
    if (dragDy > 90) {
      closeLightbox(false);
    } else {
      lbStage.style.transform = '';
      lightbox.style.opacity = '';
    }
  } else if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.4) {
    showPhoto(activeIndex + (dx < 0 ? 1 : -1), false);
  }
  dragAxis = null;
  dragDy = 0;
}, { passive: true });

window.addEventListener('popstate', () => {
  if (!window.location.hash) {
    if (lightbox.open) closeLightbox(true);
  } else {
    openFromHash(true);
  }
});

window.addEventListener('wheel', onLandingWheel, { passive: false });
window.addEventListener('touchstart', onLandingTouchStart, { passive: true });
window.addEventListener('touchmove', onLandingTouchMove, { passive: false });
window.addEventListener('scroll', onGalleryScroll, { passive: true });

if (window.location.hash.length > 1) {
  openFromHash(false);
} else if ('requestIdleCallback' in window) {
  requestIdleCallback(() => ensureManifest(), { timeout: 2000 });
} else {
  setTimeout(() => ensureManifest(), 400);
}
