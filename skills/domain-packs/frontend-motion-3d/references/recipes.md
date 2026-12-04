# Curated Motion & 3D Integration Recipes

Copy only inspected components needed for the target experience, bind colors/radii/type to the active preset's CSS custom properties, and preserve reduced-motion and accessibility invariants.

## 1. Magic UI (`magicuidesign/magicui`, MIT)

Use Magic UI primitives (`BentoGrid`, `BlurFade`, `Marquee`) sparingly for structured showcase grids and entrance choreography. Paid Pro blocks are excluded.

```tsx
import { motion, useReducedMotion } from "motion/react";

export function BentoCard({ title, summary }: { title: string; summary: string }) {
  const reduced = useReducedMotion();
  return (
    <motion.article
      initial={reduced ? { opacity: 1 } : { opacity: 0, y: 14 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.25 }}
      transition={{ duration: reduced ? 0 : 0.45, ease: [0.22, 1, 0.36, 1] }}
      style={{
        background: "var(--surface)",
        color: "var(--fg)",
        borderRadius: "var(--radius)",
        border: "1px solid var(--border)",
      }}
    >
      <h3>{title}</h3>
      <p style={{ color: "var(--muted)" }}>{summary}</p>
    </motion.article>
  );
}
```

## 2. React Bits (`DavidHDev/react-bits`)

Use React Bits kinetic text and shader backdrops for focal hero sections only. Always inspect upstream dependencies (`ogl`, `three`, `gsap`) and gate shaders behind reduced-motion and WebGL capability checks.

```tsx
export function KineticHeadline({ text }: { text: string }) {
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  return (
    <h1
      data-kinetic={reduced ? "static" : "animated"}
      style={{ fontFamily: "var(--font-display)", fontSize: "var(--text-display)" }}
    >
      {text}
    </h1>
  );
}
```

## 3. Motion Primitives (`ibelick/motion-primitives`, MIT)

Wrap the application root in `<MotionConfig reducedMotion="user">` so bespoke spring disclosures and state transitions honor OS motion preferences automatically.

```tsx
import { MotionConfig, motion } from "motion/react";

export function MotionRoot({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

export function RevealBlock({ children }: { children: React.ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, transform: "translateY(16px)" }}
      whileInView={{ opacity: 1, transform: "translateY(0px)" }}
      viewport={{ once: true, amount: 0.2 }}
      transition={{ duration: 0.42 }}
    >
      {children}
    </motion.div>
  );
}
```

## 4. React Three Fiber & Drei (`pmndrs/react-three-fiber`, `pmndrs/drei`, MIT)

Mount `<Canvas>` lazily via `IntersectionObserver`, clamp `dpr={[1, 2]}`, dispose GPU buffers on unmount, handle `webglcontextlost`, and render a lightweight static fallback when reduced motion is active.

```tsx
import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Canvas } from "@react-three/fiber";
import * as THREE from "three";

function SceneMesh({ accent }: { accent: string }) {
  const geometry = useMemo(() => new THREE.IcosahedronGeometry(1.15, 1), []);
  const material = useMemo(
    () => new THREE.MeshStandardMaterial({ color: accent, wireframe: true }),
    [accent]
  );
  useEffect(() => () => {
    geometry.dispose();
    material.dispose();
  }, [geometry, material]);
  return <mesh geometry={geometry} material={material} />;
}

export function LazyHeroCanvas({ accent, fallback }: { accent: string; fallback: React.ReactNode }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);
  const [contextLost, setContextLost] = useState(false);
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    const el = hostRef.current;
    if (!el || reduced || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true);
          obs.disconnect();
        }
      },
      { rootMargin: "120px" }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [reduced]);

  return (
    <div ref={hostRef} className="hero-stage">
      {reduced || contextLost || !visible ? (
        fallback
      ) : (
        <Suspense fallback={fallback}>
          <Canvas
            dpr={[1, 2]}
            camera={{ position: [0, 0, 3.6], fov: 45 }}
            onCreated={({ gl }) => {
              gl.domElement.addEventListener("webglcontextlost", (e) => {
                e.preventDefault();
                setContextLost(true);
              });
            }}
          >
            <ambientLight intensity={0.65} />
            <directionalLight position={[3, 4, 5]} intensity={1.2} />
            <SceneMesh accent={accent} />
          </Canvas>
        </Suspense>
      )}
    </div>
  );
}
```

## 5. GSAP ScrollTrigger (`greensock/GSAP`, Standard No-Charge License)

Gate every timeline inside `gsap.matchMedia()` for `(prefers-reduced-motion: no-preference)`, clean up via `mm.revert()` on unmount, and animate `transform` / `opacity` only. Club GSAP paid plugins are excluded.

```ts
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

export function bindScrollChoreography(rootEl: HTMLElement) {
  const mm = gsap.matchMedia();
  mm.add("(prefers-reduced-motion: no-preference)", () => {
    const ctx = gsap.context(() => {
      gsap.from("[data-reveal]", {
        opacity: 0,
        y: 24,
        duration: 0.6,
        stagger: 0.08,
        ease: "power2.out",
        scrollTrigger: { trigger: rootEl, start: "top 80%", once: true },
      });
    }, rootEl);
    return () => ctx.revert();
  });
  return () => mm.revert();
}
```

## 6. Lenis Smooth Scroll (`darkroomengineering/lenis`, MIT)

Synchronize `Lenis` with `ScrollTrigger.update` and `gsap.ticker`, disable smooth-scroll hijacking when `(prefers-reduced-motion: reduce)` matches, and preserve native keyboard (`PageUp`/`PageDown`) and anchor navigation.

```ts
import Lenis from "lenis";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

export function mountLenis() {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return () => {};
  }
  const lenis = new Lenis({ lerp: 0.1, smoothWheel: true });
  const onTick = (time: number) => lenis.raf(time * 1000);
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(onTick);
  gsap.ticker.lagSmoothing(0);
  return () => {
    gsap.ticker.remove(onTick);
    lenis.destroy();
  };
}
```
