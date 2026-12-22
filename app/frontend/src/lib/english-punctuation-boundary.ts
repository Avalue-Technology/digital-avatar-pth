/** Punctuation-only English boundaries. No character-count/whitespace fallback. */
const ABBREVIATIONS =
  /^(?:mr|mrs|ms|dr|prof|sr|jr|st|mt|vs|etc|no|fig|inc|ltd|dept|approx|e\.g|i\.e|a\.m|p\.m)\.$/i
const ACRONYM = /^(?:[A-Za-z]\.){2,}$/
const INITIAL = /^[A-Z]\.$/
const COMMAND =
  '(?:go|walk|turn|take|follow|use|ask|check|visit|wait|keep|stay|complete|present|bring|have)'
const LEFT_COMMAND = new RegExp(
  `^(?:then\\s+)?(?:please\\s+)?${COMMAND}\\b`,
  'i',
)
const RIGHT_COMMAND = new RegExp(
  `^\\s*(?:(?:and\\s+)?then\\s+|and\\s+)?(?:please\\s+)?${COMMAND}\\s`,
  'i',
)

function wordCount(text: string): number {
  return text
    .trim()
    .split(/\s+/)
    .filter((word) => /[A-Za-z0-9]/.test(word)).length
}

function periodEnd(text: string, index: number): boolean {
  const next = text[index + 1]
  if (!next || !/[\s"'”’)]/.test(next)) return false
  if (text[index - 1] === '.' || next === '.') return false
  const prefix = text.slice(0, index + 1)
  // List item numbers are not spoken sentence endings.
  if (/(?:^|\n)\s*(?:[-*]\s*)?\d+\.$/.test(prefix)) return false
  const token = prefix.match(/\S+$/)?.[0].replace(/^["'(“‘]+/, '') ?? ''
  if (ABBREVIATIONS.test(token) || ACRONYM.test(token)) return false
  if (
    INITIAL.test(token) &&
    !/(?:gate|elevator|area|platform|coach|exit|zone|terminal)\s+[A-Z]\.$/i.test(
      prefix,
    )
  )
    return false
  return true
}

function endAfterClosers(text: string, index: number): number {
  let end = index + 1
  while (end < text.length && /[!?]/.test(text[end])) end++
  while (end < text.length && /["'”’)]/.test(text[end])) end++
  return end < text.length && /\s/.test(text[end]) ? end : 0
}

function enclosed(text: string, index: number): boolean {
  let depth = 0,
    quote = false
  for (const char of text.slice(0, index)) {
    if (char === '"' || char === '“' || char === '”') quote = !quote
    if (char === '(' || char === '[' || char === '{') depth++
    if (char === ')' || char === ']' || char === '}')
      depth = Math.max(0, depth - 1)
  }
  return quote || depth > 0
}

function commaEnd(text: string, index: number): boolean {
  if (text[index + 1] !== ' ' && text[index + 1] !== '\n') return false
  const left = text.slice(0, index).trim()
  if (wordCount(left) < 5 || !LEFT_COMMAND.test(left)) return false
  // An earlier uncut comma may be a list or an inserted description. Keep the
  // whole phrase rather than guessing which comma closes the construction.
  if (left.includes(',') || enclosed(text, index)) return false
  // Do not separate a verb from its required following clause.
  if (
    /^(?:please\s+)?(?:check|ask|have)\b/i.test(left) &&
    /\b(?:if|whether|that)\b/i.test(left)
  )
    return false
  // Only a known command continuation is admitted. Condition openings, lists,
  // appositives, numbers with grouping commas and unknown prose remain intact.
  return RIGHT_COMMAND.test(text.slice(index + 1))
}

export function englishPunctuationCut(text: string): number {
  // Prefer a complete sentence if it is already available in this delta.
  for (let index = 0; index < text.length; index++) {
    const char = text[index]
    if (!/[.!?]/.test(char)) continue
    if (char === '.' && !periodEnd(text, index)) continue
    const end = endAfterClosers(text, index)
    if (end && wordCount(text.slice(0, end)) >= 5) return end
  }
  for (let index = 0; index < text.length; index++) {
    if (text[index] === ',' && commaEnd(text, index)) return index + 1
  }
  // No safe punctuation yet: wait. End-of-answer flush emits the final tail.
  return 0
}
