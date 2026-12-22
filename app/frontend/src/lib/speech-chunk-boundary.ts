// Keep floor codes, email/URL identifiers and tokens intact across TTS requests.
// A zero cut asks the caller to wait for more text; final flush emits the tail.
export function safeSpeechChunkCut(text: string, proposed: number): number {
  if (proposed <= 0) return 0
  const phrase = /[A-Za-z][A-Za-z0-9'_-]*(?:[ \t]+[A-Za-z][A-Za-z0-9'_-]*)+/g
  const patterns = [
    /B\s*\d+(?:\s*F)?|\d+\s*F|F\s*\d+/gi,
    /[A-Za-z0-9][A-Za-z0-9@._+\-:/]*/g,
    /[BF]\s*$/gi,
    /[A-Za-z][A-Za-z0-9'_-]*[ \t]+$/g,
    /[A-Za-z][ \t]*(?:電梯|电梯)/g,
    /[A-Za-z][ \t]*(?:電梯?|电梯?)$/g,
    phrase,
  ]
  let cut = proposed
  for (const pattern of patterns) {
    for (const match of text.matchAll(pattern)) {
      // Protect short mixed-language names without buffering an English paragraph.
      if (pattern === phrase && match[0].length > 64) continue
      const start = match.index
      const end = start + match[0].length
      const inside = start < cut && cut < end
      const unfinished = end === cut && end === text.length
      if (!inside && !unfinished) continue
      if (start > 0) cut = Math.min(cut, start)
      else if (end < text.length) cut = end
      else return 0
    }
  }
  return cut
}
