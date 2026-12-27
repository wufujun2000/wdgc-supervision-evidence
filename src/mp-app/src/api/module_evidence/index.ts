import type {
  BackendAttachTag,
  BackendNonListScene,
  BackendRectifyFlag,
  ConstructionStageCode,
  MediaTypeCode,
} from '@/constants/enums'
import { http } from '@/http'

const EVIDENCE_MULTIPART_BASE = '/mp/evidence/multipart'
const EVIDENCE_MEDIA_BASE = '/mp/evidence/media'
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
  legal_hold_status: string | null
  error_message: string | null
}

/** 媒体草稿创建入参（严格对齐后端 EvidenceMediaDraftCreateSchema，extra=forbid） */
export interface EvidenceMediaDraftCreateParams {
  session_id: string
  project_node_id: number | null
  nonlist_scene: BackendNonListScene | null
  stage_code: ConstructionStageCode | null
  media_kind: MediaTypeCode
  shot_at: string
  client_clock: string
  related_doc_nos: string
  core_risk_brief: string
  media_guid: string
  gps?: string | null
  bim_component_code?: string | null
  site_location_desc?: string | null
  supplement_note?: string | null
  rectify_flag?: BackendRectifyFlag | null
  supervision_inspect_no?: string | null
  attach_tag?: BackendAttachTag | null
  seq?: number | null
}

/** 后端媒体证据出参（严格对齐 EvidenceMediaOutSchema；is_deleted 兼容前端测试/未来扩展） */
export interface EvidenceMediaOut {
  id: number
  uuid: string
  tenant_id: number
  project_id: number
  project_node_id: number | null
  status: 'draft' | 'sealed' | string
  integrity_status: 'ok' | 'pending' | 'tampered' | string
  lock_status: string
  project_code: string
  category_code: string
  stage_code: string
  node_code: string
  capture_mode: string
  media_kind: MediaTypeCode | string
  shot_at: string
  shooter_emp_no: string
  related_doc_nos: string
  core_risk_brief: string
  media_guid: string
  gps: string | null
  bim_component_code: string | null
  site_location_desc: string | null
  supplement_note: string | null
  rectify_flag: BackendRectifyFlag | string | null
  supervision_inspect_no: string | null
  ai_risk_labels: string | null
  ai_confidence: number | null
  ai_snapshot_ref: string | null
  sha256: string
  attested_at: string | null
  uploader_emp_no: string
  storage_path: string
  client_clock_drift_ms: number | null
  chain_tx_hash: string | null
  nonlist_scene: BackendNonListScene | string | null
  attach_tag: BackendAttachTag | string | null
  is_accident: boolean
  min_duty_role: string | null
  created_id: number | null
  created_time: string
  updated_time: string
  is_deleted?: boolean
}

export interface EvidencePreviewOut {
  url: string
  expires_in: number
}

export interface EvidenceHashVerifyOut {
  media_id: number
  integrity_status: string
  sha256: string
  verified: boolean
}

export interface EvidenceMediaDraftDeleteOut {
  id: number
  deleted: boolean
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

/** 媒体证据草稿、固化、受控预览与即时哈希核验 API（/api/v1/mp/evidence/media）。 */
export const EvidenceMediaAPI = {
  createDraft(data: EvidenceMediaDraftCreateParams) {
    return http.Post<EvidenceMediaOut>(`${EVIDENCE_MEDIA_BASE}/drafts`, data)
  },

  seal(mediaId: number) {
    return http.Post<EvidenceMediaOut>(`${EVIDENCE_MEDIA_BASE}/${mediaId}/seal`, undefined)
  },

  deleteDraft(mediaId: number) {
    return http.Delete<EvidenceMediaDraftDeleteOut>(`${EVIDENCE_MEDIA_BASE}/drafts/${mediaId}`, undefined)
  },

  listByProject(projectId: number) {
    return http.Get<EvidenceMediaOut[]>(`${EVIDENCE_MEDIA_BASE}/projects/${projectId}`, {
      cacheFor: 0,
    })
  },

  get(mediaId: number) {
    return http.Get<EvidenceMediaOut>(`${EVIDENCE_MEDIA_BASE}/${mediaId}`, {
      cacheFor: 0,
    })
  },

  preview(mediaId: number) {
    return http.Get<EvidencePreviewOut>(`${EVIDENCE_MEDIA_BASE}/${mediaId}/preview`, {
      cacheFor: 0,
      meta: { silent: true },
    })
  },

  verifyHash(mediaId: number) {
    return http.Post<EvidenceHashVerifyOut>(`${EVIDENCE_MEDIA_BASE}/${mediaId}/hash-verify`, undefined, {
      meta: { silent: true },
    })
  },
}
