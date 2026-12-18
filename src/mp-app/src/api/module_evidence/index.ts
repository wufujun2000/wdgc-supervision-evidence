import { http } from '@/http'

const EVIDENCE_MULTIPART_BASE = '/mp/evidence/multipart'
export const EVIDENCE_CHUNK_TIMEOUT_MS = 60_000
export const EVIDENCE_COMPLETE_TIMEOUT_MS = 15 * 60 * 1000

export type EvidenceMultipartStatus = 'uploading' | 'remote_uploading' | 'done' | 'failed' | 'aborted' | 'expired'

export interface EvidenceMultipartInitParams {
  project_id: number
  filename: string
  file_size: number
  sha256: string
  content_type: EvidenceContentType
}

export type EvidenceContentType = 'image/jpeg' | 'video/mp4' | 'application/pdf'

/** 所有接口均使用统一 SuccessResponse，Alova 响应拦截器已解包为 data。 */
export interface EvidenceMultipartSession {
  session_id: string
  status: EvidenceMultipartStatus
  chunk_size: number
  total_chunks: number
  received_chunks: number[]
  expires_at: string | null
  remote_key: string | null
  remote_version_id: string | null
  legal_hold_status: string | null
  error_message: string | null
}

/**
 * 证据双层分片 API。chunk 使用普通 uni.request 发送 raw ArrayBuffer，
 * 不得改成 requestType=upload（后者会走 uni.uploadFile 的 multipart 表单）。
 */
export const EvidenceMultipartAPI = {
  init(data: EvidenceMultipartInitParams) {
    return http.Post<EvidenceMultipartSession>(`${EVIDENCE_MULTIPART_BASE}/init`, data, {
      meta: { silent: true },
    })
  },

  get(sessionId: string) {
    return http.Get<EvidenceMultipartSession>(`${EVIDENCE_MULTIPART_BASE}/${encodeURIComponent(sessionId)}`, {
      cacheFor: 0,
      meta: { silent: true },
    })
  },

  uploadChunk(sessionId: string, chunkIndex: number, chunk: ArrayBuffer, chunkSha256: string) {
    return http.Put<EvidenceMultipartSession>(
      `${EVIDENCE_MULTIPART_BASE}/${encodeURIComponent(sessionId)}/chunks/${chunkIndex}`,
      chunk,
      {
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Chunk-SHA256': chunkSha256,
        },
        meta: { silent: true, timeout: EVIDENCE_CHUNK_TIMEOUT_MS },
      },
    )
  },

  complete(sessionId: string) {
    return http.Post<EvidenceMultipartSession>(`${EVIDENCE_MULTIPART_BASE}/${encodeURIComponent(sessionId)}/complete`, undefined, {
      meta: { silent: true, timeout: EVIDENCE_COMPLETE_TIMEOUT_MS },
    })
  },

  abort(sessionId: string) {
    return http.Delete<EvidenceMultipartSession>(`${EVIDENCE_MULTIPART_BASE}/${encodeURIComponent(sessionId)}`, undefined, {
      meta: { silent: true },
    })
  },
}
