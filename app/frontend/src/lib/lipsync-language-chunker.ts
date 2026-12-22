import { safeSpeechChunkCut } from './speech-chunk-boundary'
import { englishSpeechCut } from './english-speech-boundary'

export class LipsyncTextChunker {
  private buffer = ''
  private chineseSeen = false

  private static readonly MIN_CHARS = 24
  private static readonly MAX_CHARS = 80
  private static readonly SENTENCE_END = /[\u3002\uff01\uff1f!?\uff1b;\n]/
  private static readonly SOFT_BREAK = /[\uff0c,\u3001\uff1a:\s]/

  constructor(
    private readonly englishSentences = true,
    chineseVoice = false,
  ) {
    this.chineseSeen = chineseVoice
  }

  private chineseCut(): number {
    if (this.buffer.length < LipsyncTextChunker.MIN_CHARS) return 0
    let cut = -1
    const searchLimit = Math.min(
      this.buffer.length,
      LipsyncTextChunker.MAX_CHARS,
    )
    for (
      let index = LipsyncTextChunker.MIN_CHARS - 1;
      index < searchLimit;
      index++
    ) {
      if (LipsyncTextChunker.SENTENCE_END.test(this.buffer[index])) {
        cut = index + 1
        break
      }
    }
    if (cut < 0 && this.buffer.length >= LipsyncTextChunker.MAX_CHARS) {
      for (
        let index = LipsyncTextChunker.MAX_CHARS - 1;
        index >= LipsyncTextChunker.MIN_CHARS - 1;
        index--
      ) {
        if (LipsyncTextChunker.SOFT_BREAK.test(this.buffer[index])) {
          cut = index + 1
          break
        }
      }
      if (cut < 0) cut = LipsyncTextChunker.MAX_CHARS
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
      const proposed =
        !this.englishSentences || this.chineseSeen
          ? this.chineseCut()
          : englishSpeechCut(this.buffer, LipsyncTextChunker.MAX_CHARS)
      const cut = safeSpeechChunkCut(this.buffer, proposed)
      if (cut <= 0) break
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
