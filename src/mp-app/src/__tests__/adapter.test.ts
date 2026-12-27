import { describe, expect, it } from 'vitest'
import {
  adaptMediaOut,
  buildCatalogMediaDraftPayload,
  buildCreateProjectNodePayload,
  buildNonListMediaDraftPayload,
  buildRectifyClosePayload,
  buildRectifyInfoUpdatePayload,
  computeHazardReadiness,
  fromBackendNodeSource,
  resolveHazardReadWriteState,
  resolveTaskActionGuard,
  toBackendNodeSource,
} from '@/adapter'
import { formatBackendDeadlineToCnYmd, formatDateTime, isDeadlineOverdue } from '@/utils/date'

describe('adapter.ts — 节点来源、媒体契约、4项齐件与读写分离', () => {
  it('显式映射 node_source 并强制互斥提交来源 ID', () => {
    expect(toBackendNodeSource('standard')).toBe('baseline')
    expect(toBackendNodeSource('tenant_ext')).toBe('ext')
    expect(fromBackendNodeSource('baseline')).toBe('standard')
    expect(fromBackendNodeSource('ext')).toBe('tenant_ext')

    expect(
      buildCreateProjectNodePayload(
        { node_source: 'baseline', standard_node_id: 101, tenant_node_ext_id: null },
        ' 1#基坑东侧 ',
      ),
    ).toEqual({
      node_source: 'baseline',
      standard_node_id: 101,
      tenant_node_ext_id: null,
      site_part: '1#基坑东侧',
      description: null,
    })

    expect(
      buildCreateProjectNodePayload(
        { node_source: 'ext', standard_node_id: null, tenant_node_ext_id: 22 },
        '4#脚手架',
      ),
    ).toMatchObject({
      node_source: 'ext',
      standard_node_id: null,
      tenant_node_ext_id: 22,
    })

    expect(() =>
      buildCreateProjectNodePayload(
        { node_source: 'baseline', standard_node_id: 101, tenant_node_ext_id: 22 },
        '双ID非法',
      ),
    ).toThrow()
  })

  it('清单常规履证与整改 _QZ/_GZ/_HW 显式映射，禁止将 LZ/YJ/JC 写入 rectify_flag', () => {
    const base = {
      sessionId: 'sess-1',
      projectNodeId: 12,
      mediaType: 'photo' as const,
      shotAt: '2026-12-27T10:00:00.000+08:00',
      clientClock: '2026-12-27T10:00:01.000+08:00',
      coreRiskBrief: '基坑支护监测',
      mediaGuid: '11111111-1111-4111-8111-111111111111',
    }

    const normal = buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: null, supplementNote: '常规拍摄无异常' })
    expect(normal.rectify_flag).toBeNull()
    expect(normal.attach_tag).toBeNull()
    expect(normal.stage_code).toBeNull()
    expect(normal.supplement_note).toBe('常规拍摄无异常')

    const qz = buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: '_QZ' })
    expect(qz.rectify_flag).toBe('QZ')
    expect(qz.attach_tag).toBe('QZ')

    expect(() => buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: null, supplementNote: 'x'.repeat(51) })).toThrow('50')

    const nonlist = buildNonListMediaDraftPayload({
      sessionId: 'sess-2',
      subdirKey: 'inspection',
      stageCode: '02',
      mediaType: 'photo',
      shotAt: base.shotAt,
      clientClock: base.clientClock,
      coreRiskBrief: '综合督查记录',
      mediaGuid: base.mediaGuid,
    })
    expect(nonlist.project_node_id).toBeNull()
    expect(nonlist.nonlist_scene).toBe('综合督查')
    expect(nonlist.stage_code).toBe('02')
    expect(nonlist.attach_tag).toBe('JC')
    expect(nonlist.rectify_flag).toBeNull()

    expect(() =>
      buildNonListMediaDraftPayload({
        sessionId: 'sess-3',
        subdirKey: 'emergency',
        stageCode: '' as '01',
        mediaType: 'photo',
        shotAt: base.shotAt,
        clientClock: base.clientClock,
        coreRiskBrief: '缺少阶段',
        mediaGuid: base.mediaGuid,
      }),
    ).toThrow('施工阶段')

    // LZ/YJ/JC 严禁写入清单节点的 rectify_flag
    expect(() => buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: '_LZ' as '_QZ' })).toThrow('禁止')
    expect(() => buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: '_YJ' as '_QZ' })).toThrow('禁止')
    expect(() => buildCatalogMediaDraftPayload({ ...base, rectifyUiTag: '_JC' as '_QZ' })).toThrow('禁止')

    // 应急/事故 00 非清单映射与 rectify_flag 强制为 null
    const em = buildNonListMediaDraftPayload({
      sessionId: 'sess-4',
      subdirKey: 'emergency',
      stageCode: '01',
      mediaType: 'video',
      shotAt: base.shotAt,
      clientClock: base.clientClock,
      coreRiskBrief: '应急演练录像',
      mediaGuid: base.mediaGuid,
    })
    expect(em.nonlist_scene).toBe('跨类别应急演练')
    expect(em.attach_tag).toBe('YJ')
    expect(em.rectify_flag).toBeNull()

    const lz = buildNonListMediaDraftPayload({
      sessionId: 'sess-5',
      subdirKey: 'accident',
      stageCode: '03',
      mediaType: 'paper',
      shotAt: base.shotAt,
      clientClock: base.clientClock,
      coreRiskBrief: '论证材料',
      mediaGuid: base.mediaGuid,
      attachTagOverride: 'LZ',
    })
    expect(lz.nonlist_scene).toBe('事故调查取证')
    expect(lz.attach_tag).toBe('LZ')
    expect(lz.rectify_flag).toBeNull()
  })

  it('4项齐件仅统计同节点 sealed + 未软删 + 未篡改记录（草稿/过程/跨节点/篡改均不计入）', () => {
    const items = [
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'photo', rectify_flag: 'QZ' },
      { project_node_id: 1, status: 'draft', is_deleted: false, integrity_status: 'ok', media_kind: 'paper', rectify_flag: 'QZ' },
      { project_node_id: 1, status: 'sealed', is_deleted: true, integrity_status: 'ok', media_kind: 'photo', rectify_flag: 'HW' },
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'tampered', media_kind: 'paper', rectify_flag: 'HW' },
      { project_node_id: 2, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'paper', rectify_flag: 'QZ' },
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'video', rectify_flag: 'GZ' },
    ]
    const r1 = computeHazardReadiness(1, items)
    expect(r1.readyCount).toBe(1)
    expect(r1.allReady).toBe(false)
    expect(r1.gzCount).toBe(1)
    expect(r1.missingKeys).toEqual(['qz_paper', 'hw_media', 'hw_paper'])

    const full = [
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'video', rectify_flag: 'QZ' },
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'paper', rectify_flag: 'QZ' },
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'photo', rectify_flag: 'HW' },
      { project_node_id: 1, status: 'sealed', is_deleted: false, integrity_status: 'ok', media_kind: 'paper', rectify_flag: 'HW' },
    ]
    expect(computeHazardReadiness(1, full).allReady).toBe(true)
  })

  it('东八区 rectify_deadline 转换（兼容无后缀东八区与 UTC ISO）、tampered 阻断预览与服务端文件名提取', () => {
    // UTC 15:59:59 对应东八区当日 23:59:59，不跨日偏移
    expect(formatBackendDeadlineToCnYmd('2026-12-30T15:59:59Z')).toBe('2026-12-30')
    // 后端 SuccessResponse 真实序列化的无后缀东八区时间（严禁误补 Z 偏移为 2026-12-31）
    expect(formatBackendDeadlineToCnYmd('2026-12-30 23:59:59')).toBe('2026-12-30')
    expect(formatBackendDeadlineToCnYmd('2026-12-30T23:59:59')).toBe('2026-12-30')
    expect(formatBackendDeadlineToCnYmd('2026-12-30')).toBe('2026-12-30')
    expect(formatDateTime('2026-12-30 18:05:59')).toBe('2026-12-30 18:05')
    expect(isDeadlineOverdue('2026-12-30T15:59:59Z', Date.parse('2026-12-30T23:59:58+08:00'))).toBe(false)
    expect(isDeadlineOverdue('2026-12-30T15:59:59Z', Date.parse('2026-12-31T00:00:00+08:00'))).toBe(true)
    expect(isDeadlineOverdue('2026-12-30 23:59:59', Date.parse('2026-12-30T23:59:58+08:00'))).toBe(false)
    expect(isDeadlineOverdue('2026-12-30 23:59:59', Date.parse('2026-12-31T00:00:00+08:00'))).toBe(true)

    const adapted = adaptMediaOut({
      id: 9,
      uuid: 'u-9',
      tenant_id: 1,
      project_id: 2,
      project_node_id: 3,
      status: 'sealed',
      integrity_status: 'tampered',
      lock_status: 'ON',
      project_code: 'PRJ-1',
      category_code: '01',
      stage_code: '02',
      node_code: 'A-1-1',
      capture_mode: 'P',
      media_kind: 'photo',
      shot_at: '2026-12-27T02:00:00Z',
      shooter_emp_no: 'E2E001',
      related_doc_nos: '',
      core_risk_brief: '风险样本',
      media_guid: 'g-1',
      gps: null,
      bim_component_code: null,
      site_location_desc: null,
      supplement_note: null,
      rectify_flag: 'QZ',
      supervision_inspect_no: null,
      ai_risk_labels: null,
      ai_confidence: null,
      ai_snapshot_ref: null,
      sha256: 'a'.repeat(64),
      attested_at: '2026-12-27T02:01:00Z',
      uploader_emp_no: 'E2E001',
      storage_path: '01_基坑工程/02_施工过程中/photo/server-canonical-01_QZ.JPG',
      client_clock_drift_ms: 0,
      chain_tx_hash: null,
      nonlist_scene: null,
      attach_tag: 'QZ',
      is_accident: false,
      min_duty_role: 'SA',
      created_id: 1,
      created_time: '2026-12-27T02:00:00Z',
      updated_time: '2026-12-27T02:00:00Z',
    })
    expect(adapted.sha256_tampered).toBe(true)
    expect(adapted.can_preview).toBe(false)
    expect(adapted.filename).toBe('server-canonical-01_QZ.JPG')
    expect(adapted.attach_tag).toBe('_QZ')
  })

  it('submit_note 与 rectify_note 彻底独立解耦，精准无权短标签与读写分离', () => {
    expect(
      buildRectifyInfoUpdatePayload({
        submitNote: '独立隐患说明',
        rectifyDeadline: '2026-12-31',
        expectedLockVersion: 2,
      }),
    ).toEqual({
      expected_lock_version: 2,
      submit_note: '独立隐患说明',
      rectify_deadline: '2026-12-31',
    })

    expect(buildRectifyClosePayload({ rectifyNote: '复查合格', expectedLockVersion: 3 })).toEqual({
      rectify_note: '复查合格',
      expected_lock_version: 3,
    })

    // 监理员面对 SP 门槛 -> 「需专监及以上」
    const gCap = resolveTaskActionGuard({
      task: { node_status: 'pending', min_duty_role: 'SP', category_code: '01', submitted_by_user_id: null },
      sealedEvidenceCount: 0,
      projectStatus: 0,
      enterpriseFrozen: false,
      projectRole: 'SA',
      boundCategories: [],
      currentUserId: 10,
    })
    expect(gCap.canCapture).toBe(false)
    expect(gCap.captureShortLabel).toBe('需专监及以上')

    // 监理员面对他人提报的待整改节点 -> 「无销项权限」（不得写「仅监理员可销项」）
    const gRec = resolveTaskActionGuard({
      task: { node_status: 'pending_rectify', min_duty_role: 'SA', category_code: '01', submitted_by_user_id: 99 },
      sealedEvidenceCount: 1,
      projectStatus: 0,
      enterpriseFrozen: false,
      projectRole: 'SA',
      boundCategories: [],
      currentUserId: 10,
    })
    expect(gRec.canRectify).toBe(false)
    expect(gRec.rectifyShortLabel).toBe('无销项权限')

    // 冻结 / 停工 / 竣工均保留历史只读（canViewHistory=true, canWrite=false）
    for (const scenario of [
      { enterpriseFrozen: true, projectStatus: 0 as const },
      { enterpriseFrozen: false, projectStatus: 1 as const },
      { enterpriseFrozen: false, projectStatus: 3 as const },
    ]) {
      const rw = resolveHazardReadWriteState({
        isPlatformRole: false,
        hasTask: true,
        canRectifyByRole: true,
        ...scenario,
      })
      expect(rw.canViewHistory).toBe(true)
      expect(rw.canWrite).toBe(false)
      expect(rw.readonlyNotice.length).toBeGreaterThan(0)
    }
  })
})
