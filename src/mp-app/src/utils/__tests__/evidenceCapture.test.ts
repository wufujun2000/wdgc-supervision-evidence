import { afterEach, describe, expect, it, vi } from 'vitest'
import { captureVideoFromCamera } from '@/utils/evidenceCapture'

interface ChooseMediaMockOptions {
  sourceType: string[]
  maxDuration: number
  success: (result: { tempFiles: Array<{ tempFilePath: string, size: number, duration: number }> }) => void
}

interface CompressVideoMockOptions {
  src: string
  success: (result: { tempFilePath: string, size: number }) => void
  fail: (error: { errMsg: string }) => void
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('captureVideoFromCamera', () => {
  it.each([30, 60])('保留 %is 档位原片体积并返回压缩后体积', async (maxDurationSec) => {
    const originalSize = 8 * 1024 * 1024
    const compressedSize = 2 * 1024 * 1024
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({
        tempFiles: [{ tempFilePath: 'raw.mp4', size: originalSize, duration: maxDurationSec }],
      })
    })
    const compressVideo = vi.fn((options: CompressVideoMockOptions) => {
      options.success({ tempFilePath: 'compressed.mp4', size: compressedSize / 1024 })
    })
    vi.stubGlobal('uni', { chooseMedia, compressVideo })

    const result = await captureVideoFromCamera({ maxDurationSec })

    expect(chooseMedia).toHaveBeenCalledWith(expect.objectContaining({
      sourceType: ['camera'],
      maxDuration: maxDurationSec,
    }))
    expect(result).toMatchObject({
      tempFilePath: 'compressed.mp4',
      originalSize,
      size: compressedSize,
      duration: maxDurationSec,
      compressed: true,
      shouldChunkUpload: false,
    })
  })

  it('压缩失败时保留原文件并明确标记未压缩', async () => {
    const originalSize = 6 * 1024 * 1024
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'raw.mp4', size: originalSize, duration: 30 }] })
    })
    const compressVideo = vi.fn((options: CompressVideoMockOptions) => {
      options.fail({ errMsg: 'compressVideo:fail' })
    })
    vi.stubGlobal('uni', { chooseMedia, compressVideo })

    const result = await captureVideoFromCamera({ maxDurationSec: 30 })

    expect(result).toMatchObject({
      tempFilePath: 'raw.mp4',
      originalSize,
      size: originalSize,
      compressed: false,
      shouldChunkUpload: true,
    })
  })
})
