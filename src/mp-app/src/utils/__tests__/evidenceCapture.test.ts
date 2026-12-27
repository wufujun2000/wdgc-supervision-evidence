import { afterEach, describe, expect, it, vi } from 'vitest'
import { capturePhotoFromCamera, captureVideoFromCamera } from '@/utils/evidenceCapture'

interface ChooseMediaMockOptions {
  sourceType: string[]
  maxDuration?: number
  success: (result: { tempFiles: Array<{ tempFilePath: string, size: number, duration?: number }> }) => void
}

interface CompressVideoMockOptions {
  src: string
  success: (result: { tempFilePath: string, size: number }) => void
  fail: (error: { errMsg: string }) => void
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('capturePhotoFromCamera', () => {
  it('微信运行态照片采集统一调用 stat 校准真实字节数', async () => {
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'wxfile://tmp/p1.JPG', size: 100 }] })
    })
    const stat = vi.fn((options: { success: (res: { stats: { size: number } }) => void }) => {
      options.success({ stats: { size: 123456 } })
    })
    vi.stubGlobal('uni', { chooseMedia })
    vi.stubGlobal('wx', { getFileSystemManager: () => ({ stat }) })

    const items = await capturePhotoFromCamera(1)

    expect(chooseMedia).toHaveBeenCalledWith(expect.objectContaining({ sourceType: ['camera'] }))
    expect(stat).toHaveBeenCalledOnce()
    expect(items).toEqual([{ tempFilePath: 'wxfile://tmp/p1.JPG', size: 123456 }])
  })

  it('stat 校准后超过 10MB 上限的照片直接拒绝', async () => {
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'wxfile://tmp/big.JPG', size: 100 }] })
    })
    const stat = vi.fn((options: { success: (res: { stats: { size: number } }) => void }) => {
      options.success({ stats: { size: 11 * 1024 * 1024 } })
    })
    vi.stubGlobal('uni', { chooseMedia })
    vi.stubGlobal('wx', { getFileSystemManager: () => ({ stat }) })

    await expect(capturePhotoFromCamera(1)).rejects.toThrow('10MB')
  })

  it.each(['fail', 'invalid'])('照片 stat %s 分支返回泛化证据文件报错', async (mode) => {
    const chooseMedia = vi.fn((options: ChooseMediaMockOptions) => {
      options.success({ tempFiles: [{ tempFilePath: 'wxfile://tmp/p2.JPG', size: 100 }] })
    })
    const stat = vi.fn((options: {
      success: (res: { stats: { size: number } }) => void
      fail: (err: { errMsg: string }) => void
    }) => {
      if (mode === 'fail')
        options.fail({ errMsg: 'stat:fail' })
      else
        options.success({ stats: { size: 0 } })
    })
    vi.stubGlobal('uni', { chooseMedia })
    vi.stubGlobal('wx', { getFileSystemManager: () => ({ stat }) })

    await expect(capturePhotoFromCamera(1)).rejects.toThrow(
      mode === 'fail' ? '读取证据文件实际大小失败' : '有效的证据文件字节数',
    )
  })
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

  it('视频超过 5MB 时优先调用微信原生压缩并用 stat 校准字节数', async () => {
    const originalSize = 6 * 1024 * 1024
    const compressedSize = 2 * 1024 * 1024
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

    const result = await captureVideoFromCamera({ maxDurationSec: 30 })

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
    const originalSize = 6 * 1024 * 1024
    const compressedSize = 2 * 1024 * 1024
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

    await expect(captureVideoFromCamera({ maxDurationSec: 30 })).rejects.toThrow(
      mode === 'fail' ? '读取证据文件实际大小失败' : '有效的证据文件字节数',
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
