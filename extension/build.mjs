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
const defaultWebOrigin = 'http://localhost:5173'

function configuredOrigin(value) {
  let url
  try {
    url = new URL(value)
  } catch {
    throw new Error(`CLEARTERMS_WEB_ORIGIN must be an absolute HTTP(S) origin, got: ${value}`)
  }
  if (!['http:', 'https:'].includes(url.protocol) || url.origin !== value || url.pathname !== '/') {
    throw new Error(`CLEARTERMS_WEB_ORIGIN must be an HTTP(S) origin without a path, got: ${value}`)
  }
  return url.origin
}

const webOrigin = configuredOrigin(process.env.CLEARTERMS_WEB_ORIGIN ?? defaultWebOrigin)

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
    CLEARTERMS_WEB_ORIGIN: JSON.stringify(webOrigin),
  },
}

function copyPublic() {
  // public/ holds the manifest, popup markup/styles, and icons.
  cpSync(resolve(root, 'public'), outdir, { recursive: true })
  const manifestPath = resolve(outdir, 'manifest.json')
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
  const webMatch = `${webOrigin}/*`
  manifest.host_permissions = [webMatch]
  manifest.content_scripts = manifest.content_scripts.map((script) => ({
    ...script,
    matches: [webMatch],
  }))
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
