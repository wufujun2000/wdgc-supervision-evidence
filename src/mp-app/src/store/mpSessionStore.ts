import type {
  AdaptedCatalogNode,
  AdaptedMediaItem,
  AdaptedNodeTask,
} from '@/adapter'
import type {
  ProjectMemberOut,
  ProjectNodeReviewOut,
  ProjectNodeWorkbenchOut,
  ProjectOut,
} from '@/api/module_tenant'
import type {
  ConstructionStageCode,
  HazardCategoryCode,
  MediaTypeCode,
  MobileTabKey,
  NonCatalogSubdirKey,
  ProjectRoleCode,
} from '@/constants/enums'
import { defineStore } from 'pinia'
import {
  adaptCatalogNode,
  adaptMediaOut,
  adaptProjectNode,
  buildCatalogMediaDraftPayload,
  buildCreateProjectNodePayload,
  buildNonListMediaDraftPayload,
  buildRectifyClosePayload,
  buildRectifyInfoUpdatePayload,
} from '@/adapter'
import { EvidenceMediaAPI } from '@/api/module_evidence'
import { TenantAPI } from '@/api/module_tenant'
import { useUploadQueueStore } from '@/store/uploadQueueStore'
import { useUserStore } from '@/store/userStore'
import { toCnIsoNow } from '@/utils/date'
import { uploadEvidenceFile } from '@/utils/evidenceUpload'
import { generateMediaGuid } from '@/utils/password'

export interface LocalDraftMedia {
  id: string
  mediaType: MediaTypeCode
  tempFilePath: string
  sizeBytes: number
  durationSec?: number
  originalSizeBytes?: number
  compressed?: boolean
  docNo?: string
  pageIndex?: number
  title: string
  capturedAtIso: string
  /** 固定幂等 GUID 与已固化 ID，防止部分失败重试时重复上传入库 */
  mediaGuid?: string
  sealedMediaId?: number
}

function isFrozenError(err: unknown): boolean {
  const errorCode = (err as { error_code?: string | null } | null)?.error_code
  return errorCode === 'ENTERPRISE_FROZEN'
}

function isPlatformRoleUser(user: ReturnType<typeof useUserStore>['userInfo']): boolean {
  if (!user)
    return false
  if (user.is_superuser)
    return true
  return (user.menus ?? []).some(m => (m.permission ?? '').startsWith('module_platform:'))
}

/**
 * 小程序业务会话与真实后端数据编排 Store（0 Mock）。
 */
export const useMpSessionStore = defineStore('mpSession', {
  state: () => ({
    enterpriseFrozen: false,
    projects: [] as ProjectOut[],
    selectedProjectId: 0,
    projectMembers: [] as ProjectMemberOut[],
    tasks: [] as AdaptedNodeTask[],
    workbench: null as ProjectNodeWorkbenchOut | null,
    mediaItems: [] as AdaptedMediaItem[],
    reviewsByNodeId: {} as Record<number, ProjectNodeReviewOut[]>,
    catalogNodes: [] as AdaptedCatalogNode[],
    catalogBaselineCode: '',
    activeTaskId: 0,
    tasksInitialTab: null as 'pending' | 'pending_rectify' | 'closed' | null,
    tasksAutoOpenSelectNode: false,
    loading: false,
    lastError: '',
  }),

  getters: {
    currentProject(state): ProjectOut | null {
      return state.projects.find(p => p.id === state.selectedProjectId) ?? null
    },

    activeTask(state): AdaptedNodeTask | null {
      return state.tasks.find(t => t.id === state.activeTaskId) ?? null
    },

    isPlatformRole(): boolean {
      return isPlatformRoleUser(useUserStore().userInfo)
    },

    myAppointment(state): ProjectMemberOut | null {
      const username = useUserStore().userInfo?.username
      if (!username || !state.selectedProjectId)
        return null
      return state.projectMembers.find(m => m.status === 0 && m.username === username) ?? null
    },

    myProjectRole(): ProjectRoleCode | null {
      return this.myAppointment?.role_code ?? null
    },

    myHazardCodes(): HazardCategoryCode[] {
      return this.myAppointment?.hazard_codes ?? []
    },

    effectiveTabs(): MobileTabKey[] {
      if (this.isPlatformRole)
        return []
      const role = this.myProjectRole
      if (!role)
        return ['home', 'profile']
      if (role === 'SZ')
        return ['home', 'tasks', 'review', 'profile']
      return ['home', 'tasks', 'queue', 'profile']
    },

    nonCatalogMedia(state): AdaptedMediaItem[] {
      return state.mediaItems.filter(m => m.project_node_id === null && !m.is_deleted)
    },

    /** 返回节点下全部未删除媒体（含草稿与已固化；齐件/数量统计点须显式过滤 status === 'sealed'） */
    projectSealedMediaByNode(state): (nodeId: number) => AdaptedMediaItem[] {
      return (nodeId: number) =>
        state.mediaItems.filter(m => m.project_node_id === nodeId && !m.is_deleted)
    },
  },

  actions: {
    resetSessionData() {
      this.enterpriseFrozen = false
      this.projects = []
      this.selectedProjectId = 0
      this.projectMembers = []
      this.tasks = []
      this.workbench = null
      this.mediaItems = []
      this.reviewsByNodeId = {}
      this.catalogNodes = []
      this.catalogBaselineCode = ''
      this.activeTaskId = 0
      this.tasksInitialTab = null
      this.tasksAutoOpenSelectNode = false
      this.lastError = ''
    },

    async loadProjects(): Promise<ProjectOut[]> {
      this.lastError = ''
      if (this.isPlatformRole) {
        this.projects = []
        return []
      }
      try {
        const list = await TenantAPI.listProjects()
        this.enterpriseFrozen = false
        this.projects = list ?? []
        if (this.selectedProjectId && !this.projects.some(p => p.id === this.selectedProjectId))
          this.selectedProjectId = 0
        if (!this.selectedProjectId && this.projects.length === 1)
          this.selectedProjectId = this.projects[0].id
        return this.projects
      }
      catch (err) {
        if (isFrozenError(err)) {
          this.enterpriseFrozen = true
          this.lastError = '本企业已被冻结，已保留历史本地视图只读查阅。'
          return this.projects
        }
        this.lastError = err instanceof Error ? err.message : '加载项目列表失败'
        throw err
      }
    },

    async selectProject(projectId: number) {
      this.selectedProjectId = projectId
      this.activeTaskId = 0
      this.catalogNodes = []
      await this.refreshCurrentProject()
    },

    async refreshCurrentProject() {
      const projectId = this.selectedProjectId
      if (!projectId || this.isPlatformRole)
        return
      this.loading = true
      this.lastError = ''
      try {
        // 无任命权的企业管理员（如 e2e_mp_admin）无权拉取成员列表，仅对 403 降级为 []，保留 401 冻结与 5xx 抛出（T-0037-E-P1-02）
        const membersPromise = TenantAPI.listProjectMembers(projectId, { silent: true }).catch((err) => {
          const status = (err as { statusCode?: number } | null)?.statusCode
          const code = (err as { error_code?: string | null } | null)?.error_code
          if (status === 403 && code !== 'ENTERPRISE_FROZEN')
            return []
          throw err
        })
        const [members, nodes, workbench, media] = await Promise.all([
          membersPromise,
          TenantAPI.listProjectNodes(projectId),
          TenantAPI.getNodeWorkbench(projectId),
          EvidenceMediaAPI.listByProject(projectId),
        ])
        this.enterpriseFrozen = false
        this.projectMembers = members ?? []
        this.tasks = (nodes ?? []).map(adaptProjectNode)
        this.workbench = workbench
        this.mediaItems = (media ?? []).map(adaptMediaOut)
        if (this.activeTaskId && !this.tasks.some(t => t.id === this.activeTaskId))
          this.activeTaskId = 0
      }
      catch (err) {
        if (isFrozenError(err)) {
          this.enterpriseFrozen = true
          this.lastError = '本企业已被冻结，当前保留只读历史记录。'
          return
        }
        this.lastError = err instanceof Error ? err.message : '刷新项目数据失败'
        throw err
      }
      finally {
        this.loading = false
      }
    },

    async loadNodeCatalog(keyword?: string) {
      if (!this.selectedProjectId)
        return []
      const res = await TenantAPI.getNodeCatalog(this.selectedProjectId, {
        keyword: keyword?.trim() || undefined,
      })
      this.catalogBaselineCode = res.baseline_version_code
      this.catalogNodes = (res.items ?? []).map(adaptCatalogNode)
      return this.catalogNodes
    },

    async loadNodeReviews(nodeId: number) {
      if (!this.selectedProjectId)
        return []
      const list = await TenantAPI.listNodeReviews(this.selectedProjectId, nodeId)
      this.reviewsByNodeId = { ...this.reviewsByNodeId, [nodeId]: list ?? [] }
      return list ?? []
    },

    async addNodeTask(item: AdaptedCatalogNode, sitePart: string, description?: string) {
      if (!this.selectedProjectId)
        throw new Error('请先选择项目')
      const payload = buildCreateProjectNodePayload(item, sitePart, description)
      const created = await TenantAPI.createProjectNode(this.selectedProjectId, payload)
      const adapted = adaptProjectNode(created)
      await this.refreshCurrentProject()
      this.activeTaskId = adapted.id
      return adapted
    },

    async voidBlankTask(nodeId: number, expectedLockVersion?: number) {
      if (!this.selectedProjectId)
        throw new Error('请先选择项目')
      await TenantAPI.voidProjectNode(this.selectedProjectId, nodeId, '小程序端作废空白任务', expectedLockVersion)
      await this.refreshCurrentProject()
    },

    /** 上传并创建草稿 + 固化（全部走真实 2MiB 分片通道；失败自动保留在上传队列中） */
    async uploadAndSealCatalogItem(params: {
      task: AdaptedNodeTask
      draft: LocalDraftMedia
      rectifyUiTag: '_QZ' | '_GZ' | '_HW' | null
      coreRiskBrief: string
      supplementNote?: string | null
      relatedDocNos?: string
      gps?: string | null
      bimComponentCode?: string | null
    }): Promise<AdaptedMediaItem> {
      const queueStore = useUploadQueueStore()
      const userId = useUserStore().userInfo?.id ?? null
      const mediaGuid = params.draft.mediaGuid || generateMediaGuid()
      params.draft.mediaGuid = mediaGuid
      const draftMeta = {
        kind: 'catalog' as const,
        projectNodeId: params.task.id,
        rectifyUiTag: params.rectifyUiTag,
        shotAt: params.draft.capturedAtIso,
        relatedDocNos: params.draft.docNo || params.relatedDocNos || '',
        coreRiskBrief: params.coreRiskBrief,
        mediaGuid,
        supplementNote: params.supplementNote ?? null,
        gps: params.gps ?? null,
        bimComponentCode: params.bimComponentCode ?? null,
        siteLocationDesc: params.task.site_part,
      }
      const qItem = queueStore.enqueue({
        projectId: params.task.project_id,
        userId,
        taskId: params.task.id,
        nodeCode: params.task.node_code,
        processName: params.task.process_name,
        sitePart: params.task.site_part,
        mediaType: params.draft.mediaType,
        filePath: params.draft.tempFilePath,
        fileName: params.draft.title,
        fileSizeBytes: params.draft.sizeBytes,
        draftMeta,
        status: 'uploading',
      })
      try {
        const uploaded = await uploadEvidenceFile({
          projectId: params.task.project_id,
          filePath: params.draft.tempFilePath,
          fileSize: params.draft.sizeBytes,
          onProgress: (progress) => {
            queueStore.updateItem(qItem.id, {
              receivedChunks: progress.received,
              totalChunks: progress.total,
              percent: progress.percent,
            })
          },
        })
        queueStore.updateItem(qItem.id, { sessionId: uploaded.sessionId, percent: 100 })
        const draftPayload = buildCatalogMediaDraftPayload({
          sessionId: uploaded.sessionId,
          projectNodeId: params.task.id,
          mediaType: params.draft.mediaType,
          rectifyUiTag: params.rectifyUiTag,
          shotAt: params.draft.capturedAtIso,
          clientClock: toCnIsoNow(),
          relatedDocNos: params.draft.docNo || params.relatedDocNos || '',
          coreRiskBrief: params.coreRiskBrief,
          mediaGuid,
          supplementNote: params.supplementNote ?? null,
          gps: params.gps ?? null,
          bimComponentCode: params.bimComponentCode ?? null,
          siteLocationDesc: params.task.site_part,
        })
        const createdDraft = await EvidenceMediaAPI.createDraft(draftPayload)
        queueStore.updateItem(qItem.id, { createdDraftId: createdDraft.id })
        const sealed = await EvidenceMediaAPI.seal(createdDraft.id)
        params.draft.sealedMediaId = sealed.id
        queueStore.updateItem(qItem.id, { status: 'completed', receivedChunks: qItem.totalChunks, percent: 100 })
        return adaptMediaOut(sealed)
      }
      catch (err) {
        const message = err instanceof Error ? err.message : '证据上传失败，已在队列中保留'
        queueStore.updateItem(qItem.id, { status: 'failed', errorReason: message })
        if (isFrozenError(err))
          this.enterpriseFrozen = true
        throw err
      }
    },

    async submitNormalNode(params: {
      task: AdaptedNodeTask
      drafts: LocalDraftMedia[]
      paperDocs: LocalDraftMedia[]
      supplementNote: string
      gps?: string
      bimCode?: string
      hasDefect: boolean
    }) {
      const all = [...params.drafts, ...params.paperDocs]
      const docNos = Array.from(new Set(params.paperDocs.map(d => d.docNo).filter(Boolean))).join(',')
      for (const d of all) {
        if (d.sealedMediaId)
          continue
        // 严格解耦：常规履证无论是否勾选风险，rectifyUiTag 恒为 null，绝不转为 _QZ
        await this.uploadAndSealCatalogItem({
          task: params.task,
          draft: d,
          rectifyUiTag: null,
          coreRiskBrief: `${params.task.node_code} ${params.task.process_name}`.slice(0, 200),
          supplementNote: params.supplementNote.trim() ? params.supplementNote.trim().slice(0, 50) : null,
          relatedDocNos: d.docNo || docNos,
          gps: params.gps || null,
          bimComponentCode: params.bimCode || null,
        })
      }
      const updated = await TenantAPI.submitProjectNode(params.task.project_id, params.task.id, {
        has_defect: params.hasDefect,
        // 常规备注已独立落单条证据 B104（<=50字）；节点 submit_note 留待隐患页独立填写
        submit_note: params.hasDefect ? null : (params.supplementNote.trim() || null),
        expected_lock_version: params.task.lock_version,
      })
      await this.refreshCurrentProject()
      return adaptProjectNode(updated)
    },

    async appendHazardMedia(params: {
      task: AdaptedNodeTask
      drafts: LocalDraftMedia[]
      rectifyUiTag: '_QZ' | '_GZ' | '_HW'
      relatedDocNos?: string
    }) {
      for (const d of params.drafts) {
        if (d.sealedMediaId)
          continue
        await this.uploadAndSealCatalogItem({
          task: params.task,
          draft: d,
          rectifyUiTag: params.rectifyUiTag,
          coreRiskBrief: `${params.task.node_code} ${params.rectifyUiTag} ${d.title}`.slice(0, 200),
          relatedDocNos: d.docNo || params.relatedDocNos || '',
        })
      }
      await this.refreshCurrentProject()
    },

    async saveRectifyInfo(params: {
      task: AdaptedNodeTask
      submitNote?: string | null
      rectifyDeadline?: string | null
      includeSubmitNote?: boolean
      includeDeadline?: boolean
    }) {
      const payload = buildRectifyInfoUpdatePayload({
        submitNote: params.submitNote,
        rectifyDeadline: params.rectifyDeadline,
        expectedLockVersion: params.task.lock_version,
        includeSubmitNote: params.includeSubmitNote,
        includeDeadline: params.includeDeadline,
      })
      const updated = await TenantAPI.updateRectifyInfo(params.task.project_id, params.task.id, payload)
      await this.refreshCurrentProject()
      return adaptProjectNode(updated)
    },

    async closeHazardNode(params: {
      task: AdaptedNodeTask
      rectifyNote: string
    }) {
      const payload = buildRectifyClosePayload({
        rectifyNote: params.rectifyNote,
        expectedLockVersion: params.task.lock_version,
      })
      const updated = await TenantAPI.rectifyCloseNode(params.task.project_id, params.task.id, payload)
      await this.refreshCurrentProject()
      return adaptProjectNode(updated)
    },

    async submitNonListEvidence(params: {
      subdirKey: NonCatalogSubdirKey
      stageCode: ConstructionStageCode
      drafts: LocalDraftMedia[]
      coreRiskBrief: string
      siteLocationDesc: string
      relatedDocNos?: string
      supervisionInspectNo?: string
      supplementNote?: string
    }) {
      if (!this.selectedProjectId)
        throw new Error('请先选择项目')
      const queueStore = useUploadQueueStore()
      const userId = useUserStore().userInfo?.id ?? null
      const results = []
      for (const draft of params.drafts) {
        if (draft.sealedMediaId)
          continue
        const mediaGuid = draft.mediaGuid || generateMediaGuid()
        draft.mediaGuid = mediaGuid
        const draftMeta = {
          kind: 'nonlist' as const,
          subdirKey: params.subdirKey,
          stageCode: params.stageCode,
          shotAt: draft.capturedAtIso,
          relatedDocNos: params.relatedDocNos ?? '',
          coreRiskBrief: params.coreRiskBrief,
          mediaGuid,
          supervisionInspectNo: params.supervisionInspectNo ?? null,
          supplementNote: params.supplementNote ?? null,
          siteLocationDesc: params.siteLocationDesc,
        }
        const qItem = queueStore.enqueue({
          projectId: this.selectedProjectId,
          userId,
          taskId: null,
          nodeCode: 'T-00',
          processName: params.coreRiskBrief,
          sitePart: params.siteLocationDesc,
          mediaType: draft.mediaType,
          filePath: draft.tempFilePath,
          fileName: draft.title,
          fileSizeBytes: draft.sizeBytes,
          draftMeta,
          status: 'uploading',
        })
        try {
          const uploaded = await uploadEvidenceFile({
            projectId: this.selectedProjectId,
            filePath: draft.tempFilePath,
            fileSize: draft.sizeBytes,
            onProgress: (progress) => {
              queueStore.updateItem(qItem.id, {
                receivedChunks: progress.received,
                totalChunks: progress.total,
                percent: progress.percent,
              })
            },
          })
          queueStore.updateItem(qItem.id, { sessionId: uploaded.sessionId, percent: 100 })
          const draftPayload = buildNonListMediaDraftPayload({
            sessionId: uploaded.sessionId,
            subdirKey: params.subdirKey,
            stageCode: params.stageCode,
            mediaType: draft.mediaType,
            shotAt: draft.capturedAtIso,
            clientClock: toCnIsoNow(),
            relatedDocNos: params.relatedDocNos,
            coreRiskBrief: params.coreRiskBrief,
            mediaGuid,
            supervisionInspectNo: params.supervisionInspectNo,
            supplementNote: params.supplementNote,
            siteLocationDesc: params.siteLocationDesc,
          })
          const created = await EvidenceMediaAPI.createDraft(draftPayload)
          queueStore.updateItem(qItem.id, { createdDraftId: created.id })
          const sealed = await EvidenceMediaAPI.seal(created.id)
          draft.sealedMediaId = sealed.id
          queueStore.updateItem(qItem.id, { status: 'completed', sessionId: uploaded.sessionId, percent: 100 })
          results.push(adaptMediaOut(sealed))
        }
        catch (err) {
          const message = err instanceof Error ? err.message : '专项取证上传失败'
          queueStore.updateItem(qItem.id, { status: 'failed', errorReason: message })
          if (isFrozenError(err))
            this.enterpriseFrozen = true
          throw err
        }
      }
      await this.refreshCurrentProject()
      return results
    },

    async addDirectorReview(nodeId: number, content: string) {
      if (!this.selectedProjectId)
        throw new Error('请先选择项目')
      const created = await TenantAPI.addNodeReview(this.selectedProjectId, nodeId, content.trim())
      await this.loadNodeReviews(nodeId)
      return created
    },

    async verifyMediaHash(mediaId: number) {
      const res = await EvidenceMediaAPI.verifyHash(mediaId)
      const idx = this.mediaItems.findIndex(m => m.id === mediaId)
      if (idx >= 0) {
        const tampered = res.integrity_status === 'tampered'
        this.mediaItems[idx] = {
          ...this.mediaItems[idx],
          integrity_status: res.integrity_status,
          sha256_tampered: tampered,
          can_preview: !tampered && !this.mediaItems[idx].is_deleted,
          sha256_hash: res.sha256,
        }
      }
      return res
    },

    async previewControlledMedia(item: AdaptedMediaItem) {
      if (item.sha256_tampered || item.integrity_status === 'tampered')
        throw new Error('该证据哈希校验异常（疑似篡改），已阻断常规预览。')
      const res = await EvidenceMediaAPI.preview(item.id)
      // #ifdef MP-WEIXIN
      if (typeof uni.previewMedia === 'function') {
        uni.previewMedia({
          sources: [{
            url: res.url,
            type: item.media_type === 'video' ? 'video' : 'image',
          }],
        })
        return res
      }
      // #endif
      if (item.media_type === 'video') {
        uni.showModal({
          title: '受控视频预览地址',
          content: '已在非微信原生环境获取短时只读预签名地址，请在微信真机使用原生播放器查验。',
          showCancel: false,
          confirmText: '知道了',
        })
      }
      else {
        uni.previewImage({ urls: [res.url] })
      }
      return res
    },
  },
})
