import type { AdaptedNodeTask } from '@/adapter'
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mockListProjectMembers = vi.fn()
const mockListProjectNodes = vi.fn()
const mockGetNodeWorkbench = vi.fn()
const mockListByProject = vi.fn()
const mockUploadEvidence = vi.fn()
const mockCreateDraft = vi.fn()
const mockSeal = vi.fn()

vi.mock('@/api/module_tenant', () => ({
  TenantAPI: {
    listProjectMembers: (...args: unknown[]) => mockListProjectMembers(...args),
    listProjectNodes: (...args: unknown[]) => mockListProjectNodes(...args),
    getNodeWorkbench: (...args: unknown[]) => mockGetNodeWorkbench(...args),
  },
}))

vi.mock('@/api/module_evidence', () => ({
  EvidenceMediaAPI: {
    listByProject: (...args: unknown[]) => mockListByProject(...args),
    createDraft: (...args: unknown[]) => mockCreateDraft(...args),
    seal: (...args: unknown[]) => mockSeal(...args),
  },
}))

vi.mock('@/utils/evidenceUpload', () => ({
  uploadEvidenceFile: (...args: unknown[]) => mockUploadEvidence(...args),
}))

const { useMpSessionStore } = await import('@/store/mpSessionStore')
const { useUserStore } = await import('@/store/userStore')

describe('mpSessionStore — 专家复核回归（E-P1-01 多文号独立与 E-P1-02 成员列表 403 降级）', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockListProjectMembers.mockReset()
    mockListProjectNodes.mockReset()
    mockGetNodeWorkbench.mockReset()
    mockListByProject.mockReset()
    mockUploadEvidence.mockReset()
    mockCreateDraft.mockReset()
    mockSeal.mockReset()
    useUserStore().setUserInfo({
      id: 101,
      username: 'e2e_mp_admin',
      name: 'E2E企业管理员',
      is_superuser: false,
      menus: [],
    })
  })

  it('e-P1-01: 多份不同文号纸质单据同批提交各自保留单一 related_doc_nos（禁逗号拼接覆盖）', async () => {
    const store = useMpSessionStore()
    store.selectedProjectId = 2
    mockListProjectMembers.mockResolvedValue([])
    mockListProjectNodes.mockResolvedValue([])
    mockGetNodeWorkbench.mockResolvedValue({
      total: 1,
      pending: 0,
      pending_rectify: 1,
      closed_normal: 0,
      closed_rectified: 0,
      closed: 0,
      completion_rate: 0,
    })
    mockListByProject.mockResolvedValue([])
    mockUploadEvidence
      .mockResolvedValueOnce({ sessionId: 'sess-p1' })
      .mockResolvedValueOnce({ sessionId: 'sess-p2' })
    mockCreateDraft
      .mockResolvedValueOnce({ id: 501 })
      .mockResolvedValueOnce({ id: 502 })
    const sealedBase = {
      status: 'sealed',
      integrity_status: 'ok',
      media_kind: 'paper',
      rectify_flag: 'QZ',
      attach_tag: 'QZ',
      nonlist_scene: null,
      stage_code: '02',
      category_code: '01',
      node_code: 'A-1-1',
      storage_path: '01/02/paper/test_QZ.JPG',
      sha256: 'a'.repeat(64),
      media_guid: 'g-test',
      shooter_emp_no: 'E2E001',
      uploader_emp_no: 'E2E001',
      shot_at: '2026-12-27 10:00:00',
      attested_at: '2026-12-27 10:00:05',
      is_accident: false,
      project_id: 2,
      project_node_id: 9,
      uuid: 'u-m',
    }
    mockSeal
      .mockResolvedValueOnce({ ...sealedBase, id: 501, related_doc_nos: 'TZ-001' })
      .mockResolvedValueOnce({ ...sealedBase, id: 502, related_doc_nos: 'ZT-002' })

    const task: AdaptedNodeTask = {
      id: 9,
      uuid: 'u-task-9',
      project_id: 2,
      node_source: 'standard',
      backend_node_source: 'baseline',
      standard_node_id: 1,
      tenant_node_ext_id: null,
      baseline_version_id: 1,
      node_code: 'A-1-1',
      category_code: '01',
      stage_code: '02',
      capture_mode: 'P',
      min_duty_role: 'SA',
      process_name: '基坑监测点巡查',
      site_part: '东侧基坑',
      node_status: 'pending_rectify',
      has_defect: true,
      rectify_deadline: '2026-12-30',
      raw_rectify_deadline: '2026-12-30 23:59:59',
      submitted_by_user_id: 101,
      submitted_role: 'SA',
      submitted_at_display: '2026-12-27 10:00',
      submit_note: '原隐患说明',
      rectified_by_user_id: null,
      rectified_role: null,
      rectified_at_display: '',
      rectify_note: null,
      description: null,
      lock_version: 2,
      created_id: 101,
      created_at_display: '2026-12-27 09:00',
    }
    const drafts: LocalDraftMedia[] = [
      {
        id: 'd1',
        mediaType: 'paper',
        tempFilePath: 'wxfile://tmp/tz1.jpg',
        sizeBytes: 1024,
        docNo: 'TZ-001',
        title: '通知单 TZ-001',
        capturedAtIso: '2026-12-27T10:00:00+08:00',
      },
      {
        id: 'd2',
        mediaType: 'paper',
        tempFilePath: 'wxfile://tmp/zt2.jpg',
        sizeBytes: 1024,
        docNo: 'ZT-002',
        title: '暂停令 ZT-002',
        capturedAtIso: '2026-12-27T10:01:00+08:00',
      },
    ]

    await store.appendHazardMedia({
      task,
      drafts,
      rectifyUiTag: '_QZ',
      // 模拟外部误传逗号拼接字符串，单据草稿自身 d.docNo 必须优先
      relatedDocNos: 'TZ-001,ZT-002',
    })

    expect(mockCreateDraft).toHaveBeenCalledTimes(2)
    expect(mockCreateDraft.mock.calls[0][0].related_doc_nos).toBe('TZ-001')
    expect(mockCreateDraft.mock.calls[1][0].related_doc_nos).toBe('ZT-002')
  })

  it('e-P1-02: listProjectMembers 403 静默降级 []，放行无任命权企业管理员只读进工作台', async () => {
    const store = useMpSessionStore()
    store.selectedProjectId = 2
    mockListProjectMembers.mockRejectedValue(Object.assign(new Error('无任命权限'), { statusCode: 403 }))
    mockListProjectNodes.mockResolvedValue([])
    mockGetNodeWorkbench.mockResolvedValue({
      total: 0,
      pending: 0,
      pending_rectify: 0,
      closed_normal: 0,
      closed_rectified: 0,
      closed: 0,
      completion_rate: 0,
    })
    mockListByProject.mockResolvedValue([])

    await store.refreshCurrentProject()
    expect(mockListProjectMembers).toHaveBeenCalledWith(2, { silent: true })
    expect(store.projectMembers).toEqual([])
    expect(store.myProjectRole).toBeNull()
    expect(store.enterpriseFrozen).toBe(false)
  })

  it('e-P1-02: listProjectMembers 401 ENTERPRISE_FROZEN 置位冻结且 500 正常抛错', async () => {
    const store = useMpSessionStore()
    store.selectedProjectId = 2
    mockListProjectNodes.mockResolvedValue([])
    mockGetNodeWorkbench.mockResolvedValue({
      total: 0,
      pending: 0,
      pending_rectify: 0,
      closed_normal: 0,
      closed_rectified: 0,
      closed: 0,
      completion_rate: 0,
    })
    mockListByProject.mockResolvedValue([])

    mockListProjectMembers.mockRejectedValueOnce(
      Object.assign(new Error('企业已冻结'), { statusCode: 401, error_code: 'ENTERPRISE_FROZEN' }),
    )
    await store.refreshCurrentProject()
    expect(store.enterpriseFrozen).toBe(true)

    mockListProjectMembers.mockRejectedValueOnce(Object.assign(new Error('服务异常'), { statusCode: 500 }))
    await expect(store.refreshCurrentProject()).rejects.toThrow('服务异常')
  })
})
