'use client';

import { useEffect, useRef } from 'react';

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  baseAlpha: number;
  phase: number;
  alphaSpeed: number;
  driftPhase: number;
  color: string;
  isCyan: boolean;
  depth: number;
}

interface TrailPoint {
  x: number;
  y: number;
  bornAt: number;
}

interface CardGlowState {
  tx: number;
  ty: number;
  x: number;
  y: number;
  opacity: number;
  active: boolean;
  entered: boolean;
}

const PARTICLE_COLORS = [
  { rgb: '140, 55, 182', isCyan: false },  // #8C37B6 purple
  { rgb: '166, 77, 219', isCyan: false },  // #A64DDB bright purple
  { rgb: '98, 59, 190', isCyan: false },   // #623BBE secondary purple
  { rgb: '35, 217, 245', isCyan: true },   // #23D9F5 cyan
] as const;

const TRAIL_LIFETIME_MS = 320;
const TRAIL_MAX_POINTS = 10;
const CURSOR_RADIUS = 190;
const TETHER_RADIUS = 165;
const GLASS_CARD_SELECTOR =
  '.glass-card, .glass-purple, .glass-subtle:not(.rounded-full):not([role="tablist"])';

function createParticles(width: number, height: number, isCompact: boolean): Particle[] {
  const area = width * height;
  const count = isCompact
    ? Math.min(22, Math.max(12, Math.round(area / 36000)))
    : Math.min(54, Math.max(28, Math.round(area / 28000)));

  const particles: Particle[] = [];
  for (let i = 0; i < count; i += 1) {
    const colorPick = i % 5 === 0 ? PARTICLE_COLORS[3] : PARTICLE_COLORS[i % 3];
    const angle = (Math.PI * 2 * i) / count + Math.random() * 0.6;
    const speed = (isCompact ? 0.12 : 0.16) + Math.random() * 0.22;

    particles.push({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      radius: colorPick.isCyan ? 1.5 + Math.random() * 1.5 : 1.3 + Math.random() * 1.7,
      baseAlpha: colorPick.isCyan ? 0.34 + Math.random() * 0.26 : 0.30 + Math.random() * 0.28,
      phase: Math.random() * Math.PI * 2,
      alphaSpeed: 0.6 + Math.random() * 0.9,
      driftPhase: Math.random() * Math.PI * 2,
      color: colorPick.rgb,
      isCyan: colorPick.isCyan,
      depth: 0.35 + Math.random() * 0.65,
    });
  }
  return particles;
}

function clearCardVars(card: HTMLElement) {
  card.style.removeProperty('--glass-x');
  card.style.removeProperty('--glass-y');
  card.style.removeProperty('--glass-opacity');
}

export function AmbientBackground() {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    if (!root || !canvas) return;

    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) return;

    const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    const coarsePointerQuery = window.matchMedia('(pointer: coarse)');

    let reducedMotion = motionQuery.matches;
    let isCompact = coarsePointerQuery.matches || window.innerWidth < 768;
    let width = window.innerWidth;
    let height = window.innerHeight;
    let particles = createParticles(width, height, isCompact);

    const cursor = {
      targetX: width * 0.5,
      targetY: height * 0.38,
      x: width * 0.5,
      y: height * 0.38,
      active: false,
      entered: false,
      lastMoveAt: 0,
    };

    const parallax = { x: 0, y: 0 };
    let spotlightAlpha = isCompact ? 0.55 : 0.50;
    let trail: TrailPoint[] = [];
    const cardStates = new Map<HTMLElement, CardGlowState>();
    let currentHoveredCard: HTMLElement | null = null;
    let rafId: number | null = null;
    let lastFrameAt = performance.now();
    let resizeTimer: number | null = null;

    const applyCssState = () => {
      root.style.setProperty('--cursor-x', `${cursor.x.toFixed(1)}px`);
      root.style.setProperty('--cursor-y', `${cursor.y.toFixed(1)}px`);
      root.style.setProperty('--parallax-x', parallax.x.toFixed(4));
      root.style.setProperty('--parallax-y', parallax.y.toFixed(4));
      root.style.setProperty('--spotlight-opacity', spotlightAlpha.toFixed(3));
    };

    const deactivateAllCards = (immediate: boolean) => {
      currentHoveredCard = null;
      cardStates.forEach((state, card) => {
        state.active = false;
        if (immediate) {
          clearCardVars(card);
        }
      });
      if (immediate) {
        cardStates.clear();
      }
    };

    const updateCards = (dtSeconds: number) => {
      if (cardStates.size === 0) return;
      const posFactor = 1 - Math.exp(-16 * dtSeconds);
      const fadeFactor = 1 - Math.exp(-10 * dtSeconds);

      cardStates.forEach((state, card) => {
        if (!card.isConnected) {
          cardStates.delete(card);
          return;
        }

        state.x += (state.tx - state.x) * posFactor;
        state.y += (state.ty - state.y) * posFactor;
        const targetOpacity = state.active ? 1 : 0;
        state.opacity += (targetOpacity - state.opacity) * fadeFactor;

        if (!state.active && state.opacity < 0.01) {
          clearCardVars(card);
          cardStates.delete(card);
          return;
        }

        card.style.setProperty('--glass-x', `${state.x.toFixed(1)}px`);
        card.style.setProperty('--glass-y', `${state.y.toFixed(1)}px`);
        card.style.setProperty('--glass-opacity', state.opacity.toFixed(3));
      });
    };

    const resizeCanvas = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      isCompact = coarsePointerQuery.matches || width < 768;
      if (isCompact) {
        deactivateAllCards(true);
      }
      const dpr = Math.min(window.devicePixelRatio || 1, isCompact ? 1.5 : 2);

      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      particles = createParticles(width, height, isCompact);
      if (!cursor.entered) {
        cursor.targetX = width * 0.5;
        cursor.targetY = height * 0.38;
        cursor.x = cursor.targetX;
        cursor.y = cursor.targetY;
      }
      applyCssState();
    };

    const drawStaticOrFrame = (now: number, dtSeconds: number, animate: boolean) => {
      ctx.clearRect(0, 0, width, height);

      const timeSec = now * 0.001;
      const connectDist = isCompact ? 102 : 136;
      const connectDistSq = connectDist * connectDist;
      const cursorRadiusSq = CURSOR_RADIUS * CURSOR_RADIUS;
      const dtFactor = Math.min(dtSeconds * 60, 2.2);

      if (animate && !isCompact && !reducedMotion && dtSeconds < 0.05 && trail.length > 1) {
        trail = trail.filter((pt) => now - pt.bornAt < TRAIL_LIFETIME_MS);
        for (let i = 0; i < trail.length; i += 1) {
          const pt = trail[i];
          const ageRatio = (now - pt.bornAt) / TRAIL_LIFETIME_MS;
          const fade = Math.max(0, 1 - ageRatio);
          const alpha = fade * fade * 0.13;
          const radius = 12 + fade * 16;
          const rgb = i % 2 === 0 ? '166, 77, 219' : '35, 217, 245';

          const grad = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, radius);
          grad.addColorStop(0, `rgba(${rgb}, ${alpha.toFixed(3)})`);
          grad.addColorStop(1, `rgba(${rgb}, 0)`);
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      const renderPositions: { x: number; y: number; distCursorSq: number }[] = new Array(
        particles.length
      );

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i];

        if (animate) {
          p.x += (p.vx + Math.sin(timeSec * 0.45 + p.driftPhase) * 0.04) * dtFactor;
          p.y += (p.vy + Math.cos(timeSec * 0.4 + p.driftPhase) * 0.04) * dtFactor;

          if (cursor.active && !isCompact) {
            const dx = p.x - cursor.x;
            const dy = p.y - cursor.y;
            const distSq = dx * dx + dy * dy;
            if (distSq > 4 && distSq < cursorRadiusSq) {
              const dist = Math.sqrt(distSq);
              const strength = (1 - dist / CURSOR_RADIUS) * 0.05 * dtFactor;
              const nx = dx / dist;
              const ny = dy / dist;
              p.vx += (nx * 0.85 - ny * 0.35) * strength;
              p.vy += (ny * 0.85 + nx * 0.35) * strength;
            }
          }

          const speedSq = p.vx * p.vx + p.vy * p.vy;
          if (speedSq > 0.25) {
            p.vx *= 0.96;
            p.vy *= 0.96;
          }

          const margin = 24;
          if (p.x < -margin) p.x = width + margin;
          else if (p.x > width + margin) p.x = -margin;
          if (p.y < -margin) p.y = height + margin;
          else if (p.y > height + margin) p.y = -margin;
        }

        const rx = p.x + parallax.x * 10 * p.depth;
        const ry = p.y + parallax.y * 8 * p.depth;
        const cdx = rx - cursor.x;
        const cdy = ry - cursor.y;
        renderPositions[i] = { x: rx, y: ry, distCursorSq: cdx * cdx + cdy * cdy };
      }

      ctx.lineWidth = 0.75;
      for (let i = 0; i < particles.length; i += 1) {
        const a = renderPositions[i];
        const pa = particles[i];

        for (let j = i + 1; j < particles.length; j += 1) {
          const b = renderPositions[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const distSq = dx * dx + dy * dy;
          if (distSq < connectDistSq) {
            const ratio = 1 - Math.sqrt(distSq) / connectDist;
            const nearCursor =
              cursor.active &&
              !isCompact &&
              (a.distCursorSq < cursorRadiusSq || b.distCursorSq < cursorRadiusSq);
            const alpha = ratio * ratio * (nearCursor ? 0.30 : isCompact ? 0.11 : 0.16);
            const lineRgb =
              nearCursor || pa.isCyan || particles[j].isCyan
                ? '35, 217, 245'
                : '166, 77, 219';

            ctx.strokeStyle = `rgba(${lineRgb}, ${alpha.toFixed(3)})`;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }

      if (cursor.active && !isCompact && !reducedMotion) {
        let tethered = 0;
        const tetherSq = TETHER_RADIUS * TETHER_RADIUS;
        for (let i = 0; i < particles.length && tethered < 6; i += 1) {
          const pos = renderPositions[i];
          if (pos.distCursorSq < tetherSq) {
            const dist = Math.sqrt(pos.distCursorSq);
            const alpha = (1 - dist / TETHER_RADIUS) * 0.22;
            ctx.strokeStyle = `rgba(35, 217, 245, ${alpha.toFixed(3)})`;
            ctx.beginPath();
            ctx.moveTo(cursor.x, cursor.y);
            ctx.lineTo(pos.x, pos.y);
            ctx.stroke();
            tethered += 1;
          }
        }
      }

      for (let i = 0; i < particles.length; i += 1) {
        const p = particles[i];
        const pos = renderPositions[i];
        const pulse = animate ? 0.74 + 0.26 * Math.sin(timeSec * p.alphaSpeed + p.phase) : 0.78;
        const cursorBoost =
          cursor.active && !isCompact && pos.distCursorSq < cursorRadiusSq
            ? (1 - Math.sqrt(pos.distCursorSq) / CURSOR_RADIUS) * 0.36
            : 0;
        const alpha = Math.min(0.85, p.baseAlpha * pulse + cursorBoost);

        ctx.fillStyle = `rgba(${p.color}, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, p.radius + cursorBoost * 1.6, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const tick = (now: number) => {
      rafId = null;
      if (document.hidden || reducedMotion) return;

      const dtSeconds = Math.min(0.05, Math.max(0.001, (now - lastFrameAt) / 1000));
      lastFrameAt = now;

      if (isCompact) {
        const t = now * 0.00035;
        cursor.targetX = width * (0.5 + 0.22 * Math.sin(t));
        cursor.targetY = height * (0.4 + 0.15 * Math.cos(t * 0.8));
      }

      const lerpFactor = 1 - Math.exp(-9.5 * dtSeconds);
      cursor.x += (cursor.targetX - cursor.x) * lerpFactor;
      cursor.y += (cursor.targetY - cursor.y) * lerpFactor;

      const targetPx = width > 0 ? ((cursor.x / width) - 0.5) * 2 : 0;
      const targetPy = height > 0 ? ((cursor.y / height) - 0.5) * 2 : 0;
      const parallaxFactor = 1 - Math.exp(-5.5 * dtSeconds);
      parallax.x += (targetPx - parallax.x) * parallaxFactor;
      parallax.y += (targetPy - parallax.y) * parallaxFactor;

      const idleExpired = cursor.active && now - cursor.lastMoveAt > 3500;
      const targetSpotlight = isCompact ? 0.55 : cursor.active && !idleExpired ? 1.0 : 0.50;
      spotlightAlpha += (targetSpotlight - spotlightAlpha) * parallaxFactor;

      applyCssState();
      updateCards(dtSeconds);
      drawStaticOrFrame(now, dtSeconds, true);

      rafId = window.requestAnimationFrame(tick);
    };

    const startLoop = () => {
      root.classList.toggle('ambient-reduced', reducedMotion);
      root.classList.toggle('ambient-paused', document.hidden);

      if (reducedMotion || document.hidden) {
        if (rafId !== null) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        }
        deactivateAllCards(true);
        if (reducedMotion) {
          parallax.x = 0;
          parallax.y = 0;
          spotlightAlpha = 0.34;
          applyCssState();
          drawStaticOrFrame(performance.now(), 0.016, false);
        }
        return;
      }

      if (rafId === null) {
        lastFrameAt = performance.now();
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const handlePointerMove = (e: PointerEvent) => {
      if (reducedMotion || e.pointerType === 'touch') return;
      const now = performance.now();
      cursor.targetX = e.clientX;
      cursor.targetY = e.clientY;
      if (!cursor.entered) {
        cursor.x = e.clientX;
        cursor.y = e.clientY;
        cursor.entered = true;
      }
      cursor.active = true;
      cursor.lastMoveAt = now;

      const last = trail[trail.length - 1];
      if (!last || Math.hypot(e.clientX - last.x, e.clientY - last.y) >= 10) {
        trail.push({ x: e.clientX, y: e.clientY, bornAt: now });
        if (trail.length > TRAIL_MAX_POINTS) {
          trail.shift();
        }
      }

      if (!isCompact && e.target instanceof Element) {
        const hitCard = e.target.closest<HTMLElement>(GLASS_CARD_SELECTOR);
        if (currentHoveredCard && currentHoveredCard !== hitCard) {
          const prevState = cardStates.get(currentHoveredCard);
          if (prevState) prevState.active = false;
        }
        currentHoveredCard = hitCard;

        if (hitCard) {
          const rect = hitCard.getBoundingClientRect();
          const localX = e.clientX - rect.left;
          const localY = e.clientY - rect.top;
          let state = cardStates.get(hitCard);
          if (!state) {
            state = {
              tx: localX,
              ty: localY,
              x: localX,
              y: localY,
              opacity: 0,
              active: true,
              entered: true,
            };
            cardStates.set(hitCard, state);
          } else {
            state.tx = localX;
            state.ty = localY;
            if (!state.entered) {
              state.x = localX;
              state.y = localY;
              state.entered = true;
            }
            state.active = true;
          }
        }
      }
    };

    const handlePointerLeave = () => {
      cursor.active = false;
      deactivateAllCards(false);
    };

    const handleResize = () => {
      if (resizeTimer !== null) window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        resizeCanvas();
        if (reducedMotion) {
          drawStaticOrFrame(performance.now(), 0.016, false);
        }
      }, 120);
    };

    const handleVisibilityChange = () => {
      startLoop();
    };

    const handleReducedMotionChange = (e: MediaQueryListEvent) => {
      reducedMotion = e.matches;
      trail = [];
      startLoop();
    };

    resizeCanvas();
    startLoop();

    window.addEventListener('pointermove', handlePointerMove, { passive: true });
    document.documentElement.addEventListener('mouseleave', handlePointerLeave, { passive: true });
    window.addEventListener('blur', handlePointerLeave);
    window.addEventListener('resize', handleResize, { passive: true });
    document.addEventListener('visibilitychange', handleVisibilityChange);
    motionQuery.addEventListener('change', handleReducedMotionChange);

    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      if (resizeTimer !== null) window.clearTimeout(resizeTimer);
      deactivateAllCards(true);
      window.removeEventListener('pointermove', handlePointerMove);
      document.documentElement.removeEventListener('mouseleave', handlePointerLeave);
      window.removeEventListener('blur', handlePointerLeave);
      window.removeEventListener('resize', handleResize);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      motionQuery.removeEventListener('change', handleReducedMotionChange);
    };
  }, []);

  return (
    <div ref={rootRef} className="ambient-bg-root" aria-hidden="true">
      {/* Layer 1: Deep Navy Base */}
      <div className="ambient-base" />

      {/* Layer 2: Multi-speed Parallax + Slowly Animated Ambient Radial Gradients */}
      <div className="ambient-parallax ambient-parallax-slow">
        <div className="ambient-orb ambient-orb-purple" />
      </div>
      <div className="ambient-parallax ambient-parallax-mid">
        <div className="ambient-orb ambient-orb-blue" />
      </div>
      <div className="ambient-parallax ambient-parallax-fast">
        <div className="ambient-orb ambient-orb-cyan" />
      </div>

      {/* Layer 3: Interactive Floating Particles & Restrained Trail */}
      <canvas ref={canvasRef} className="ambient-canvas" />

      {/* Layer 4: Smooth Mouse-Following Purple + Cyan Spotlight */}
      <div className="ambient-spotlight" />
    </div>
  );
}
