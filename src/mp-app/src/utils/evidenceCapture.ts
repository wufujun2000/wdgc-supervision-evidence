/**
 * 小程序现场强制相机实拍工具与技术上限约束（D-04 / DEC-005）
 *
 * 硬约束：
 * 1. 严禁从手机本地相册选图/选视频上传（所有拍照/录像固定 sourceType: ['camera']）。
 * 2. 微信小程序 wx.chooseMedia / uni.chooseMedia API 单段录像官方硬上限为 60s；
 *    一期推荐建议单段 15~30s（上限锁 60s）以控制文件体积并保障弱网稳定上传。
 * 3. >5MB 阈值仅用于弱网展示提示；所有证据（包括 <=5MB）均通过 evidenceUpload
 *    调用 /api/v1/mp/evidence/multipart，客户端不直连 S3，也不走其他小文件接口。
 * 4. 上传入口：uploadCapturedEvidence(projectId, capturedFile)。当前仅支持 MP-WEIXIN；
 *    真机 readFile 分片读取与 raw ArrayBuffer 请求仍需实机验证。
 */

import type { EvidenceUploadOptions, EvidenceUploadProgress, EvidenceUploadResult, EvidenceUploadTask } from './evidenceUpload'
import { EVIDENCE_CHUNK_SIZE_BYTES, uploadEvidenceFile } from './evidenceUpload'

export const EVIDENCE_CAPTURE_LIMITS = {
  /** 允许的唯一采集来源：禁止 'album' */
  ALLOWED_SOURCE_TYPES: ['camera'] as const,
  /** 单段录像最小时长（秒） */
  MIN_VIDEO_DURATION_SEC: 3,
  /** 微信小程序 chooseMedia 官方录像硬上限（秒） */
  MAX_VIDEO_DURATION_SEC: 60,
  /** 产品/现场建议单段录像时长（秒，兼顾清晰度与弱网上传） */
  RECOMMENDED_VIDEO_DURATION_SEC: 30,
  /** 单张现场拍照建议上传体积上限（10MB） */
  MAX_PHOTO_UPLOAD_BYTES: 10 * 1024 * 1024,
  /** 单段视频压缩后上传硬上限（50MB，对应 Nginx 100MB 与弱网稳定性） */
  MAX_VIDEO_UPLOAD_BYTES: 50 * 1024 * 1024,
  /** 启用弱网分片上传体积阈值（5MB） */
  CHUNK_UPLOAD_THRESHOLD_BYTES: 5 * 1024 * 1024,
  /** 证据固定分片大小（2MiB） */
  CHUNK_SIZE_BYTES: EVIDENCE_CHUNK_SIZE_BYTES,
} as const

export interface CapturedPhotoItem {
  tempFilePath: string
  size: number
}

export interface CapturedVideoResult {
  tempFilePath: string
  /** 压缩前成片体积，用于在真机记录 compressVideo 压缩率。 */
  originalSize: number
  size: number
  duration: number
  compressed: boolean
  shouldChunkUpload: boolean
}

export type EvidencePocUploadState = 'idle' | 'ready' | 'uploading' | 'interrupted' | 'cancelled' | 'done'

export interface EvidencePocSummaryParams {
  capturedAt?: string
  summaryCreatedAt: string
  device: string
  network: string
  projectId: number | null
  media?: 'photo' | 'video'
  file?: CapturedPhotoItem | CapturedVideoResult
  location: {
    status: 'untested' | 'success' | 'failed'
    accuracyMeters?: number
  }
  upload?: EvidenceUploadResult
  uploadState: EvidencePocUploadState
  progress: EvidenceUploadProgress
}

/** 仅导出实测白名单字段；原始异常、临时路径、经纬度与凭证不得进入剪贴板。 */
export function buildEvidencePocSummary(params: EvidencePocSummaryParams) {
  const video = params.media === 'video' && params.file && 'originalSize' in params.file
    ? params.file
    : undefined
  return {
    task: 'T-0010',
    capturedAt: params.capturedAt ?? null,
    summaryCreatedAt: params.summaryCreatedAt,
    device: params.device,
    network: params.network,
    projectId: params.projectId,
    media: params.media ?? null,
    file: params.file
      ? {
          originalSize: video?.originalSize ?? params.file.size,
          finalSize: params.file.size,
          duration: video?.duration ?? null,
          compressed: video?.compressed ?? null,
          compressionRatio: video && video.originalSize > 0 ? video.size / video.originalSize : null,
        }
      : null,
    location: {
      status: params.location.status,
      accuracyMeters: params.location.accuracyMeters ?? null,
    },
    upload: params.upload
      ? {
          remoteKey: params.upload.remoteKey,
          remoteVersionId: params.upload.remoteVersionId,
          legalHoldStatus: params.upload.legalHoldStatus,
        }
      : null,
    progress: {
      state: params.uploadState,
      received: params.progress.received,
      total: params.progress.total,
      percent: params.progress.percent,
    },
  }
}

/** 实拍结果统一走证据分片接口；5MiB 阈值只用于展示提示，不切换上传通道。 */
export function uploadCapturedEvidence(
  projectId: number,
  file: CapturedPhotoItem | CapturedVideoResult,
  options: Pick<EvidenceUploadOptions, 'onProgress'> = {},
): EvidenceUploadTask {
  return uploadEvidenceFile({
    projectId,
    filePath: file.tempFilePath,
    fileSize: file.size,
    onProgress: options.onProgress,
  })
}

export function clampVideoDuration(durationSec?: number): number {
  const target = durationSec ?? EVIDENCE_CAPTURE_LIMITS.RECOMMENDED_VIDEO_DURATION_SEC
  if (Number.isNaN(target)) {
    return EVIDENCE_CAPTURE_LIMITS.RECOMMENDED_VIDEO_DURATION_SEC
  }
  return Math.min(
    EVIDENCE_CAPTURE_LIMITS.MAX_VIDEO_DURATION_SEC,
    Math.max(EVIDENCE_CAPTURE_LIMITS.MIN_VIDEO_DURATION_SEC, Math.round(target)),
  )
}

export function shouldUseChunkUpload(fileSizeBytes: number): boolean {
  return fileSizeBytes > EVIDENCE_CAPTURE_LIMITS.CHUNK_UPLOAD_THRESHOLD_BYTES
}

/**
 * 现场相机拍照（仅允许 camera，严禁相册选择）。
 */
export function capturePhotoFromCamera(count = 1): Promise<CapturedPhotoItem[]> {
  const safeCount = Math.min(9, Math.max(1, Math.round(count)))
  return new Promise((resolve, reject) => {
    const canChooseMedia = typeof (uni as unknown as { chooseMedia?: unknown }).chooseMedia === 'function'
    if (canChooseMedia) {
      uni.chooseMedia({
        count: safeCount,
        mediaType: ['image'],
        sourceType: ['camera'],
        sizeType: ['compressed'],
        camera: 'back',
        success: (res) => {
          const items = (res.tempFiles ?? []).map(item => ({
            tempFilePath: item.tempFilePath,
            size: item.size ?? 0,
          }))
          const oversized = items.find(i => i.size > EVIDENCE_CAPTURE_LIMITS.MAX_PHOTO_UPLOAD_BYTES)
          if (oversized) {
            reject(new Error(`单张照片超过 ${EVIDENCE_CAPTURE_LIMITS.MAX_PHOTO_UPLOAD_BYTES / 1024 / 1024}MB 上限`))
            return
          }
          resolve(items)
        },
        fail: err => reject(err),
      })
      return
    }

    uni.chooseImage({
      count: safeCount,
      sourceType: ['camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const paths = Array.isArray(res.tempFilePaths) ? res.tempFilePaths : [res.tempFilePaths]
        const files = Array.isArray(res.tempFiles) ? res.tempFiles : []
        const items = paths.map((tempFilePath, idx) => ({
          tempFilePath,
          size: Number((files[idx] as { size?: number } | undefined)?.size ?? 0),
        }))
        const oversized = items.find(i => i.size > EVIDENCE_CAPTURE_LIMITS.MAX_PHOTO_UPLOAD_BYTES)
        if (oversized) {
          reject(new Error(`单张照片超过 ${EVIDENCE_CAPTURE_LIMITS.MAX_PHOTO_UPLOAD_BYTES / 1024 / 1024}MB 上限`))
          return
        }
        resolve(items)
      },
      fail: err => reject(err),
    })
  })
}

async function compressVideoIfSupported(
  src: string,
  originalSize: number,
): Promise<{ tempFilePath: string, size: number, compressed: boolean }> {
  const canCompress = typeof (uni as unknown as { compressVideo?: unknown }).compressVideo === 'function'
  if (!canCompress || originalSize <= EVIDENCE_CAPTURE_LIMITS.CHUNK_UPLOAD_THRESHOLD_BYTES) {
    return { tempFilePath: src, size: originalSize, compressed: false }
  }
  return new Promise((resolve) => {
    uni.compressVideo({
      src,
      quality: 'medium',
      success: (res) => {
        const rawCompressedKb = Number(res.size)
        const compressedSize = Number.isFinite(rawCompressedKb) && rawCompressedKb > 0
          ? rawCompressedKb * 1024
          : originalSize
        resolve({
          tempFilePath: res.tempFilePath || src,
          size: compressedSize,
          compressed: true,
        })
      },
      fail: () => {
        // 部分 H5 / 模拟器不支持 compressVideo，降级为原文件（仍受 MAX_VIDEO_UPLOAD_BYTES 限制）
        resolve({ tempFilePath: src, size: originalSize, compressed: false })
      },
    })
  })
}

/**
 * 现场相机录像（仅允许 camera，严禁相册选取，时长钳制 3~60s）。
 */
export function captureVideoFromCamera(options?: {
  maxDurationSec?: number
  camera?: 'back' | 'front'
  compress?: boolean
}): Promise<CapturedVideoResult> {
  const maxDuration = clampVideoDuration(options?.maxDurationSec)
  const camera = options?.camera ?? 'back'
  const enableCompress = options?.compress !== false

  return new Promise((resolve, reject) => {
    const canChooseMedia = typeof (uni as unknown as { chooseMedia?: unknown }).chooseMedia === 'function'
    const handlePicked = async (rawPath: string, rawSize: number, duration: number) => {
      if (duration > 0 && duration < EVIDENCE_CAPTURE_LIMITS.MIN_VIDEO_DURATION_SEC) {
        reject(new Error(`录像时长不足 ${EVIDENCE_CAPTURE_LIMITS.MIN_VIDEO_DURATION_SEC} 秒，请重新拍摄`))
        return
      }
      const processed = enableCompress
        ? await compressVideoIfSupported(rawPath, rawSize)
        : { tempFilePath: rawPath, size: rawSize, compressed: false }
      if (processed.size > EVIDENCE_CAPTURE_LIMITS.MAX_VIDEO_UPLOAD_BYTES) {
        reject(
          new Error(`视频体积超过 ${EVIDENCE_CAPTURE_LIMITS.MAX_VIDEO_UPLOAD_BYTES / 1024 / 1024}MB 上限，请缩短录制时长`),
        )
        return
      }
      resolve({
        tempFilePath: processed.tempFilePath,
        originalSize: rawSize,
        size: processed.size,
        duration: duration || maxDuration,
        compressed: processed.compressed,
        shouldChunkUpload: shouldUseChunkUpload(processed.size),
      })
    }

    if (canChooseMedia) {
      uni.chooseMedia({
        count: 1,
        mediaType: ['video'],
        sourceType: ['camera'],
        maxDuration,
        camera,
        success: (res) => {
          const picked = res.tempFiles?.[0]
          if (!picked) {
            reject(new Error('未获取到视频录制结果'))
            return
          }
          handlePicked(picked.tempFilePath, picked.size ?? 0, picked.duration ?? 0).catch(reject)
        },
        fail: err => reject(err),
      })
      return
    }

    uni.chooseVideo({
      sourceType: ['camera'],
      maxDuration,
      camera,
      compressed: enableCompress,
      success: (res) => {
        handlePicked(res.tempFilePath, res.size ?? 0, res.duration ?? 0).catch(reject)
      },
      fail: err => reject(err),
    })
  })
}
