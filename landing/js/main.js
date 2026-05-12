/* ============================================
   QUANTEX AI — Premium Interactions
   Pure JS — No external dependencies required
   ============================================ */

// ============ Scroll Reveal (IntersectionObserver) ============
function initScrollReveal() {
  const els = document.querySelectorAll('.reveal');
  if (!els.length) return;
  const obs = new IntersectionObserver((entries) => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        e.target.classList.add('visible');
        obs.unobserve(e.target);
      }
    });
  }, { threshold: 0.08, rootMargin: '0px 0px -40px 0px' });
  els.forEach(el => obs.observe(el));
}

// ============ Animated Canvas Background ============
function initCanvas() {
  const canvas = document.getElementById('bgCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  let w, h;
  const nodes = [];
  const NODE_COUNT = 70;
  const CONNECT_DIST = 150;
  const mouse = { x: -999, y: -999 };

  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener('resize', resize);
  document.addEventListener('mousemove', e => { mouse.x = e.clientX; mouse.y = e.clientY; });

  for (let i = 0; i < NODE_COUNT; i++) {
    nodes.push({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * 0.3,
      vy: (Math.random() - 0.5) * 0.3,
      r: 1 + Math.random() * 2,
      isGold: Math.random() > 0.6,
      pulse: Math.random() * Math.PI * 2,
      pulseSpeed: 0.008 + Math.random() * 0.015,
    });
  }

  let time = 0;
  function draw() {
    ctx.clearRect(0, 0, w, h);
    time++;

    // Update nodes
    nodes.forEach(n => {
      n.x += n.vx;
      n.y += n.vy;
      if (n.x < 0 || n.x > w) n.vx *= -1;
      if (n.y < 0 || n.y > h) n.vy *= -1;

      // Mouse attraction
      const dx = n.x - mouse.x;
      const dy = n.y - mouse.y;
      const dist = Math.sqrt(dx * dx + dy * dy);
      if (dist < 200) {
        const force = (200 - dist) / 200 * 0.5;
        n.x += (dx / dist) * force;
        n.y += (dy / dist) * force;
      }
      n.pulse += n.pulseSpeed;
    });

    // Draw connections
    ctx.lineWidth = 1;
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[i].x - nodes[j].x;
        const dy = nodes[i].y - nodes[j].y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < CONNECT_DIST) {
          const alpha = (1 - dist / CONNECT_DIST) * 0.12;
          ctx.strokeStyle = nodes[i].isGold
            ? `rgba(0, 102, 255, ${alpha})`
            : `rgba(59, 130, 246, ${alpha})`;
          ctx.beginPath();
          ctx.moveTo(nodes[i].x, nodes[i].y);
          ctx.lineTo(nodes[j].x, nodes[j].y);
          ctx.stroke();
        }
      }
    }

    // Draw nodes
    nodes.forEach(n => {
      const glow = 0.4 + Math.sin(n.pulse) * 0.3;
      const r = n.r * (0.9 + Math.sin(n.pulse) * 0.15);
      const color = n.isGold ? `rgba(0, 102, 255, ${glow})` : `rgba(59, 130, 246, ${glow})`;

      // Glow
      ctx.beginPath();
      ctx.arc(n.x, n.y, r * 4, 0, Math.PI * 2);
      ctx.fillStyle = n.isGold
        ? `rgba(0, 102, 255, ${glow * 0.06})`
        : `rgba(59, 130, 246, ${glow * 0.06})`;
      ctx.fill();

      // Core
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    });

    requestAnimationFrame(draw);
  }
  draw();
}

// ============ Theme Toggle ============
function initTheme() {
  const toggle = document.querySelector('.theme-toggle');
  if (!toggle) return;
  const saved = localStorage.getItem('quantex-theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
  toggle.addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme');
    const next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('quantex-theme', next);
  });
}

// ============ Card 3D Tilt + Spotlight ============
function initCardEffects() {
  const cards = document.querySelectorAll('.feature-card, .strategy-card, .pricing-card, .testimonial-card, .stat-block');
  cards.forEach(card => {
    card.addEventListener('mousemove', (e) => {
      const rect = card.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width;
      const y = (e.clientY - rect.top) / rect.height;
      card.style.setProperty('--mx', (x * 100) + '%');
      card.style.setProperty('--my', (y * 100) + '%');
      const rotateX = (y - 0.5) * -6;
      const rotateY = (x - 0.5) * 6;
      card.style.transform = `perspective(800px) rotateX(${rotateX}deg) rotateY(${rotateY}deg) scale3d(1.02, 1.02, 1.02)`;
    });
    card.addEventListener('mouseleave', () => {
      card.style.transform = '';
      card.style.transition = 'transform 0.5s cubic-bezier(0.16, 1, 0.3, 1)';
      setTimeout(() => { card.style.transition = ''; }, 500);
    });
  });
}

// ============ Magnetic Buttons ============
function initMagneticButtons() {
  document.querySelectorAll('.btn').forEach(btn => {
    btn.addEventListener('mousemove', (e) => {
      const rect = btn.getBoundingClientRect();
      const x = e.clientX - rect.left - rect.width / 2;
      const y = e.clientY - rect.top - rect.height / 2;
      btn.style.transform = `translate(${x * 0.12}px, ${y * 0.12}px)`;
    });
    btn.addEventListener('mouseleave', () => { btn.style.transform = ''; });
  });
}

// ============ Counter Animation (fallback when GSAP unavailable) ============
function initCounters() {
  // If GSAP + ScrollTrigger are loaded, they handle counters in initGSAPAnimations
  if (typeof gsap !== 'undefined' && typeof ScrollTrigger !== 'undefined') return;

  const counters = document.querySelectorAll('[data-count]');
  if (!counters.length) return;
  const obs = new IntersectionObserver((entries) => {
    entries.forEach(e => {
      if (e.isIntersecting && !e.target.dataset.animated) {
        e.target.dataset.animated = '1';
        const el = e.target;
        const target = parseFloat(el.dataset.count);
        const prefix = el.dataset.prefix || '';
        const suffix = el.dataset.suffix || '';
        const dec = parseInt(el.dataset.decimals) || 0;
        const dur = 2000;
        const start = performance.now();
        function tick(now) {
          const p = Math.min((now - start) / dur, 1);
          const eased = 1 - Math.pow(1 - p, 3);
          el.textContent = prefix + (target * eased).toFixed(dec) + suffix;
          if (p < 1) requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
        obs.unobserve(e.target);
      }
    });
  }, { threshold: 0.5 });
  counters.forEach(el => obs.observe(el));
}

// ============ Navbar ============
function initNavScroll() {
  const nav = document.querySelector('.nav');
  if (!nav) return;
  window.addEventListener('scroll', () => {
    nav.classList.toggle('scrolled', window.scrollY > 80);
  }, { passive: true });
}

// ============ Page Loader ============
function initPageLoader(onComplete) {
  const loader = document.getElementById('page-loader');
  if (!loader) {
    if (onComplete) onComplete();
    return;
  }
  window.addEventListener('load', () => {
    setTimeout(() => {
      loader.classList.add('loaded');
      // Start hero animations as loader begins sliding up
      setTimeout(() => { if (onComplete) onComplete(); }, 200);
      // Remove loader from DOM after slide finishes
      setTimeout(() => { loader.style.display = 'none'; }, 700);
    }, 2000);
  });
}

// ============ Custom Cursor ============
function initCustomCursor() {
  if (!window.matchMedia('(pointer: fine)').matches) return;
  const cursor = document.getElementById('cursor');
  const follower = document.getElementById('cursor-follower');
  if (!cursor || !follower) return;

  let cx = -100, cy = -100, fx = -100, fy = -100;

  document.addEventListener('mousemove', (e) => {
    cx = e.clientX;
    cy = e.clientY;
  });

  function animate() {
    fx += (cx - fx) * 0.15;
    fy += (cy - fy) * 0.15;
    cursor.style.left = cx + 'px';
    cursor.style.top = cy + 'px';
    follower.style.left = fx + 'px';
    follower.style.top = fy + 'px';
    requestAnimationFrame(animate);
  }
  animate();

  const hoverTargets = document.querySelectorAll('a, button, .btn, input, textarea, select, [role="button"]');
  hoverTargets.forEach(el => {
    el.addEventListener('mouseenter', () => {
      cursor.classList.add('hovering');
      follower.classList.add('hovering');
    });
    el.addEventListener('mouseleave', () => {
      cursor.classList.remove('hovering');
      follower.classList.remove('hovering');
    });
  });
}

// ============ Mobile Menu ============
function initMobileMenu() {
  const btn = document.querySelector('.mobile-menu-btn');
  const links = document.querySelector('.nav-links');
  if (!btn || !links) return;
  let open = false;
  btn.addEventListener('click', () => {
    open = !open;
    if (open) {
      Object.assign(links.style, {
        display: 'flex', position: 'absolute', top: '100%',
        left: '0', right: '0', flexDirection: 'column',
        padding: '24px', background: 'var(--bg-card)',
        borderBottom: '1px solid var(--border)', gap: '16px',
        backdropFilter: 'blur(20px)', zIndex: '100'
      });
    } else {
      Object.assign(links.style, {
        display: '', position: '', top: '', left: '', right: '',
        flexDirection: '', padding: '', background: '',
        borderBottom: '', gap: '', backdropFilter: '', zIndex: ''
      });
    }
  });
}

// ============ Active Nav ============
function setActiveNav() {
  const page = window.location.pathname.split('/').pop() || 'index.html';
  document.querySelectorAll('.nav-links a').forEach(a => {
    const href = a.getAttribute('href');
    if (href === page || (page === '' && href === 'index.html')) a.classList.add('active');
  });
}

// ============ Smooth Scroll ============
function initSmoothScroll() {
  document.querySelectorAll('a[href^="#"]').forEach(a => {
    a.addEventListener('click', (e) => {
      const t = document.querySelector(a.getAttribute('href'));
      if (t) { e.preventDefault(); t.scrollIntoView({ behavior: 'smooth' }); }
    });
  });
}

// ============ Equity Curve ============
function initEquityCurve() {
  const line = document.querySelector('.equity-line');
  const area = document.querySelector('.equity-area');
  if (!line) return;
  const obs = new IntersectionObserver((entries) => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        line.classList.add('animate');
        if (area) area.classList.add('animate');
        obs.unobserve(e.target);
      }
    });
  }, { threshold: 0.3 });
  obs.observe(line.closest('.equity-chart') || line);
}

// ============ Ticker Hover ============
function initTicker() {
  const track = document.querySelector('.ticker-track');
  if (!track) return;
  track.addEventListener('mouseenter', () => { track.style.animationPlayState = 'paused'; });
  track.addEventListener('mouseleave', () => { track.style.animationPlayState = 'running'; });
}

// ============ Pricing Toggle ============
function initPricingToggle() {
  const toggle = document.querySelector('.billing-toggle');
  if (!toggle) return;
  const monthlyBtn = toggle.querySelector('[data-billing="monthly"]');
  const annualBtn = toggle.querySelector('[data-billing="annual"]');
  const prices = document.querySelectorAll('[data-monthly]');
  if (!monthlyBtn || !annualBtn) return;
  function setBilling(type) {
    monthlyBtn.classList.toggle('active', type === 'monthly');
    annualBtn.classList.toggle('active', type === 'annual');
    prices.forEach(el => {
      el.textContent = type === 'monthly' ? el.dataset.monthly : el.dataset.annual;
    });
  }
  monthlyBtn.addEventListener('click', () => setBilling('monthly'));
  annualBtn.addEventListener('click', () => setBilling('annual'));
}

// ============ Typing Effect ============
function initTyping() {
  const el = document.querySelector('.hero-badge-text');
  if (!el) return;
  const text = el.textContent;
  el.textContent = '';
  let i = 0;
  function type() {
    if (i < text.length) {
      el.textContent += text.charAt(i);
      i++;
      setTimeout(type, 30 + Math.random() * 20);
    }
  }
  setTimeout(type, 800);
}

// ============ GSAP Hero Entrance Animations ============
function initHeroAnimations() {
  // CSS fallback: if GSAP isn't available, force-show all hero elements
  if (typeof gsap === 'undefined') {
    document.querySelectorAll('.hero-word, .hero-sub, .hero-ctas, .hero-stats, .hero-scroll-indicator').forEach(function(el) {
      el.style.opacity = '1';
      el.style.transform = 'none';
    });
    // Show final stat values
    document.querySelectorAll('[data-hero-count]').forEach(function(el) {
      var target = parseFloat(el.dataset.heroCount);
      var prefix = el.dataset.prefix || '';
      var suffix = el.dataset.suffix || '';
      var dec = parseInt(el.dataset.decimals) || 0;
      el.textContent = prefix + target.toFixed(dec) + suffix;
    });
    return;
  }

  const words = document.querySelectorAll('.hero-word');
  const sub = document.querySelector('.hero-sub');
  const ctas = document.querySelector('.hero-ctas');
  const stats = document.querySelector('.hero-stats');
  const scroll = document.querySelector('.hero-scroll-indicator');
  if (!words.length) return;

  const tl = gsap.timeline({ delay: 0.5 });

  // Words fade in + slide up, staggered 0.1s
  tl.to(words, {
    opacity: 1,
    y: 0,
    duration: 0.7,
    stagger: 0.1,
    ease: 'power3.out',
  });

  // Subheadline fade in
  if (sub) {
    tl.to(sub, {
      opacity: 1,
      duration: 0.8,
      ease: 'power2.out',
    }, '-=0.3');
  }

  // CTA buttons
  if (ctas) {
    tl.to(ctas, {
      opacity: 1,
      duration: 0.6,
      ease: 'power2.out',
    }, '-=0.4');
  }

  // Stats row
  if (stats) {
    tl.to(stats, {
      opacity: 1,
      duration: 0.6,
      ease: 'power2.out',
      onComplete: animateHeroStats,
    }, '-=0.3');
  }

  // Scroll indicator
  if (scroll) {
    tl.to(scroll, {
      opacity: 0.6,
      duration: 0.8,
      ease: 'power2.out',
    }, '-=0.2');
  }
}

// ============ Hero Stat Counter (GSAP-powered) ============
function animateHeroStats() {
  const els = document.querySelectorAll('[data-hero-count]');
  if (!els.length || typeof gsap === 'undefined') return;

  els.forEach(el => {
    const target = parseFloat(el.dataset.heroCount);
    const prefix = el.dataset.prefix || '';
    const suffix = el.dataset.suffix || '';
    const dec = parseInt(el.dataset.decimals) || 0;
    const obj = { val: 0 };

    // Reset to 0 first so counter visually counts up
    el.textContent = prefix + (0).toFixed(dec) + suffix;

    gsap.to(obj, {
      val: target,
      duration: 2,
      ease: 'power2.out',
      onUpdate: () => {
        el.textContent = prefix + obj.val.toFixed(dec) + suffix;
      },
    });
  });
}

// ============ Page Transitions ============
function initPageTransitions() {
  const overlay = document.querySelector('.page-transition');
  if (!overlay) return;

  // Fade in on page load (remove active class)
  window.addEventListener('load', () => {
    overlay.classList.remove('active');
  });

  // Intercept internal links for smooth exit
  document.querySelectorAll('a[href]').forEach(link => {
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#') || href.startsWith('http') || href.startsWith('mailto') || href.startsWith('tel')) return;

    link.addEventListener('click', (e) => {
      e.preventDefault();
      overlay.classList.add('active');
      setTimeout(() => { window.location.href = href; }, 400);
    });
  });
}

// ============ Secondary Page Hero Entrance ============
function initPageHeroEntrance() {
  const title = document.querySelector('.page-hero-title');
  const sub = document.querySelector('.page-hero-sub');
  const glow = document.querySelector('.page-hero-glow');
  const label = document.querySelector('.page-hero-title')?.closest('.container')?.querySelector('.label');

  setTimeout(() => {
    if (label) { label.style.opacity = '1'; label.style.transform = 'none'; }
    if (title) title.classList.add('visible');
    if (sub) sub.classList.add('visible');
  }, 100);

  // Parallax glow on mouse move (secondary pages)
  if (glow) {
    document.addEventListener('mousemove', (e) => {
      const x = (e.clientX / window.innerWidth - 0.5) * 30;
      const y = (e.clientY / window.innerHeight - 0.5) * 30;
      glow.style.transform = `translate(calc(-50% + ${x}px), calc(-60% + ${y}px))`;
    });
  }
}

// ============ Init ============
document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initCanvas();
  initScrollReveal();
  initCardEffects();
  initMagneticButtons();
  initCounters();
  initNavScroll();
  initMobileMenu();
  setActiveNav();
  initSmoothScroll();
  initEquityCurve();
  initTicker();
  initPricingToggle();
  initTyping();
  initCustomCursor();
  initPageTransitions();
  initPageHeroEntrance();

  // Init Three.js hero scene if available
  if (typeof initHeroScene === 'function') {
    initHeroScene();
  }

  // GSAP ScrollTrigger enhancements (additive, doesn't replace CSS reveals)
  if (typeof gsap !== 'undefined' && typeof ScrollTrigger !== 'undefined') {
    gsap.registerPlugin(ScrollTrigger);
    initGSAPAnimations();
  }

  // Page loader → hero animations play AFTER loader finishes
  initPageLoader(function() {
    initHeroAnimations();
  });
});

// ============ GSAP Cinematic Scroll Animations ============
function initGSAPAnimations() {

  // ── 1. Section title reveals: blur + slide ──
  gsap.utils.toArray('.section-header, .hscroll-header').forEach(header => {
    gsap.fromTo(header, {
      opacity: 0, y: 60, filter: 'blur(8px)',
    }, {
      opacity: 1, y: 0, filter: 'blur(0px)',
      duration: 0.8,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: header,
        start: 'top 85%',
        toggleActions: 'play none none none',
      }
    });
  });

  // ── 2. Feature cards 3D flip-up stagger ──
  const cardGroups = document.querySelectorAll('.section');
  cardGroups.forEach(section => {
    const cards = section.querySelectorAll('.feature-card, .strategy-card, .pricing-card, .testimonial-card');
    if (!cards.length) return;
    gsap.fromTo(cards, {
      opacity: 0, y: 40, rotationX: 15, transformPerspective: 800,
    }, {
      opacity: 1, y: 0, rotationX: 0,
      duration: 0.7,
      stagger: 0.15,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: cards[0],
        start: 'top 88%',
        toggleActions: 'play none none none',
      }
    });
  });

  // ── 3. Horizontal scroll section ──
  const hscrollSection = document.querySelector('.hscroll-section');
  const hscrollTrack = document.querySelector('.hscroll-track');
  if (hscrollSection && hscrollTrack) {
    const totalScroll = hscrollTrack.scrollWidth - window.innerWidth;
    gsap.to(hscrollTrack, {
      x: -totalScroll,
      ease: 'none',
      scrollTrigger: {
        trigger: hscrollSection,
        start: 'top top',
        end: () => '+=' + totalScroll,
        scrub: 1,
        pin: true,
        anticipatePin: 1,
        invalidateOnRefresh: true,
      }
    });
  }

  // ── 4. Hero parallax: sphere shrinks + fades on scroll ──
  const hero3d = document.getElementById('hero-3d');
  const heroGlow = document.querySelector('.hero-sphere-glow');
  const heroContent = document.querySelector('.hero-content');
  if (hero3d) {
    gsap.to(hero3d, {
      scale: 0.3, y: -200, opacity: 0,
      ease: 'none',
      scrollTrigger: {
        trigger: '.hero-section',
        start: 'top top',
        end: 'bottom top',
        scrub: 1,
      }
    });
  }
  if (heroGlow) {
    gsap.to(heroGlow, {
      scale: 0.3, opacity: 0,
      ease: 'none',
      scrollTrigger: {
        trigger: '.hero-section',
        start: 'top top',
        end: 'bottom top',
        scrub: 1,
      }
    });
  }
  if (heroContent) {
    gsap.to(heroContent, {
      y: -100, opacity: 0,
      ease: 'none',
      scrollTrigger: {
        trigger: '.hero-section',
        start: 'top top',
        end: '60% top',
        scrub: 0.5,
      }
    });
  }

  // ── 5. Counter animation (GSAP for all [data-count] elements) ──
  gsap.utils.toArray('[data-count]').forEach(el => {
    if (el.dataset.gsapCounted) return;
    const target = parseFloat(el.dataset.count);
    const prefix = el.dataset.prefix || '';
    const suffix = el.dataset.suffix || '';
    const dec = parseInt(el.dataset.decimals) || 0;

    ScrollTrigger.create({
      trigger: el,
      start: 'top 85%',
      once: true,
      onEnter: () => {
        el.dataset.gsapCounted = '1';
        const obj = { val: 0 };
        gsap.to(obj, {
          val: target,
          duration: 2,
          ease: 'power2.out',
          onUpdate: () => {
            el.textContent = prefix + obj.val.toFixed(dec) + suffix;
          },
        });
      }
    });
  });

  // ── 6. Stat blocks slide up ──
  gsap.utils.toArray('.stat-block').forEach((block, i) => {
    gsap.fromTo(block, {
      opacity: 0, y: 50,
    }, {
      opacity: 1, y: 0,
      duration: 0.6,
      delay: i * 0.1,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: block,
        start: 'top 90%',
        toggleActions: 'play none none none',
      }
    });
  });

  // ── 7. Dashboard mockup scroll animation ──
  const dashFrame = document.getElementById('dashMockup');
  if (dashFrame) {
    gsap.fromTo(dashFrame, {
      y: 80, opacity: 0,
    }, {
      y: 0, opacity: 1,
      duration: 1.2,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: dashFrame,
        start: 'top 85%',
        toggleActions: 'play none none none',
        onEnter: function () {
          const candles = dashFrame.querySelector('.dash-candles');
          if (candles) candles.classList.add('drawn');
          const ema = dashFrame.querySelector('.dash-ema-line');
          if (ema) ema.classList.add('drawn');

          dashFrame.querySelectorAll('.dash-sig-val').forEach(el => {
            const target = parseInt(el.dataset.dashCount);
            if (!target) return;
            const obj = { val: 0 };
            gsap.to(obj, {
              val: target,
              duration: 1.5,
              delay: 0.5,
              ease: 'power2.out',
              onUpdate: () => {
                el.textContent = Math.round(obj.val).toLocaleString();
              },
            });
          });

          dashFrame.querySelectorAll('.dash-progress-bar').forEach(bar => {
            const w = bar.dataset.width;
            setTimeout(() => { bar.style.width = w + '%'; }, 600);
          });
        }
      }
    });
  }

  // ── 8. CTA section dramatic entrance ──
  const ctaSection = document.querySelector('.cta-section');
  if (ctaSection) {
    gsap.fromTo(ctaSection, {
      opacity: 0, scale: 0.96, filter: 'blur(6px)',
    }, {
      opacity: 1, scale: 1, filter: 'blur(0px)',
      duration: 1,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: ctaSection,
        start: 'top 80%',
        toggleActions: 'play none none none',
      }
    });
  }

  // ── 9. Timeline items staggered reveal ──
  const timelineItems = document.querySelectorAll('.timeline-item');
  if (timelineItems.length) {
    gsap.fromTo(timelineItems, {
      opacity: 0, x: -30,
    }, {
      opacity: 1, x: 0,
      duration: 0.6,
      stagger: 0.2,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: timelineItems[0],
        start: 'top 85%',
        toggleActions: 'play none none none',
      }
    });
  }

  // ── 10. Glow line animation on scroll ──
  gsap.utils.toArray('.glow-line').forEach(line => {
    gsap.fromTo(line, {
      scaleX: 0, opacity: 0,
    }, {
      scaleX: 1, opacity: 1,
      duration: 1.2,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: line,
        start: 'top 95%',
        toggleActions: 'play none none none',
      }
    });
  });

  // ── 11. Secondary page hero glow parallax on scroll ──
  const pageGlow = document.querySelector('.page-hero-glow');
  if (pageGlow) {
    gsap.to(pageGlow, {
      scale: 0.5, opacity: 0,
      ease: 'none',
      scrollTrigger: {
        trigger: pageGlow.parentElement,
        start: 'top top',
        end: 'bottom top',
        scrub: 1,
      }
    });
  }

  // ── 12. Alternating section slide-ins (left/right grids) ──
  gsap.utils.toArray('[style*="grid-template-columns: 1fr 1fr"]').forEach((grid, i) => {
    const cols = grid.children;
    if (cols.length < 2) return;
    gsap.fromTo(cols[0], {
      opacity: 0, x: -40,
    }, {
      opacity: 1, x: 0,
      duration: 0.8,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: grid,
        start: 'top 80%',
        toggleActions: 'play none none none',
      }
    });
    gsap.fromTo(cols[1], {
      opacity: 0, x: 40,
    }, {
      opacity: 1, x: 0,
      duration: 0.8,
      delay: 0.15,
      ease: 'power3.out',
      scrollTrigger: {
        trigger: grid,
        start: 'top 80%',
        toggleActions: 'play none none none',
      }
    });
  });

  // ── 13. Table row reveal for results page ──
  const tableRows = document.querySelectorAll('tbody tr');
  if (tableRows.length) {
    gsap.fromTo(tableRows, {
      opacity: 0, y: 20,
    }, {
      opacity: 1, y: 0,
      duration: 0.5,
      stagger: 0.1,
      ease: 'power2.out',
      scrollTrigger: {
        trigger: tableRows[0],
        start: 'top 90%',
        toggleActions: 'play none none none',
      }
    });
  }
}
