// Bundles each src entrypoint to a flat classic-script file in dist/, then
// copies public/* verbatim. `node build.mjs --watch` rebuilds on change.
// Kept dependency-free beyond esbuild — MV3 loads the emitted files directly.

import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import * as esbuild from 'esbuild'

const root = dirname(fileURLToPath(import.meta.url))
const outdir = resolve(root, 'dist')
const watch = process.argv.includes('--watch')
const defaultWebOrigin = 'http://20.120.20.113'
const localhostWebOrigin = 'http://localhost:5173'

function webOriginFromEnvironment() {
  const raw = process.env.CLEARTERMS_WEB_ORIGIN ?? defaultWebOrigin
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

const webOrigin = webOriginFromEnvironment()
// A local app (or the standard SSH tunnel) remains an automatic fallback when
// the preferred VM cannot be reached. Dedupe makes an explicitly local build
// local-only.
const webOrigins = [...new Set([webOrigin, localhostWebOrigin])]

// esbuild emits ESM by default; MV3 content scripts must be classic scripts and
// the worker is registered as one too (manifest omits "type":"module"), so we
// bundle every entrypoint to a self-contained IIFE.
const options = {
  entryPoints: [
    resolve(root, 'src/background.ts'),
    resolve(root, 'src/content-detector.ts'),
    resolve(root, 'src/content-token.ts'),
    resolve(root, 'src/popup.ts'),
  ],
  bundle: true,
  format: 'iife',
  target: 'chrome110',
  outdir,
  logLevel: 'info',
  define: {
    __CLEARTERMS_WEB_ORIGINS__: JSON.stringify(webOrigins),
  },
}

function copyPublic() {
  // public/ holds the manifest, popup markup/styles, and icons. The manifest
  // cannot read the bundle's constants, so write its origin declarations from
  // the same validated build value.
  cpSync(resolve(root, 'public'), outdir, { recursive: true })
  const manifestPath = resolve(outdir, 'manifest.json')
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
  const originMatches = webOrigins.map((origin) => `${origin}/*`)
  manifest.host_permissions = originMatches
  manifest.content_scripts[0].matches = originMatches
  writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`)
}

rmSync(outdir, { recursive: true, force: true })
mkdirSync(outdir, { recursive: true })

if (watch) {
  const ctx = await esbuild.context(options)
  await ctx.rebuild()
  copyPublic()
  await ctx.watch()
  console.log('watching… (public/ is copied once; rerun build to refresh it)')
} else {
  await esbuild.build(options)
  copyPublic()
}
