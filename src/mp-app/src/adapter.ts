/**
 * 微信小程序端防腐适配层（adapter.ts）
 *
 * 严格单向消费自协同仓冻结原型 handoff/mp-app-prototype-v1.0 @ 65919f8，
 * 严禁将本文件或生产代码回传协同仓。
 *
 * 集中收敛全部后端硬契约 ↔ 前端视图模型显式转换：
 * - DoD #6  rectify_note 与 submit_note 彻底解耦
 * - DoD #12 常规备注落 B104（<=50 字），隐患说明与期限独立 PATCH（<=500 字，不拼接）
 * - DoD #13 任务卡与首页无权短标签按向下兼容与实际拦截原因精准对齐
 * - DoD #15 node_source (standard <-> baseline, tenant_ext <-> ext) 与互斥来源 ID
 * - DoD #16 media_type <-> media_kind、_QZ/_GZ/_HW -> rectify_flag+attach_tag、
 *           LZ/YJ/JC 仅作 00 非清单 attach_tag 禁写 rectify_flag、4 项齐件仅统计 sealed
 *           且未软删且未篡改、东八区 rectify_deadline、00 非清单必填 stage_code、
 *           tampered 阻断常规预览、服务端 storage_path 输出文件名
 * - DoD #17 企业冻结 / 项目已停工 / 项目已竣工读写分离
 */
import type {
  EvidenceMediaDraftCreateParams,
  EvidenceMediaOut,
} from '@/api/module_evidence'
import type {
  ProjectNodeCreateParams,
  ProjectNodeOut,
  ProjectNodeRectifyCloseParams,
  ProjectNodeRectifyInfoUpdateParams,
  ProjectSelectableNodeItem,
} from '@/api/module_tenant'
import type {
  AttachTagCode,
  BackendAttachTag,
  BackendNonListScene,
  BackendRectifyFlag,
  CaptureModeCode,
  ConstructionStageCode,
  HazardCategoryCode,
  MediaTypeCode,
  NodeTaskStatusCode,
  NonCatalogSubdirKey,
  ProjectRoleCode,
  ProjectStatusCode,
} from '@/constants/enums'
import {
  ATTACH_TAG,
  NON_CATALOG_SUBDIRS,
  PROJECT_ROLE,
  PROJECT_STATUS_META,
} from '@/constants/enums'
import { formatBackendDeadlineToCnYmd, formatDateTime } from '@/utils/date'

export type PrototypeNodeSource = 'standard' | 'tenant_ext'
export type BackendNodeSource = 'baseline' | 'ext'
export type HazardStepKey = 'qz_media' | 'qz_paper' | 'hw_media' | 'hw_paper'

export const HAZARD_STEP_LABELS: Record<HazardStepKey, string> = {
  qz_media: '隐患原貌影像（照片/视频）',
  qz_paper: '下发通知单/暂停令翻拍',
  hw_media: '整改完成对照影像（照片/视频）',
  hw_paper: '整改回复单/复工令翻拍',
}

export interface HazardReadiness {
  hasQzMedia: boolean
  qzMediaCount: number
  hasQzPaper: boolean
  qzPaperCount: number
  hasHwMedia: boolean
  hwMediaCount: number
  hasHwPaper: boolean
  hwPaperCount: number
  gzCount: number
  readyCount: number
  allReady: boolean
  missingKeys: HazardStepKey[]
}

export interface AdaptedMediaItem {
  id: number
  uuid: string
  project_id: number
  project_node_id: number | null
  status: 'draft' | 'sealed' | string
  is_deleted: boolean
  integrity_status: string
  sha256_tampered: boolean
  can_preview: boolean
  media_type: MediaTypeCode
  media_kind: MediaTypeCode
  attach_tag: AttachTagCode | null
  rectify_flag: BackendRectifyFlag | null
  nonlist_scene: BackendNonListScene | null
  stage_code: ConstructionStageCode
  category_code: string
  node_code: string
  /** 来自服务端 storage_path 末段，禁止客户端伪造 Mock 文件名 */
  filename: string
  storage_path: string
  sha256_hash: string
  media_guid: string
  related_doc_nos: string
  core_risk_brief: string
  supplement_note: string | null
  gps: string | null
  bim_component_code: string | null
  shooter_emp_no: string
  uploader_emp_no: string
  shot_at_display: string
  attested_at_display: string
  is_accident: boolean
  created_id: number | null
}

export interface AdaptedNodeTask {
  id: number
  uuid: string
  project_id: number
  node_source: PrototypeNodeSource
  backend_node_source: BackendNodeSource
  standard_node_id: number | null
  tenant_node_ext_id: number | null
  baseline_version_id: number | null
  node_code: string
  category_code: HazardCategoryCode
  stage_code: ConstructionStageCode
  capture_mode: CaptureModeCode
  min_duty_role: ProjectRoleCode
  process_name: string
  site_part: string
  node_status: NodeTaskStatusCode
  has_defect: boolean
  /** 统一转换为东八区 YYYY-MM-DD（对应后端 23:59:59+08:00 语义） */
  rectify_deadline: string | null
  raw_rectify_deadline: string | null
  submitted_by_user_id: number | null
  submitted_role: string | null
  submitted_at_display: string
  submit_note: string | null
  rectified_by_user_id: number | null
  rectified_role: string | null
  rectified_at_display: string
  rectify_note: string | null
  description: string | null
  lock_version: number
  created_id: number | null
  created_at_display: string
}

export interface AdaptedCatalogNode {
  key: string
  node_source: PrototypeNodeSource
  backend_node_source: BackendNodeSource
  standard_node_id: number | null
  tenant_node_ext_id: number | null
  node_code: string
  category_code: HazardCategoryCode
  stage_code: ConstructionStageCode
  capture_mode: CaptureModeCode
  min_duty_role: ProjectRoleCode | null
  process_name: string
  risk_desc: string | null
  sub_table_group: string | null
  selectable: boolean
}

export interface TaskActionGuard {
  canVoid: boolean
  canCapture: boolean
  captureShortLabel: string
  captureReason: string
  canRectify: boolean
  rectifyShortLabel: string
  rectifyReason: string
}

export interface HazardReadWriteState {
  canViewHistory: boolean
  canWrite: boolean
  readonlyNotice: string
}

// ---------------------------------------------------------------------------
// 1. node_source 与项目节点选加互斥 ID（DoD #15）
// ---------------------------------------------------------------------------

export function toBackendNodeSource(source: PrototypeNodeSource | BackendNodeSource): BackendNodeSource {
  if (source === 'standard' || source === 'baseline')
    return 'baseline'
  if (source === 'tenant_ext' || source === 'ext')
    return 'ext'
  throw new Error(`不支持的节点来源枚举: ${String(source)}`)
}

export function fromBackendNodeSource(source: BackendNodeSource | PrototypeNodeSource): PrototypeNodeSource {
  if (source === 'baseline' || source === 'standard')
    return 'standard'
  if (source === 'ext' || source === 'tenant_ext')
    return 'tenant_ext'
  throw new Error(`不支持的后端节点来源枚举: ${String(source)}`)
}

export function adaptCatalogNode(raw: ProjectSelectableNodeItem): AdaptedCatalogNode {
  const backendSource = toBackendNodeSource(raw.node_source)
  const protoSource = fromBackendNodeSource(backendSource)
  const idPart = backendSource === 'baseline' ? `b-${raw.standard_node_id}` : `e-${raw.tenant_node_ext_id}`
  return {
    key: `${idPart}-${raw.node_code}`,
    node_source: protoSource,
    backend_node_source: backendSource,
    standard_node_id: backendSource === 'baseline' ? raw.standard_node_id : null,
    tenant_node_ext_id: backendSource === 'ext' ? raw.tenant_node_ext_id : null,
    node_code: raw.node_code,
    category_code: raw.category_code,
    stage_code: raw.stage_code,
    capture_mode: raw.capture_mode,
    min_duty_role: raw.min_duty_role,
    process_name: raw.process_name,
    risk_desc: raw.risk_desc,
    sub_table_group: raw.sub_table_group,
    selectable: raw.selectable,
  }
}

export function buildCreateProjectNodePayload(
  item: Pick<AdaptedCatalogNode | ProjectSelectableNodeItem, 'node_source' | 'standard_node_id' | 'tenant_node_ext_id'>,
  sitePart: string,
  description?: string | null,
): ProjectNodeCreateParams {
  const trimmedSitePart = sitePart.trim()
  if (!trimmedSitePart)
    throw new Error('工点/部位不能为空')

  const backendSource = toBackendNodeSource(item.node_source)
  if (backendSource === 'baseline') {
    if (!item.standard_node_id || item.tenant_node_ext_id !== null)
      throw new Error('标准基线节点须且仅须提交 standard_node_id')
    return {
      node_source: 'baseline',
      standard_node_id: item.standard_node_id,
      tenant_node_ext_id: null,
      site_part: trimmedSitePart,
      description: description?.trim() || null,
    }
  }

  if (!item.tenant_node_ext_id || item.standard_node_id !== null)
    throw new Error('租户扩展节点须且仅须提交 tenant_node_ext_id')
  return {
    node_source: 'ext',
    standard_node_id: null,
    tenant_node_ext_id: item.tenant_node_ext_id,
    site_part: trimmedSitePart,
    description: description?.trim() || null,
  }
}

// ---------------------------------------------------------------------------
// 2. media_type <-> media_kind、附加标识、整改标记与 00 非清单契约（DoD #16）
// ---------------------------------------------------------------------------

export function toBackendMediaKind(mediaType: MediaTypeCode): MediaTypeCode {
  if (mediaType === 'photo' || mediaType === 'video' || mediaType === 'paper')
    return mediaType
  throw new Error(`不支持的介质类型: ${String(mediaType)}`)
}

export function fromBackendMediaKind(mediaKind: string): MediaTypeCode {
  if (mediaKind === 'photo' || mediaKind === 'video' || mediaKind === 'paper')
    return mediaKind
  throw new Error(`后端返回未知介质类型: ${String(mediaKind)}`)
}

export function toUiAttachTag(backendTag: string | null | undefined): AttachTagCode | null {
  if (!backendTag)
    return null
  const normalized = backendTag.replace(/^_/, '').toUpperCase()
  const matched = Object.values(ATTACH_TAG).find(item => item.backendCode === normalized)
  return matched ? matched.code : null
}

/** 仅清单整改标识 _QZ / _GZ / _HW 允许映射至后端 rectify_flag；LZ/YJ/JC 一律禁止写入 rectify_flag */
export function resolveCatalogRectifyAndAttachTag(
  tag: AttachTagCode | null | undefined,
): { rectifyFlag: BackendRectifyFlag | null, attachTag: BackendAttachTag | null } {
  if (!tag)
    return { rectifyFlag: null, attachTag: null }
  if (tag === '_QZ' || tag === '_GZ' || tag === '_HW') {
    const code = tag.slice(1) as BackendRectifyFlag
    return { rectifyFlag: code, attachTag: code }
  }
  throw new Error(`清单节点媒体仅允许无标识或 _QZ/_GZ/_HW，禁止将 ${tag} 写入整改标识`)
}

/** 从服务端 storage_path 提取展示文件名（绝不复用 Mock 文件名） */
export function extractServerFilename(storagePath: string | null | undefined): string {
  if (!storagePath)
    return ''
  const parts = storagePath.split('/').filter(Boolean)
  return parts[parts.length - 1] ?? storagePath
}

export function buildCatalogMediaDraftPayload(params: {
  sessionId: string
  projectNodeId: number
  mediaType: MediaTypeCode
  rectifyUiTag: '_QZ' | '_GZ' | '_HW' | null
  shotAt: string
  clientClock: string
  relatedDocNos?: string
  coreRiskBrief: string
  mediaGuid: string
  supplementNote?: string | null
  gps?: string | null
  bimComponentCode?: string | null
  siteLocationDesc?: string | null
  seq?: number | null
}): EvidenceMediaDraftCreateParams {
  if (!Number.isSafeInteger(params.projectNodeId) || params.projectNodeId <= 0)
    throw new Error('清单媒体必须关联有效的 project_node_id')
  const coreRisk = params.coreRiskBrief.trim()
  if (!coreRisk || coreRisk.length > 256)
    throw new Error('核心风险简述（B010）须为 1~256 字')

  const rawSupplement = params.supplementNote?.trim() || null
  if (rawSupplement && rawSupplement.length > 50)
    throw new Error('常规影像补充说明（B104）不得超过 50 字')

  const { rectifyFlag, attachTag } = resolveCatalogRectifyAndAttachTag(params.rectifyUiTag)
  return {
    session_id: params.sessionId,
    project_node_id: params.projectNodeId,
    nonlist_scene: null,
    // 清单媒体 stage_code 由服务端节点快照派生，禁止客户端提交
    stage_code: null,
    media_kind: toBackendMediaKind(params.mediaType),
    shot_at: params.shotAt,
    client_clock: params.clientClock,
    related_doc_nos: (params.relatedDocNos ?? '').trim(),
    core_risk_brief: coreRisk,
    media_guid: params.mediaGuid,
    gps: params.gps?.trim() || null,
    bim_component_code: params.bimComponentCode?.trim() || null,
    site_location_desc: params.siteLocationDesc?.trim() || null,
    supplement_note: rawSupplement,
    rectify_flag: rectifyFlag,
    attach_tag: attachTag,
    seq: params.seq ?? null,
  }
}

export function resolveNonListScene(key: NonCatalogSubdirKey): {
  scene: BackendNonListScene
  attachTag: BackendAttachTag | null
} {
  const meta = NON_CATALOG_SUBDIRS[key]
  if (!meta)
    throw new Error(`未知 00 非清单场景: ${String(key)}`)
  return {
    scene: meta.backendScene,
    attachTag: meta.backendAttachTag,
  }
}

export function getNonListSubdirKeyByScene(scene: string | null | undefined): NonCatalogSubdirKey | null {
  if (!scene)
    return null
  const matched = Object.values(NON_CATALOG_SUBDIRS).find(item => item.backendScene === scene)
  return matched ? matched.key : null
}

export function buildNonListMediaDraftPayload(params: {
  sessionId: string
  subdirKey: NonCatalogSubdirKey
  stageCode: ConstructionStageCode
  mediaType: MediaTypeCode
  shotAt: string
  clientClock: string
  relatedDocNos?: string
  coreRiskBrief: string
  mediaGuid: string
  attachTagOverride?: 'LZ' | 'YJ' | 'JC' | null
  supervisionInspectNo?: string | null
  supplementNote?: string | null
  siteLocationDesc?: string | null
  gps?: string | null
}): EvidenceMediaDraftCreateParams {
  if (!['01', '02', '03'].includes(params.stageCode))
    throw new Error('00 非清单影像必须显式选择有效的施工阶段（01/02/03）')
  const coreRisk = params.coreRiskBrief.trim()
  if (!coreRisk || coreRisk.length > 256)
    throw new Error('核心风险简述（B010）须为 1~256 字')

  const rawSupplement = params.supplementNote?.trim() || null
  if (rawSupplement && rawSupplement.length > 50)
    throw new Error('补充说明（B104）不得超过 50 字')

  const resolved = resolveNonListScene(params.subdirKey)
  let attachTag: BackendAttachTag | null = params.attachTagOverride !== undefined
    ? params.attachTagOverride
    : resolved.attachTag
  if (attachTag !== null && !['LZ', 'YJ', 'JC'].includes(attachTag)) {
    throw new Error(`00 非清单影像仅允许 attach_tag 为 LZ/YJ/JC 或空，收到: ${String(attachTag)}`)
  }
  // 应急与督查场景未显式覆盖时保留默认标签
  if (attachTag === null && params.attachTagOverride === undefined)
    attachTag = resolved.attachTag ?? null

  return {
    session_id: params.sessionId,
    project_node_id: null,
    nonlist_scene: resolved.scene,
    stage_code: params.stageCode,
    media_kind: toBackendMediaKind(params.mediaType),
    shot_at: params.shotAt,
    client_clock: params.clientClock,
    related_doc_nos: (params.relatedDocNos ?? '').trim(),
    core_risk_brief: coreRisk,
    media_guid: params.mediaGuid,
    gps: params.gps?.trim() || null,
    site_location_desc: params.siteLocationDesc?.trim() || null,
    supplement_note: rawSupplement,
    // 硬红线：00 非清单影像严禁写入 rectify_flag
    rectify_flag: null,
    supervision_inspect_no: params.supervisionInspectNo?.trim() || null,
    attach_tag: attachTag,
  }
}

export function adaptMediaOut(raw: EvidenceMediaOut): AdaptedMediaItem {
  const mediaKind = fromBackendMediaKind(raw.media_kind)
  const isDeleted = Boolean(raw.is_deleted)
  const tampered = raw.integrity_status === 'tampered'
  const rectifyFlag = raw.rectify_flag === 'QZ' || raw.rectify_flag === 'GZ' || raw.rectify_flag === 'HW'
    ? raw.rectify_flag
    : null
  const nonlistScene = (raw.nonlist_scene as BackendNonListScene) || null
  return {
    id: raw.id,
    uuid: raw.uuid,
    project_id: raw.project_id,
    project_node_id: raw.project_node_id,
    status: raw.status,
    is_deleted: isDeleted,
    integrity_status: raw.integrity_status,
    sha256_tampered: tampered,
    can_preview: !tampered && !isDeleted,
    media_type: mediaKind,
    media_kind: mediaKind,
    attach_tag: toUiAttachTag(raw.attach_tag),
    rectify_flag: rectifyFlag,
    nonlist_scene: nonlistScene,
    stage_code: raw.stage_code as ConstructionStageCode,
    category_code: raw.category_code,
    node_code: raw.node_code,
    filename: extractServerFilename(raw.storage_path),
    storage_path: raw.storage_path,
    sha256_hash: raw.sha256,
    media_guid: raw.media_guid,
    related_doc_nos: raw.related_doc_nos ?? '',
    core_risk_brief: raw.core_risk_brief ?? '',
    supplement_note: raw.supplement_note ?? null,
    gps: raw.gps ?? null,
    bim_component_code: raw.bim_component_code ?? null,
    shooter_emp_no: raw.shooter_emp_no,
    uploader_emp_no: raw.uploader_emp_no,
    shot_at_display: formatDateTime(raw.shot_at),
    attested_at_display: formatDateTime(raw.attested_at),
    is_accident: Boolean(raw.is_accident),
    created_id: raw.created_id ?? null,
  }
}

export function adaptProjectNode(raw: ProjectNodeOut): AdaptedNodeTask {
  const backendSource = toBackendNodeSource(raw.node_source)
  return {
    id: raw.id,
    uuid: raw.uuid,
    project_id: raw.project_id,
    node_source: fromBackendNodeSource(backendSource),
    backend_node_source: backendSource,
    standard_node_id: raw.standard_node_id,
    tenant_node_ext_id: raw.tenant_node_ext_id,
    baseline_version_id: raw.baseline_version_id,
    node_code: raw.node_code,
    category_code: raw.category_code,
    stage_code: raw.stage_code,
    capture_mode: raw.capture_mode,
    min_duty_role: raw.min_duty_role,
    process_name: raw.process_name,
    site_part: raw.site_part,
    node_status: raw.node_status,
    has_defect: Boolean(raw.has_defect),
    rectify_deadline: formatBackendDeadlineToCnYmd(raw.rectify_deadline),
    raw_rectify_deadline: raw.rectify_deadline,
    submitted_by_user_id: raw.submitted_by_user_id,
    submitted_role: raw.submitted_role,
    submitted_at_display: formatDateTime(raw.submitted_at),
    submit_note: raw.submit_note,
    rectified_by_user_id: raw.rectified_by_user_id,
    rectified_role: raw.rectified_role,
    rectified_at_display: formatDateTime(raw.rectified_at),
    rectify_note: raw.rectify_note,
    description: raw.description,
    lock_version: raw.lock_version,
    created_id: raw.created_id ?? null,
    created_at_display: formatDateTime(raw.created_time),
  }
}

// ---------------------------------------------------------------------------
// 3. 4 项齐件统计（严格限定同节点 + sealed + 未软删 + 非篡改，DoD #16）
// ---------------------------------------------------------------------------

export function computeHazardReadiness(
  projectNodeId: number,
  mediaItems: ReadonlyArray<Pick<EvidenceMediaOut | AdaptedMediaItem, 'project_node_id' | 'status' | 'is_deleted' | 'integrity_status' | 'media_kind' | 'rectify_flag'>>,
): HazardReadiness {
  const validSealed = mediaItems.filter(item =>
    item.project_node_id === projectNodeId
    && item.status === 'sealed'
    && !item.is_deleted
    && item.integrity_status !== 'tampered',
  )

  const qzMediaCount = validSealed.filter(
    m => (m.media_kind === 'photo' || m.media_kind === 'video') && m.rectify_flag === 'QZ',
  ).length
  const qzPaperCount = validSealed.filter(
    m => m.media_kind === 'paper' && m.rectify_flag === 'QZ',
  ).length
  const hwMediaCount = validSealed.filter(
    m => (m.media_kind === 'photo' || m.media_kind === 'video') && m.rectify_flag === 'HW',
  ).length
  const hwPaperCount = validSealed.filter(
    m => m.media_kind === 'paper' && m.rectify_flag === 'HW',
  ).length
  const gzCount = validSealed.filter(
    m => (m.media_kind === 'photo' || m.media_kind === 'video') && m.rectify_flag === 'GZ',
  ).length

  const missingKeys: HazardStepKey[] = []
  if (qzMediaCount < 1)
    missingKeys.push('qz_media')
  if (qzPaperCount < 1)
    missingKeys.push('qz_paper')
  if (hwMediaCount < 1)
    missingKeys.push('hw_media')
  if (hwPaperCount < 1)
    missingKeys.push('hw_paper')

  return {
    hasQzMedia: qzMediaCount > 0,
    qzMediaCount,
    hasQzPaper: qzPaperCount > 0,
    qzPaperCount,
    hasHwMedia: hwMediaCount > 0,
    hwMediaCount,
    hasHwPaper: hwPaperCount > 0,
    hwPaperCount,
    gzCount,
    readyCount: 4 - missingKeys.length,
    allReady: missingKeys.length === 0,
    missingKeys,
  }
}

// ---------------------------------------------------------------------------
// 4. 隐患说明 / 整改期限 / 复查销项说明彻底解耦（DoD #6、#12）
// ---------------------------------------------------------------------------

export function buildRectifyInfoUpdatePayload(params: {
  submitNote?: string | null
  rectifyDeadline?: string | null
  expectedLockVersion: number
  includeSubmitNote?: boolean
  includeDeadline?: boolean
}): ProjectNodeRectifyInfoUpdateParams {
  const payload: ProjectNodeRectifyInfoUpdateParams = {
    expected_lock_version: params.expectedLockVersion,
  }
  const shouldIncludeNote = params.includeSubmitNote ?? (params.submitNote !== undefined)
  const shouldIncludeDeadline = params.includeDeadline ?? (params.rectifyDeadline !== undefined)

  if (shouldIncludeNote) {
    const trimmed = params.submitNote?.trim() ?? ''
    if (trimmed.length > 500)
      throw new Error('隐患说明（submit_note）不得超过 500 字')
    payload.submit_note = trimmed || null
  }
  if (shouldIncludeDeadline) {
    const trimmed = params.rectifyDeadline?.trim() ?? ''
    payload.rectify_deadline = trimmed || null
  }
  if (!('submit_note' in payload) && !('rectify_deadline' in payload))
    throw new Error('请至少修改隐患说明或整改期限中的一项')
  return payload
}

export function buildRectifyClosePayload(params: {
  rectifyNote: string
  expectedLockVersion: number
}): ProjectNodeRectifyCloseParams {
  const trimmed = params.rectifyNote.trim()
  if (trimmed.length > 500)
    throw new Error('复查销项说明（rectify_note）不得超过 500 字')
  return {
    rectify_note: trimmed || null,
    expected_lock_version: params.expectedLockVersion,
  }
}

// ---------------------------------------------------------------------------
// 5. 向下兼容角色门禁、精准无权短标签与读写分离（DoD #13、#17）
// ---------------------------------------------------------------------------

function minRoleShortLabel(minRole: ProjectRoleCode): string {
  if (minRole === 'SZ')
    return '仅总监可拍'
  if (minRole === 'SP')
    return '需专监及以上'
  return '需监理员及以上'
}

/**
 * 现场拍摄工作台录像能力判定（T-0037-E-P0-01 / DEC-005 §四/§六.2）：
 * 常规场景仅 V 类节点允许录像；隐患整改/复查场景通过 unlockVideo 显式解锁 P 类节点视频录制。
 */
export function canRecordVideoInWorkbench(params: {
  captureMode: CaptureModeCode
  allowVideo?: boolean
  unlockVideo?: boolean
}): boolean {
  return (params.allowVideo ?? true) && (params.captureMode === 'V' || Boolean(params.unlockVideo))
}

/**
 * P-MP-04 常规履证采集提交门槛校验（T-0037-E-P0-02 / RULE-04 §1.3）：
 * - V 类（视频＋照片）：至少 4 张照片 且 至少 1 段视频
 * - P 类（仅照片）：至少 2 张照片（全景 1＋细部 1）
 * - 常规补充说明（B104）：不超过 50 字
 */
export function validateNormalCaptureDrafts(
  captureMode: CaptureModeCode,
  drafts: ReadonlyArray<{ mediaType: MediaTypeCode }>,
  supplementNote?: string,
): string | null {
  const photoCount = drafts.filter(d => d.mediaType === 'photo').length
  const videoCount = drafts.filter(d => d.mediaType === 'video').length
  if (captureMode === 'V') {
    if (photoCount < 4 || videoCount < 1)
      return '视频＋照片节点须至少拍摄 4 张现场照片且录制 1 段现场视频'
  }
  else if (photoCount < 2) {
    return '仅照片节点须至少拍摄 2 张现场照片（全景 1＋细部 1）'
  }
  if ((supplementNote ?? '').trim().length > 50)
    return '常规补充说明（B104）不得超过 50 字'
  return null
}

/**
 * 纸质单据编号单值校验（T-0037-E-P1-01）：每张翻拍单据仅允许单一编号，禁含英文或中文逗号。
 */
export function validatePaperDocNo(raw: string): string | null {
  const clean = raw.trim()
  if (!clean)
    return '请先填写纸质单据编号'
  if (/[，,]/.test(clean))
    return '每张翻拍单据仅可填写单个单据编号，禁止包含逗号'
  return null
}

export function resolveTaskActionGuard(params: {
  task: Pick<AdaptedNodeTask, 'node_status' | 'min_duty_role' | 'category_code' | 'submitted_by_user_id' | 'created_id'>
  sealedEvidenceCount: number
  /** 未软删关联证据总数（draft + sealed）；缺省回退至 sealedEvidenceCount */
  linkedEvidenceCount?: number
  projectStatus: ProjectStatusCode
  enterpriseFrozen: boolean
  projectRole: ProjectRoleCode | null
  boundCategories: HazardCategoryCode[]
  currentUserId: number | null
}): TaskActionGuard {
  const { task, projectStatus, enterpriseFrozen, projectRole, boundCategories, currentUserId } = params
  const statusMeta = PROJECT_STATUS_META[projectStatus]
  const canWriteNow = !enterpriseFrozen && statusMeta.canCapture
  const roleRank = projectRole ? PROJECT_ROLE[projectRole].rank : 0
  const requiredRank = PROJECT_ROLE[task.min_duty_role].rank
  const meetsRoleLevel = projectRole !== null && roleRank >= requiredRank
  const meetsHazardScope = projectRole !== 'SP' || boundCategories.includes(task.category_code)

  // 作废（T-0037-E-P1-03）：仅 SZ 或节点创建者，且未软删 draft+sealed 总数为 0 的空白 pending 节点
  const totalLinked = params.linkedEvidenceCount ?? params.sealedEvidenceCount
  const isCreatorOrDirector = projectRole === 'SZ'
    || (currentUserId !== null && task.created_id !== null && task.created_id === currentUserId)
  const canVoid = task.node_status === 'pending'
    && totalLinked === 0
    && !enterpriseFrozen
    && statusMeta.canSelectNode
    && meetsRoleLevel
    && meetsHazardScope
    && isCreatorOrDirector

  // 常规采集权限
  let canCapture = false
  let captureShortLabel = '查看详情 ›'
  let captureReason = ''
  if (task.node_status === 'pending') {
    if (enterpriseFrozen) {
      captureShortLabel = '已冻结只读'
      captureReason = '本企业已被冻结，全面锁定现场采集与写入操作。'
    }
    else if (!statusMeta.canCapture) {
      captureShortLabel = '只读查看 ›'
      captureReason = statusMeta.writeRule
    }
    else if (!projectRole) {
      captureShortLabel = '无现场权限'
      captureReason = '您尚未获本项目总监、专监或监理员任命，仅可查看。'
    }
    else if (!meetsRoleLevel) {
      captureShortLabel = minRoleShortLabel(task.min_duty_role)
      captureReason = `该节点要求【${PROJECT_ROLE[task.min_duty_role].short}】及以上人员履职，超出您的项目权限范围。`
    }
    else if (!meetsHazardScope) {
      captureShortLabel = '非授权危大类'
      captureReason = '该节点所属危大类别未在您本项目的专监授权范围内。'
    }
    else {
      canCapture = true
      captureShortLabel = '去实拍 ›'
    }
  }

  // 隐患整改复查销项权限（原留证人且满足门槛 / 对应危大类专监且满足门槛 / 本项目总监）
  let canRectify = false
  let rectifyShortLabel = '查看详情 ›'
  let rectifyReason = ''
  if (task.node_status === 'pending_rectify') {
    if (enterpriseFrozen) {
      rectifyShortLabel = '已冻结只读'
      rectifyReason = '本企业已被冻结，全面锁定隐患补拍与销项写入；历史记录保留只读查阅。'
    }
    else if (!statusMeta.canCapture) {
      rectifyShortLabel = '只读查看 ›'
      rectifyReason = statusMeta.writeRule
    }
    else if (!projectRole) {
      rectifyShortLabel = '无销项权限'
      rectifyReason = '未获本项目现场监理任命，无权执行隐患复查补拍或销项。'
    }
    else if (!meetsRoleLevel) {
      rectifyShortLabel = task.min_duty_role === 'SZ' ? '仅总监可销项' : '需专监及以上'
      rectifyReason = `该节点要求【${PROJECT_ROLE[task.min_duty_role].short}】及以上人员履职，不可执行隐患补拍或销项。`
    }
    else if (projectRole === 'SZ') {
      canRectify = true
      rectifyShortLabel = '复查销项 ›'
    }
    else if (projectRole === 'SP') {
      if (meetsHazardScope) {
        canRectify = true
        rectifyShortLabel = '复查销项 ›'
      }
      else {
        rectifyShortLabel = '非授权危大类'
        rectifyReason = '该节点所属危大类别未在您本项目的专监授权范围内，无权执行隐患销项。'
      }
    }
    else if (currentUserId !== null && task.submitted_by_user_id === currentUserId) {
      canRectify = true
      rectifyShortLabel = '复查销项 ›'
    }
    else {
      rectifyShortLabel = '无销项权限'
      rectifyReason = '仅限原留证人（在岗且满足门槛）、负责该类别的专监或本项目总监可提交整改补拍与销项。'
    }
  }

  return {
    canVoid,
    canCapture: canCapture && canWriteNow,
    captureShortLabel,
    captureReason,
    canRectify: canRectify && canWriteNow,
    rectifyShortLabel,
    rectifyReason,
  }
}

/**
 * 隐患页读写分离（DoD #17 / T-0035-T-02）：
 * 企业冻结、项目已停工、项目已竣工均保留历史任务、双说明、已固化媒体与总监批注只读，
 * 仅隐藏/禁用拍摄、提交与销项写入口。
 */
export function resolveHazardReadWriteState(params: {
  isPlatformRole: boolean
  enterpriseFrozen: boolean
  projectStatus: ProjectStatusCode | null
  hasTask: boolean
  canRectifyByRole: boolean
  nodeStatus?: NodeTaskStatusCode | null
  rectifyReason?: string
}): HazardReadWriteState {
  if (!params.hasTask || params.projectStatus === null) {
    return {
      canViewHistory: false,
      canWrite: false,
      readonlyNotice: '未定位到节点任务，请返回任务工作台重新选择。',
    }
  }
  if (params.isPlatformRole) {
    return {
      canViewHistory: false,
      canWrite: false,
      readonlyNotice: '平台管理账号不可进入现场隐患处置流程，请使用电脑平台端。',
    }
  }
  if (params.enterpriseFrozen) {
    return {
      canViewHistory: true,
      canWrite: false,
      readonlyNotice: '本企业已被冻结：历史任务、双说明、已固化证据与总监批注保持只读查阅，所有拍摄、提交与销项入口已关闭。',
    }
  }
  const statusMeta = PROJECT_STATUS_META[params.projectStatus]
  if (!statusMeta.canCapture) {
    return {
      canViewHistory: true,
      canWrite: false,
      readonlyNotice: statusMeta.writeRule,
    }
  }
  if (params.nodeStatus === 'closed_rectified' || params.nodeStatus === 'closed_normal') {
    return {
      canViewHistory: true,
      canWrite: false,
      readonlyNotice: '该隐患节点已销项闭环，保留只读查阅。',
    }
  }
  if (!params.canRectifyByRole) {
    return {
      canViewHistory: true,
      canWrite: false,
      readonlyNotice: params.rectifyReason || '当前身份无权执行本节点隐患补拍或销项，已切换为只读视图。',
    }
  }
  return {
    canViewHistory: true,
    canWrite: true,
    readonlyNotice: '',
  }
}
