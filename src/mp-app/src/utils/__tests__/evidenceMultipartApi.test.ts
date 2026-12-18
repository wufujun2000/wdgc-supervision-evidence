import { describe, expect, it, vi } from 'vitest'
import {
  EVIDENCE_CHUNK_TIMEOUT_MS,
  EVIDENCE_COMPLETE_TIMEOUT_MS,
  EvidenceMultipartAPI,
} from '@/api/module_evidence'

const { http } = vi.hoisted(() => ({
  http: {
    Get: vi.fn(),
    Post: vi.fn(),
    Put: vi.fn(),
    Delete: vi.fn(),
  },
}))

vi.mock('@/http', () => ({ http }))

describe('evidenceMultipartAPI', () => {
  it('sends raw ArrayBuffer chunks with octet-stream, SHA256, and 60s timeout', () => {
    const bytes = new Uint8Array([1, 2, 3]).buffer
    const sha256 = 'a'.repeat(64)

    EvidenceMultipartAPI.uploadChunk('session/1', 0, bytes, sha256)

    expect(http.Put).toHaveBeenCalledWith(
      '/mp/evidence/multipart/session%2F1/chunks/0',
      bytes,
      {
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Chunk-SHA256': sha256,
        },
        meta: { silent: true, timeout: EVIDENCE_CHUNK_TIMEOUT_MS },
      },
    )
    expect(EVIDENCE_CHUNK_TIMEOUT_MS).toBe(60_000)
  })

  it('uses the evidence multipart endpoints including <=5MiB files', () => {
    EvidenceMultipartAPI.init({
      project_id: 1,
      filename: 'photo.jpg',
      file_size: 1024,
      sha256: 'b'.repeat(64),
      content_type: 'image/jpeg',
    })
    EvidenceMultipartAPI.complete('session-1')
    EvidenceMultipartAPI.abort('session-1')

    expect(http.Post).toHaveBeenNthCalledWith(1, '/mp/evidence/multipart/init', expect.objectContaining({ file_size: 1024 }), expect.anything())
    expect(http.Post).toHaveBeenNthCalledWith(2, '/mp/evidence/multipart/session-1/complete', undefined, {
      meta: { silent: true, timeout: EVIDENCE_COMPLETE_TIMEOUT_MS },
    })
    expect(http.Delete).toHaveBeenCalledWith('/mp/evidence/multipart/session-1', undefined, expect.anything())
    expect(EVIDENCE_COMPLETE_TIMEOUT_MS).toBe(15 * 60 * 1000)
  })
})
