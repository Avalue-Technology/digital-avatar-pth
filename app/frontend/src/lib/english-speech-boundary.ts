/** Conservative English sentence boundaries for incremental TTS input. */
const ABBREVIATIONS =
  /^(?:mr|mrs|ms|dr|prof|sr|jr|st|mt|vs|etc|no|fig|inc|ltd|dept|approx|e\.g|i\.e|a\.m|p\.m)\.$/i
const ACRONYM = /^(?:[A-Za-z]\.){2,}$/
const INITIAL = /^[A-Z]\.$/

function wordCount(text: string): number {
  return text
    .trim()
    .split(/\s+/)
    .filter((word) => /[A-Za-z0-9]/.test(word)).length
}

function isPeriodEnd(text: string, index: number): boolean {
  const next = text[index + 1]
  // One-character lookahead avoids cutting a decimal, hostname or abbreviation
  // while its next token is still arriving. Final flush handles end-of-answer.
  if (!next || !/[\s"'”’)]/.test(next)) return false
  if (text[index - 1] === '.' || next === '.') return false
  const prefix = text.slice(0, index + 1)
  const token = prefix.match(/\S+$/)?.[0].replace(/^["'(“‘]+/, '') ?? ''
  if (ABBREVIATIONS.test(token) || ACRONYM.test(token)) return false
  // Keep personal initials together, but allow station identifiers such as
  // "Elevator C." and "waiting area A." to finish a sentence.
  if (
    INITIAL.test(token) &&
    !/(?:gate|elevator|area|platform|coach|exit|zone|terminal)\s+[A-Z]\.$/i.test(
      prefix,
    )
  )
    return false
  return true
}

export function englishSpeechCut(text: string, maxChars = 80): number {
  const limit = Math.min(text.length, maxChars)
  for (let index = 0; index < limit; index++) {
    const char = text[index]
    if (!/[.!?;\n]/.test(char)) continue
    if (char === '.' && !isPeriodEnd(text, index)) continue
    let end = index + 1
    if (char === '!' || char === '?') {
      while (end < text.length && /[!?]/.test(text[end])) end++
    }
    while (end < text.length && /["'”’)]/.test(text[end])) end++
    // Do not interpret punctuation inside a URL/code as a sentence ending.
    if (end === text.length || !/\s/.test(text[end])) continue
    if (wordCount(text.slice(0, end)) >= 5) return end
  }

  // Preserve the existing 80-character fallback for long sentences. Prefer a
  // word/phrase boundary; safeSpeechChunkCut is applied by the caller as well.
  if (text.length >= maxChars) {
    for (let index = maxChars - 1; index >= 23; index--) {
      if (/[\s,:]/.test(text[index])) return index + 1
    }
    return maxChars
  }
  return 0
}
