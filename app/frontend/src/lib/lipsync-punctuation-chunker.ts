import { safeSpeechChunkCut } from './speech-chunk-boundary'
import { englishPunctuationCut } from './english-punctuation-boundary'

export class LipsyncPunctuationChunker {
  private buffer = ''
  private chineseSeen = false

  private static readonly MIN_CHARS = 24
  private static readonly MAX_CHARS = 80
  private static readonly SENTENCE_END = /[\u3002\uff01\uff1f!?\uff1b;\n]/
  private static readonly SOFT_BREAK = /[\uff0c,\u3001\uff1a:\s]/

  constructor(chineseVoice = false) {
    this.chineseSeen = chineseVoice
  }

  private chineseCut(): number {
    if (this.buffer.length < LipsyncPunctuationChunker.MIN_CHARS) return 0
    let cut = -1
    const searchLimit = Math.min(
      this.buffer.length,
      LipsyncPunctuationChunker.MAX_CHARS,
    )
    for (
      let index = LipsyncPunctuationChunker.MIN_CHARS - 1;
      index < searchLimit;
      index++
    ) {
      if (LipsyncPunctuationChunker.SENTENCE_END.test(this.buffer[index])) {
        cut = index + 1
        break
      }
    }
    if (cut < 0 && this.buffer.length >= LipsyncPunctuationChunker.MAX_CHARS) {
      for (
        let index = LipsyncPunctuationChunker.MAX_CHARS - 1;
        index >= LipsyncPunctuationChunker.MIN_CHARS - 1;
        index--
      ) {
        if (LipsyncPunctuationChunker.SOFT_BREAK.test(this.buffer[index])) {
          cut = index + 1
          break
        }
      }
      if (cut < 0) cut = LipsyncPunctuationChunker.MAX_CHARS
    }
    return cut
  }

  push(delta: string): string[] {
    if (!delta) return []
    this.buffer += delta
    // Once Chinese appears, keep the original Chinese rules for this answer,
    // including later chunks consisting only of English identifiers.
    this.chineseSeen ||= /[\u3400-\u4dbf\u4e00-\u9fff]/.test(delta)
    const chunks: string[] = []
    while (this.buffer) {
      const proposed = this.chineseSeen
        ? this.chineseCut()
        : englishPunctuationCut(this.buffer)
      const cut = safeSpeechChunkCut(this.buffer, proposed)
      if (cut <= 0 || (!this.chineseSeen && cut !== proposed)) break
      const chunk = this.buffer.slice(0, cut).trim()
      this.buffer = this.buffer.slice(cut)
      if (chunk) chunks.push(chunk)
    }
    return chunks
  }

  flush(): string | null {
    const tail = this.buffer.trim()
    this.buffer = ''
    return tail || null
  }
}
