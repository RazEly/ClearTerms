/** A compact, recognizable label for a source in list views. */
export function formatAnalysisSource(url: string | null | undefined) {
  if (!url) return 'Pasted text'

  try {
    return new URL(url).hostname
  } catch {
    // The API normally stores absolute URLs. Keep malformed legacy data useful
    // without exposing its path in the compact History list.
    const site = url.replace(/^[a-z][a-z\d+.-]*:\/\//i, '').split('/')[0]
    return site || url
  }
}
