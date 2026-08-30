// Bundles each src entrypoint to a flat classic-script file, then copies
// public/* verbatim. By default it produces the two checked-in unpacked
// extensions: dist-vm/ and dist-local/. Kept dependency-free beyond esbuild —
// MV3 loads the emitted files directly.

import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import * as esbuild from 'esbuild'

const root = dirname(fileURLToPath(import.meta.url))
const watch = process.argv.includes('--watch')
const targetArg = process.argv.find((arg) => arg.startsWith('--target='))?.slice('--target='.length)
const defaultWebOrigin = 'http://20.120.20.113'
const localhostWebOrigin = 'http://localhost:5173'

function validateWebOrigin(raw) {
  let url
  try {
    url = new URL(raw)
  } catch {
    throw new Error(`CLEARTERMS_WEB_ORIGIN must be an absolute HTTP URL, got: ${raw}`)
  }
  if (url.protocol !== 'http:' || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error(
      `CLEARTERMS_WEB_ORIGIN must be an origin-only HTTP URL, got: ${raw}`,
    )
  }
  return url.origin
}

const targets = {
  vm: {
    outdir: 'dist-vm',
    // An override is useful when preparing an artifact for a replacement VM.
    origin: validateWebOrigin(process.env.CLEARTERMS_VM_WEB_ORIGIN ?? defaultWebOrigin),
  },
  local: {
    outdir: 'dist-local',
    origin: localhostWebOrigin,
  },
}

if (targetArg && !(targetArg in targets)) {
  throw new Error(`Unknown build target ${targetArg}; use vm or local.`)
}
if (watch && !targetArg) {
  throw new Error('Watch mode requires one target: --target=vm or --target=local.')
}

const selectedTargets = targetArg ? [targets[targetArg]] : Object.values(targets)

// esbuild emits ESM by default; MV3 content scripts must be classic scripts and
// the worker is registered as one too (manifest omits "type":"module"), so we
// bundle every entrypoint to a self-contained IIFE.
const baseOptions = {
  entryPoints: [
    resolve(root, 'src/background.ts'),
    resolve(root, 'src/content-detector.ts'),
    resolve(root, 'src/content-token.ts'),
    resolve(root, 'src/popup.ts'),
  ],
  bundle: true,
  format: 'iife',
  target: 'chrome110',
  logLevel: 'info',
}

function copyPublic(outdir, webOrigin) {
  // public/ holds the manifest, popup markup/styles, and icons. The manifest
  // cannot read the bundle's constants, so write its origin declarations from
  // the same validated build value.
  cpSync(resolve(root, 'public'), outdir, { recursive: true })
  const manifestPath = resolve(outdir, 'manifest.json')
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
  const originMatches = [`${webOrigin}/*`]
  manifest.host_permissions = originMatches
  manifest.content_scripts[0].matches = originMatches
  writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`)
}

if (watch) {
  const target = selectedTargets[0]
  const outdir = resolve(root, target.outdir)
  rmSync(outdir, { recursive: true, force: true })
  mkdirSync(outdir, { recursive: true })
  const ctx = await esbuild.context({
    ...baseOptions,
    outdir,
    define: { __CLEARTERMS_WEB_ORIGIN__: JSON.stringify(target.origin) },
  })
  await ctx.rebuild()
  copyPublic(outdir, target.origin)
  await ctx.watch()
  console.log('watching… (public/ is copied once; rerun build to refresh it)')
} else {
  for (const target of selectedTargets) {
    const outdir = resolve(root, target.outdir)
    rmSync(outdir, { recursive: true, force: true })
    mkdirSync(outdir, { recursive: true })
    await esbuild.build({
      ...baseOptions,
      outdir,
      define: { __CLEARTERMS_WEB_ORIGIN__: JSON.stringify(target.origin) },
    })
    copyPublic(outdir, target.origin)
  }
}
