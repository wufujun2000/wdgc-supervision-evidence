import { describe, expect, it } from 'vitest'
import { buildEvidencePocSummary } from '@/utils/evidenceCapture'

describe('buildEvidencePocSummary', () => {
  it('仅导出白名单字段，剔除本地路径、经纬度与原始异常', () => {
    const file = {
      tempFilePath: '/private/tmp/evidence-secret-token.mp4',
      originalSize: 8 * 1024 * 1024,
      size: 2 * 1024 * 1024,
      duration: 30,
      compressed: true,
      shouldChunkUpload: false,
    }
    const location = {
      status: 'success' as const,
      accuracyMeters: 12,
      latitude: 31.2304,
      longitude: 121.4737,
    }

    const summary = buildEvidencePocSummary({
      capturedAt: '2026-12-20T10:00:00.000Z',
      summaryCreatedAt: '2026-12-20T10:05:00.000Z',
      device: 'Android · test-device',
      network: 'wifi',
      projectId: 42,
      media: 'video',
      file,
      location,
      upload: {
        sessionId: 'session-not-exported',
        remoteKey: 'evidence/1/42/session.mp4',
        remoteVersionId: 'version-1',
        legalHoldStatus: 'ON',
      },
      uploadState: 'interrupted',
      progress: { received: 1, total: 4, percent: 25 },
    })
    const serialized = JSON.stringify(summary)

    expect(summary.capturedAt).toBe('2026-12-20T10:00:00.000Z')
    expect(summary.summaryCreatedAt).toBe('2026-12-20T10:05:00.000Z')
    expect(summary.file).toEqual({
      originalSize: file.originalSize,
      finalSize: file.size,
      duration: 30,
      compressed: true,
      compressionRatio: 0.25,
    })
    expect(summary.location).toEqual({ status: 'success', accuracyMeters: 12 })
    expect(summary.progress).toEqual({ state: 'interrupted', received: 1, total: 4, percent: 25 })
    expect(serialized).not.toContain('/private/')
    expect(serialized).not.toContain('secret-token')
    expect(serialized).not.toContain('31.2304')
    expect(serialized).not.toContain('121.4737')
    expect(serialized).not.toContain('session-not-exported')
    expect(serialized).not.toContain('rawError')
    expect(serialized).not.toContain('statusText')
  })
})
