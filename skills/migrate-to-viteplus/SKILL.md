---
name: migrate-to-viteplus
description: Migrate a Turborepo + TanStack Start template (ESLint, Prettier, Vite 7, TypeScript 5.9, pnpm 9, Turbo-driven) to a Vite+ monorepo (Oxlint, Oxfmt, Vite 8 via Vite+ catalog, TypeScript 6, pnpm 10, vp-driven). Use when the user asks to migrate a repo to Vite+, convert ESLint/Prettier to Oxlint/Oxfmt in a TanStack Start project, replace Turbo orchestration with `vp`, or upgrade a fresh Turborepo template to the toolchain used by this repo.
---

# Migrate to Vite+

This skill drives an end-to-end migration from a vanilla Turborepo + TanStack Start + Tailwind v4 + shadcn template to the Vite+ toolchain (Oxlint, Oxfmt, `vp` CLI, Vite 8 catalog, TypeScript 6). It assumes pnpm workspaces with `apps/web` (TanStack Start) and `packages/ui` (shadcn) packages.

## When to use

Apply when the repo at HEAD looks like:

- pnpm 9, Node >=20, TypeScript 5.9.
- ESLint flat config (e.g. `@tanstack/eslint-config`), Prettier with `prettier-plugin-tailwindcss`.
- `vite-tsconfig-paths` plugin in `apps/web/vite.config.ts`, Vite 7, `@vitejs/plugin-react` 5.
- `turbo.json` defining `build`, `dev`, `lint`, `format`, `typecheck`.
- `baseUrl: "."` set in `tsconfig.json` files.
- An auto-generated `apps/web/src/routeTree.gen.ts`.

If `AGENTS.md` already contains a `<!--VITE PLUS START-->` block, abort — the repo is already migrated.

## End state

- pnpm 10.33+, Node >=22.12, TypeScript ~6.0.2, Vite 8 via the Vite+ catalog (`@voidzero-dev/vite-plus-core` / `-test` overrides).
- `vp` drives every command. Root scripts: `build`, `dev`, `check`, `test`, `prepare`. Per-package scripts collapse to `"check": "vp check"`.
- Oxlint and Oxfmt configured **inside the root `vite.config.ts`** under `lint` and `fmt`. No standalone `.oxlintrc.json` or `.oxfmtrc.json`.
- ESLint, Prettier, `prettier-plugin-tailwindcss`, `@tanstack/eslint-config`, `vite-tsconfig-paths`, and `tsconfig.lint.json` are gone.
- `turbo.json` collapses to `{ "$schema": "...", "ui": "tui", "tasks": {} }`. Turbo stays as a transitive dep but does not orchestrate anything.
- `apps/web/vite.config.ts` declares a `run.tasks.build` Vite Task with proper input globs.
- `.vite-hooks/pre-commit` runs `vp staged`. `AGENTS.md` carries the Vite+ block. `.vscode/` configures the `oxc.oxc-vscode` formatter and `routeTree.gen.ts` excludes. `.cursor/rules/viteplus.mdc` symlinks to `AGENTS.md`.

## Workflow

Track progress with this checklist:

```
- [ ] Phase 0: Pin engines and Prettier baseline
- [ ] Phase 1: TypeScript 6 and dependency bumps
- [ ] Phase 2: Oxfmt and Oxlint via skills
- [ ] Phase 3: vp migrate and hand-merge
- [ ] Phase 4: Verify and clean up
```

### Phase 0 — Pin engines and Prettier baseline

In the root `package.json`:

- Set `"packageManager": "pnpm@10.33.2"` (or current latest 10.x).
- Set `"engines": { "node": ">=22.12.0" }`.

Update `.prettierrc` (still Prettier at this stage):

```json
{
  "endOfLine": "lf",
  "semi": false,
  "singleQuote": true,
  "tabWidth": 2,
  "trailingComma": "es5",
  "printWidth": 80,
  "plugins": ["prettier-plugin-tailwindcss"],
  "tailwindStylesheet": "packages/ui/src/styles/globals.css",
  "tailwindFunctions": ["cn", "cva"]
}
```

Update `.prettierignore` to add `**/routeTree.gen.ts` under an "Auto-generated files" comment, alongside the existing dist/node_modules/turbo/output ignores.

Run Prettier across the repo to normalise style. It will rewrite `routeTree.gen.ts` to single quotes; that's expected — TanStack regenerates it the same way.

### Phase 1 — TypeScript 6 and dependency bumps

Bump TypeScript to `~6.0.2` in root, `apps/web`, and `packages/ui` `package.json`. Update the lockfile.

In `apps/web/package.json`:

- Pin `@tanstack/react-router`, `@tanstack/react-start`, and `@tanstack/router-plugin` to `"latest"`.
- Add `@tanstack/react-devtools`, `@tanstack/react-router-devtools`, `@tanstack/react-router-ssr-query`, all `"latest"`.
- Replace `"nitro": "latest"` with `"nitro": "npm:nitro-nightly@latest"`.
- Bump `@vitejs/plugin-react` to `^6.0.1`, `vite` to `^8.0.0`.
- Add `vitest: ^4.1.5`, `@testing-library/dom: ^10.4.1`, `@testing-library/react: ^16.3.0`, `jsdom: ^28.1.0`.
- Add `"@tanstack/devtools-vite": "latest"` to devDependencies.
- Remove `vite-tsconfig-paths` (Vite 8 + TS 6 has built-in tsconfig paths support).

Rewrite `apps/web/vite.config.ts`:

```ts
import { defineConfig } from 'vite'
import { devtools } from '@tanstack/devtools-vite'
import { tanstackStart } from '@tanstack/react-start/plugin/vite'
import viteReact from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { nitro } from 'nitro/vite'

const config = defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [
    devtools(),
    nitro({ rollupConfig: { external: [/^@sentry\//] } }),
    tailwindcss(),
    tanstackStart(),
    viteReact(),
  ],
})

export default config
```

In **both** `apps/web/tsconfig.json` and `packages/ui/tsconfig.json`, **remove `"baseUrl": "."`**. TS 6 derives the base URL from the config location and warns when `baseUrl` is set alongside `paths`. Keep `paths` exactly as-is.

Run `pnpm install`, then confirm `tsc --noEmit` and `vite build` still pass before continuing.

### Phase 2 — Oxfmt and Oxlint via skills

These migrations are mechanical but fiddly; pull in the official migration skills instead of guessing flags. The repo originally used `skills.sh` (a helper that fetches `migrate-oxfmt` and `migrate-oxlint` from `oxc-project/oxc` into `.agents/skills/<name>/SKILL.md` and writes `skills-lock.json`). Run:

```bash
./skills.sh add migrate-oxfmt migrate-oxlint
```

If `skills.sh` (or an equivalent installer) is unavailable, fetch the two `SKILL.md` files manually from `https://github.com/oxc-project/oxc/tree/main/skills/migrate-oxfmt` and `migrate-oxlint`, drop them under `.agents/skills/<name>/SKILL.md`, and read both files end-to-end.

Then follow the skills. Hit these specific points:

- Run `npx @oxlint/migrate --type-aware` from the repo root. In the generated `.oxlintrc.json`, set `categories.correctness` to `"off"` so rules are opted into explicitly. Use this ignore set: `**/.nx/**`, `**/.svelte-kit/**`, `**/.tanstack/**`, `**/.turbo/**`, `**/.output/**`, `**/build/**`, `**/coverage/**`, `**/dist/**`, `**/snap/**`, `**/vite.config.*.timestamp-*.*`.
- Generate `.oxfmtrc.json` mirroring the Prettier config (`singleQuote`, `semi`, `trailingComma`, `printWidth`, `endOfLine`). Set `sortTailwindcss` with `stylesheet: 'packages/ui/src/styles/globals.css'` and `functions: ['cn', 'cva']`. Set `sortPackageJson: false`. Ignore the same dirs Prettier did, **including `**/routeTree.gen.ts`**.
- Add `oxlint: ^1.62.0` and `oxfmt: ^0.47.0` to root devDependencies.
- In every `package.json`, swap scripts to `"lint": "oxlint"`, `"format": "oxfmt"`, `"format:check": "oxfmt --check"`.
- Delete `apps/web/eslint.config.js`, `packages/ui/eslint.config.ts`, `packages/ui/tsconfig.lint.json`, `.prettierrc`, `.prettierignore`.
- Drop `eslint`, `@tanstack/eslint-config`, `prettier`, `prettier-plugin-tailwindcss` from every `package.json`.
- Run `oxfmt` once and let it normalise the codebase. Hand-fix any files that don't auto-fix; in this template that's typically `apps/web/src/router.tsx`, `apps/web/src/routes/__root.tsx`, `apps/web/src/routes/index.tsx`, `packages/ui/src/components/button.tsx`, `packages/ui/src/lib/utils.ts`, plus Tailwind-class re-sorting in `packages/ui/src/styles/globals.css`.
- Update `pnpm-workspace.yaml` to use single-quoted glob entries (`'apps/*'`, `'packages/*'`) — Oxfmt prefers single quotes in YAML.

After this phase, `pnpm install && pnpm -r lint && pnpm -r format:check && pnpm -r typecheck` should be green.

Keep the stamped skills around through Phase 3 in case re-runs are needed; remove them in Phase 4.

### Phase 3 — `vp migrate` and hand-merge

Run the official Vite+ migrator from the repo root:

```bash
pnpm dlx vite-plus migrate
```

It performs the following automatically:

- Adds `vite-plus` to `pnpm-workspace.yaml`'s `catalog` and writes `overrides` so `vite` and `vitest` resolve to `npm:@voidzero-dev/vite-plus-core@latest` and `npm:@voidzero-dev/vite-plus-test@latest`. Adds `peerDependencyRules.allowAny: [vite, vitest]`.
- Pins `vite`, `vitest`, `vite-plus` to `"catalog:"` in every consuming package.
- Replaces `import { defineConfig } from 'vite'` with `import { defineConfig } from 'vite-plus'` in `apps/web/vite.config.ts`.
- Adds `prepare: "vp config"` to root `package.json`. Drops standalone `oxlint`/`oxfmt` deps in favor of the bundled versions in `vite-plus`.
- Creates a root `vite.config.ts` with a `defineConfig({ fmt, lint, staged })` skeleton.
- Adds `.vite-hooks/pre-commit` containing `vp staged`.
- Adds `.vscode/extensions.json` recommending `VoidZero.vite-plus-extension-pack` and `.vscode/settings.json` wiring `oxc.oxc-vscode` as the default formatter.
- Adds the Vite+ block to `AGENTS.md` between `<!--VITE PLUS START-->` and `<!--VITE PLUS END-->`.
- Adds `.cursor/rules/viteplus.mdc` pointing at `../../AGENTS.md`.

The migrator covers ~80%. Now hand-merge the rest:

**1. Migrate Oxlint and Oxfmt config into the root `vite.config.ts`**, then delete `.oxlintrc.json` and `.oxfmtrc.json` (Vite+ no longer reads them). Use this curated, type-aware shape — the raw output of `@oxlint/migrate` is verbose and most rules are already on by default once the right plugin set is opted in:

```ts
import { defineConfig } from 'vite-plus'

export default defineConfig({
  staged: { '*': 'vp check --fix' },
  fmt: {
    endOfLine: 'lf',
    semi: false,
    singleQuote: true,
    tabWidth: 2,
    trailingComma: 'es5',
    printWidth: 80,
    sortTailwindcss: {
      stylesheet: 'packages/ui/src/styles/globals.css',
      functions: ['cn', 'cva'],
    },
    sortPackageJson: false,
    ignorePatterns: [
      '.nitro/',
      '.tanstack/',
      '.vinxi/',
      'pnpm-lock.yaml',
      '**/routeTree.gen.ts',
    ],
  },
  lint: {
    plugins: ['typescript', 'import', 'node'],
    options: { typeAware: true, typeCheck: true },
    rules: {
      'no-shadow': 'warn',
      'typescript/array-type': ['error', { default: 'generic', readonly: 'generic' }],
      'typescript/ban-ts-comment': ['error', { 'ts-expect-error': false, 'ts-ignore': 'allow-with-description' }],
      'typescript/consistent-type-imports': ['error', { prefer: 'type-imports' }],
      'typescript/no-inferrable-types': ['error', { ignoreParameters: true }],
      'typescript/no-namespace': 'error',
      'typescript/no-unnecessary-condition': 'error',
      'typescript/prefer-for-of': 'warn',
      'import/consistent-type-specifier-style': ['error', 'prefer-top-level'],
      'import/first': 'error',
      'import/no-commonjs': 'error',
      'import/no-duplicates': 'error',
      'unicorn/prefer-node-protocol': 'error',
    },
    ignorePatterns: [
      '**/.nx/**',
      '**/.svelte-kit/**',
      '**/.tanstack/**',
      '**/.turbo/**',
      '**/.output/**',
      '**/routeTree.gen.ts',
      '**/vite.config.*.timestamp-*.*',
    ],
  },
})
```

`options: { typeAware: true, typeCheck: true }` is what unlocks rules like `typescript/no-unnecessary-condition` without the noisy default-correctness explosion. `unicorn` is enabled implicitly via the rule reference; it does not need to appear in `plugins`.

**2. Collapse per-package scripts.** In `apps/web/package.json` and `packages/ui/package.json`, replace the entire `scripts` block with:

```json
"scripts": {
  "check": "vp check"
}
```

Drop `lint`, `format`, `format:check`, `typecheck`, `dev`, `build`, `preview` — Vite+ task graph picks them up.

**3. Settle root `package.json` scripts** to:

```json
"scripts": {
  "build": "vp run -r build",
  "dev": "vp run web#dev",
  "check": "vp check",
  "test": "vp test",
  "prepare": "vp config"
}
```

**4. Collapse `turbo.json`** to:

```json
{
  "$schema": "https://turbo.build/schema.json",
  "ui": "tui",
  "tasks": {}
}
```

Leave `turbo` in devDependencies (Vite+ may still use parts of it) but stop driving anything through it.

**5. Move build-task wiring** into `apps/web/vite.config.ts` so `vp run build` knows the inputs and env:

```ts
const config = defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [/* ...as before... */],
  run: {
    tasks: {
      build: {
        command: 'vp build',
        env: ['NODE_ENV'],
        input: [
          { auto: true },
          '.env*',
          '!.output/**',
          '!node_modules/.nitro/**',
        ],
      },
    },
  },
})
```

**6. Add `routeTree.gen.ts` excludes** to `.vscode/settings.json` so VS Code stops indexing/saving over it:

```json
{
  "files.watcherExclude": { "**/routeTree.gen.ts": true },
  "search.exclude":       { "**/routeTree.gen.ts": true },
  "files.readonlyInclude":{ "**/routeTree.gen.ts": true },
  "editor.defaultFormatter": "oxc.oxc-vscode",
  "[javascript]":      { "editor.defaultFormatter": "oxc.oxc-vscode" },
  "[javascriptreact]": { "editor.defaultFormatter": "oxc.oxc-vscode" },
  "[typescript]":      { "editor.defaultFormatter": "oxc.oxc-vscode" },
  "[typescriptreact]": { "editor.defaultFormatter": "oxc.oxc-vscode" },
  "oxc.fmt.configPath": "./vite.config.ts",
  "editor.formatOnSave": true,
  "editor.formatOnSaveMode": "file",
  "editor.codeActionsOnSave": { "source.fixAll.oxc": "explicit" }
}
```

### Phase 4 — Verify and clean up

Run, in order:

```bash
pnpm install
vp config        # idempotently re-stamps hooks and AGENTS.md
vp check         # format + lint + typecheck across the workspace
vp test          # vitest, will be a no-op until tests exist
vp run -r build  # full build through the Vite+ task graph
vp run web#dev   # smoke test dev server
```

Everything must be green. If the `lint` block surfaces rules the user didn't intend to opt into, prune them from `vite.config.ts` rather than disabling them per-file.

After green, delete the temporary skills artifacts in a final cleanup commit: `.agents/skills/migrate-oxfmt/`, `.agents/skills/migrate-oxlint/`, any `.claude/skills/migrate-*` symlinks, and `skills-lock.json` (if present).

## Out of scope

This skill intentionally does not:

- Change app source code beyond what `oxfmt` rewrites.
- Add tests; `vp test` will be wired but inert until `*.test.ts(x)` files exist.
- Pin `vite-plus` to a specific version — the catalog is `latest` on purpose so `vp config` keeps it in step.
- Touch git hooks beyond `.vite-hooks/pre-commit`. If the repo uses Husky or lint-staged, remove them; `vp staged` replaces both.

When in doubt, prefer the smallest diff that lets `vp check && vp test && vp run -r build` pass. The Vite+ task graph rewards shrinking config, not growing it.

## Reference: original commit sequence

The migration this skill encodes was originally landed as 11 commits. Use them as a sanity check if a phase goes sideways:

1. Add `**/routeTree.gen.ts` to `.prettierignore`.
2. Switch Prettier to `singleQuote: true`; bump pnpm to 10, Node to >=22.12.
3. TypeScript bump to `~6.0.2` (root + lockfile).
4. TanStack `latest`, devtools, Vite 8, vitest, drop `vite-tsconfig-paths`, `nitro-nightly`, switch `apps/web/vite.config.ts` to `resolve.tsconfigPaths`.
5. Drop `baseUrl` from both `tsconfig.json` files.
6. Generate `.oxlintrc.json` and `.oxfmtrc.json`; delete ESLint/Prettier configs and deps; swap scripts to `oxlint`/`oxfmt`.
7. Remove the temporary `.agents/skills/migrate-ox*` and `skills-lock.json`.
8. `vp migrate` output: catalog, overrides, `vite-plus` import, `.vite-hooks/pre-commit`, `.vscode/*`, `AGENTS.md` block, `.cursor/rules/viteplus.mdc`, root `vite.config.ts` skeleton.
9. Collapse the verbose oxlint rules into the curated type-aware set; add VS Code `routeTree.gen.ts` excludes.
10. First pass at `vp` scripts (still keeps Turbo lint/format/typecheck).
11. Final cleanup: every package collapses to `"check": "vp check"`, `turbo.json` becomes `{ "tasks": {} }`, root `dev`/`build` move to `vp run`, `apps/web/vite.config.ts` gains the `run.tasks.build` block.
