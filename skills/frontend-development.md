# Skill: Frontend Development

## Purpose
Ensure all changes in `frontend/` adhere to IssuePilot's Next.js 16, React 19, TypeScript, Tailwind CSS v4, accessibility, responsiveness, and zero-lint standards.

## Scope
Applies to `frontend/src/**`, `frontend/package.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, and `frontend/eslint.config.mjs`. Inherits `skills/project-standards.md`.

## Mandatory Rules
1. **Next.js 16 Awareness:** Per `frontend/AGENTS.md`, verify Next.js 16 APIs in `frontend/node_modules/next/dist/docs/` before changing routing, metadata, config, or server/client boundaries.
2. **Client vs. Server Boundaries:** Keep `"use client"` only on interactive components (e.g., `dashboard/page.tsx`, `ThemeToggle.tsx`, `providers.tsx`). Keep static pages like `src/app/page.tsx` server-rendered where possible.
3. **Single Shared Backend Base URL:** Always resolve the backend host via `process.env.NEXT_PUBLIC_API_URL || (process.env.NODE_ENV === "production" ? "https://issuepilot.onrender.com" : "http://localhost:8000")`. Never hardcode `http://localhost:8000` unconditionally or re-introduce `VITE_*` variables.
4. **Strict TypeScript & Null Safety:** Define explicit interfaces matching backend SQLModel fields (`priority: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL" | null`, nullable strings, arrays). Never use `any` to silence type errors.
5. **Theme & Hydration Safety:** Support both light and dark modes via `next-themes` (`ThemeToggle.tsx`, `providers.tsx`, `suppressHydrationWarning` in `layout.tsx`). Guard browser-only APIs (`navigator.clipboard`, theme state) against SSR hydration mismatches.
6. **Accessibility & Responsive Design:**
   - Use semantic HTML (`<header>`, `<section>`, `<button type="button">` vs submit), `aria-label` on icon-only controls, and keyboard-reachable interactive elements.
   - Ensure layouts remain usable across mobile (`sm:`), tablet (`md:`), and desktop (`lg:`) breakpoints without horizontal overflow.
7. **Zero ESLint Errors or Warnings:** Changes must introduce **0 ESLint errors and 0 warnings** under `eslint.config.mjs` (`eslint-config-next/core-web-vitals` + `typescript`) and compile cleanly under `tsc --noEmit` / `next build`.
8. **XSS-Safe Rendering:** Render untrusted GitHub issue titles, bodies, and AI rationales as React text nodes—never via `dangerouslySetInnerHTML`.

## Workflow
1. Read `skills/project-standards.md` and `frontend/AGENTS.md`.
2. Inspect the target component (`frontend/src/app/page.tsx`, `dashboard/page.tsx`, etc.) and verify exact field names against `backend/app/models.py`.
3. Implement minimal, responsive, accessible UI changes matching existing Tailwind CSS v4 utility patterns.
4. Verify in `frontend/` using `npm run lint` and TypeScript/build checks (`npx tsc --noEmit`, `npm run build` when applicable).

## Completion Checklist
- [ ] `API_HOST` preserves `NEXT_PUBLIC_API_URL` and production Render fallback.
- [ ] TypeScript types match backend response schemas with null/empty guards.
- [ ] Light/dark mode, hydration safety, semantic markup, and mobile responsiveness are preserved.
- [ ] `npm run lint` passes with zero errors and zero new warnings.
- [ ] Untrusted GitHub content is never injected into raw HTML.
