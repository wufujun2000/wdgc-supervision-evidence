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

  it('小文件强制模式也优先调用微信原生压缩', async () => {
    const originalSize = 2 * 1024 * 1024
    const compressedSize = 512 * 1024
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'raw.mp4', size: originalSize, duration: 30 }] })
    })
    const uniCompressVideo = vi.fn()
    const wxCompressVideo = vi.fn((options: CompressVideoMockOptions) => {
      options.success({ tempFilePath: 'wx-compressed.mp4', size: compressedSize / 1024 })
    })
    const stat = vi.fn((options: { success: (result: { stats: { size: number } }) => void }) => {
      options.success({ stats: { size: compressedSize + 13 } })
    })
    vi.stubGlobal('uni', { chooseMedia, compressVideo: uniCompressVideo })
    vi.stubGlobal('wx', {
      compressVideo: wxCompressVideo,
      getFileSystemManager: () => ({ stat }),
    })

    const result = await captureVideoFromCamera({ maxDurationSec: 30, forceCompress: true })

    expect(wxCompressVideo).toHaveBeenCalledOnce()
    expect(uniCompressVideo).not.toHaveBeenCalled()
    expect(result).toMatchObject({
      tempFilePath: 'wx-compressed.mp4',
      originalSize,
      size: compressedSize + 13,
      compressed: true,
    })
    expect(stat).toHaveBeenCalledOnce()
  })

  it.each(['fail', 'invalid'])('stat %s 分支拒绝采集，不使用近似尺寸继续上传', async (mode) => {
    const originalSize = 2 * 1024 * 1024
    const compressedSize = 512 * 1024
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'raw.mp4', size: originalSize, duration: 30 }] })
    })
    const wxCompressVideo = vi.fn((options: CompressVideoMockOptions) => {
      options.success({ tempFilePath: 'wx-compressed.mp4', size: compressedSize / 1024 })
    })
    const stat = vi.fn((options: {
      success: (result: { stats: { size: number } }) => void
      fail: (error: { errMsg: string }) => void
    }) => {
      if (mode === 'fail')
        options.fail({ errMsg: 'stat:fail' })
      else
        options.success({ stats: { size: -1 } })
    })
    vi.stubGlobal('uni', { chooseMedia })
    vi.stubGlobal('wx', {
      compressVideo: wxCompressVideo,
      getFileSystemManager: () => ({ stat }),
    })

    await expect(captureVideoFromCamera({ maxDurationSec: 30, forceCompress: true })).rejects.toThrow(
      mode === 'fail' ? '读取视频实际大小失败' : '有效的视频字节数',
    )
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
      compressionError: 'compressVideo:fail',
      shouldChunkUpload: true,
    })
  })
})
