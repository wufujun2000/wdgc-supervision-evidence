import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mockUpload = vi.fn()
const mockCreateDraft = vi.fn()
const mockSeal = vi.fn()

vi.mock('@/utils/evidenceUpload', () => ({
  uploadEvidenceFile: (...args: unknown[]) => mockUpload(...args),
}))

vi.mock('@/api/module_evidence', () => ({
  EvidenceMediaAPI: {
    createDraft: (...args: unknown[]) => mockCreateDraft(...args),
    seal: (...args: unknown[]) => mockSeal(...args),
  },
}))

const { useUploadQueueStore } = await import('@/store/uploadQueueStore')

describe('uploadQueueStore — 弱网断点续传固化闭环（TR-P1-02）', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockUpload.mockReset()
    mockCreateDraft.mockReset()
    mockSeal.mockReset()
  })

  it('缺少 draftMeta 的存量记录绝不误标已完成，返回 uploaded_pending_seal', async () => {
    mockUpload.mockResolvedValue({ sessionId: 'sess-1' })
    const store = useUploadQueueStore()
    const item = store.enqueue({
      projectId: 1,
      userId: 10,
      taskId: 2,
      nodeCode: 'A-1-1',
      processName: '基坑巡查',
      sitePart: '东侧',
      mediaType: 'photo',
      filePath: 'wxfile://tmp/a.jpg',
      fileName: 'a.jpg',
      fileSizeBytes: 1024,
      status: 'failed',
    })

    const res = await store.resumeItem(item.id)
    expect(res).toBe('uploaded_pending_seal')
    expect(store.items[0].status).toBe('uploaded_pending_seal')
    expect(store.items[0].sessionId).toBe('sess-1')
    expect(mockCreateDraft).not.toHaveBeenCalled()
    expect(mockSeal).not.toHaveBeenCalled()
  })

  it('含 draftMeta 的记录在续传分片后依次执行 createDraft 与 seal 再标记 completed', async () => {
    mockUpload.mockResolvedValue({ sessionId: 'sess-2' })
    mockCreateDraft.mockResolvedValue({ id: 88 })
    mockSeal.mockResolvedValue({ id: 88, status: 'sealed' })

    const store = useUploadQueueStore()
    const item = store.enqueue({
      projectId: 1,
      userId: 10,
      taskId: 2,
      nodeCode: 'A-1-1',
      processName: '基坑巡查',
      sitePart: '东侧',
      mediaType: 'photo',
      filePath: 'wxfile://tmp/b.jpg',
      fileName: 'b.jpg',
      fileSizeBytes: 1024,
      status: 'failed',
      draftMeta: {
        kind: 'catalog',
        projectNodeId: 2,
        rectifyUiTag: '_QZ',
        shotAt: '2026-12-27T10:00:00+08:00',
        relatedDocNos: '',
        coreRiskBrief: '隐患原貌',
        mediaGuid: 'guid-fixed-1',
        supplementNote: null,
        gps: null,
        bimComponentCode: null,
        siteLocationDesc: '东侧',
      },
    })

    const res = await store.resumeItem(item.id)
    expect(res).toBe('completed')
    expect(mockUpload).toHaveBeenCalledTimes(1)
    expect(mockCreateDraft).toHaveBeenCalledTimes(1)
    expect(mockCreateDraft.mock.calls[0][0]).toMatchObject({
      session_id: 'sess-2',
      project_node_id: 2,
      rectify_flag: 'QZ',
      attach_tag: 'QZ',
      media_guid: 'guid-fixed-1',
    })
    expect(mockSeal).toHaveBeenCalledWith(88)
    expect(store.items[0].status).toBe('completed')
    expect(store.items[0].createdDraftId).toBe(88)
  })

  it('已存在 sessionId 与 createdDraftId 时跳过重传与重复建草稿，直接幂等 seal', async () => {
    mockSeal.mockResolvedValue({ id: 99, status: 'sealed' })
    const store = useUploadQueueStore()
    const item = store.enqueue({
      projectId: 1,
      userId: 10,
      taskId: null,
      nodeCode: 'T-00',
      processName: '应急演练',
      sitePart: '北侧',
      mediaType: 'photo',
      filePath: 'wxfile://tmp/c.jpg',
      fileName: 'c.jpg',
      fileSizeBytes: 1024,
      sessionId: 'sess-3',
      createdDraftId: 99,
      status: 'failed',
      draftMeta: {
        kind: 'nonlist',
        subdirKey: 'emergency',
        stageCode: '02',
        shotAt: '2026-12-27T10:00:00+08:00',
        relatedDocNos: '',
        coreRiskBrief: '演练',
        mediaGuid: 'guid-fixed-2',
        supervisionInspectNo: null,
        supplementNote: null,
        siteLocationDesc: '北侧',
      },
    })

    const res = await store.resumeItem(item.id)
    expect(res).toBe('completed')
    expect(mockUpload).not.toHaveBeenCalled()
    expect(mockCreateDraft).not.toHaveBeenCalled()
    expect(mockSeal).toHaveBeenCalledWith(99)
  })
})
