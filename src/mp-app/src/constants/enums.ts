/**
 * 移动端生产枚举字典（对齐 backend/evidence_contract 与 DEC-005）。
 * 严禁在组件内硬编码状态码、角色名或危大类别。
 */
import type { TagType } from '@wot-ui/ui/components/wd-tag/types'

/** 项目四态（对齐 backend ProjectStatus）：0 在监 / 1 已停工 / 2 筹备中 / 3 已竣工（不可逆） */
export type ProjectStatusCode = 0 | 1 | 2 | 3

export const PROJECT_STATUS_META: Record<ProjectStatusCode, {
  value: ProjectStatusCode
  key: 'IN_SUPERVISION' | 'SUSPENDED' | 'PREPARING' | 'COMPLETED'
  label: string
  tagType: TagType
  canSelectNode: boolean
  canCapture: boolean
  canDirectorComment: boolean
  writeRule: string
}> = {
  0: {
    value: 0,
    key: 'IN_SUPERVISION',
    label: '在监',
    tagType: 'success',
    canSelectNode: true,
    canCapture: true,
    canDirectorComment: true,
    writeRule: '全量开放：支持现场按部位选加节点、相机实拍留痕及隐患闭环。',
  },
  1: {
    value: 1,
    key: 'SUSPENDED',
    label: '已停工',
    tagType: 'warning',
    canSelectNode: false,
    canCapture: false,
    canDirectorComment: true,
    writeRule: '项目已停工：仅保留历史记录只读查阅与总监批注，不可选加或现场拍照/销项。',
  },
  2: {
    value: 2,
    key: 'PREPARING',
    label: '筹备中',
    tagType: 'primary',
    canSelectNode: true,
    canCapture: false,
    canDirectorComment: true,
    writeRule: '项目筹备中：支持预选节点与作废空白任务，暂不可现场实拍或销项。',
  },
  3: {
    value: 3,
    key: 'COMPLETED',
    label: '已竣工',
    tagType: 'default',
    canSelectNode: false,
    canCapture: false,
    canDirectorComment: true,
    writeRule: '项目已竣工（不可逆终态）：保留历史记录只读查阅与总监批注，不可选加或现场采集。',
  },
}

/** 项目角色（按项目任命：总监 / 专监 / 监理员） */
export const PROJECT_ROLE = {
  SZ: { code: 'SZ', label: '总监理工程师', short: '总监', tagType: 'primary' as TagType, rank: 3 },
  SP: { code: 'SP', label: '专业监理工程师', short: '专监', tagType: 'primary' as TagType, rank: 2 },
  SA: { code: 'SA', label: '监理员', short: '监理员', tagType: 'success' as TagType, rank: 1 },
} as const
export type ProjectRoleCode = keyof typeof PROJECT_ROLE

/** 节点任务四枚举状态（对齐 backend ProjectNodeStatus） */
export const NODE_TASK_STATUS = {
  PENDING: { code: 'pending', label: '待留证', tagType: 'default' as TagType },
  PENDING_RECTIFY: { code: 'pending_rectify', label: '待整改复查', tagType: 'warning' as TagType },
  CLOSED_NORMAL: { code: 'closed_normal', label: '已闭环（正常）', tagType: 'success' as TagType },
  CLOSED_RECTIFIED: { code: 'closed_rectified', label: '已闭环（隐患已销项）', tagType: 'success' as TagType },
} as const
export type NodeTaskStatusCode = (typeof NODE_TASK_STATUS)[keyof typeof NODE_TASK_STATUS]['code']

/** 施工阶段字典 */
export const CONSTRUCTION_STAGE = {
  '01': { code: '01', label: '施工准备阶段', dirName: '01_施工准备阶段' },
  '02': { code: '02', label: '施工过程中', dirName: '02_施工过程中' },
  '03': { code: '03', label: '验收阶段', dirName: '03_验收阶段' },
} as const
export type ConstructionStageCode = keyof typeof CONSTRUCTION_STAGE

/** 采集形态字典 */
export const CAPTURE_MODE = {
  V: { code: 'V', label: '视频＋照片', short: '视频+照片' },
  P: { code: 'P', label: '仅照片', short: '仅照片' },
} as const
export type CaptureModeCode = keyof typeof CAPTURE_MODE

/** 前端展示附加标识字典（带前导下划线，与后端 AttachTag 经 adapter.ts 显式转换） */
export const ATTACH_TAG = {
  _QZ: { code: '_QZ', backendCode: 'QZ', label: '整改前', tagType: 'danger' as TagType },
  _GZ: { code: '_GZ', backendCode: 'GZ', label: '整改中', tagType: 'warning' as TagType },
  _HW: { code: '_HW', backendCode: 'HW', label: '整改完成', tagType: 'success' as TagType },
  _LZ: { code: '_LZ', backendCode: 'LZ', label: '论证', tagType: 'primary' as TagType },
  _YJ: { code: '_YJ', backendCode: 'YJ', label: '应急', tagType: 'warning' as TagType },
  _JC: { code: '_JC', backendCode: 'JC', label: '督查', tagType: 'primary' as TagType },
} as const
export type AttachTagCode = keyof typeof ATTACH_TAG
export type BackendAttachTag = (typeof ATTACH_TAG)[AttachTagCode]['backendCode']
export type BackendRectifyFlag = 'QZ' | 'GZ' | 'HW'

/** 介质类型字典（前后端同值 photo / video / paper，仍经 adapter.ts 显式映射） */
export const MEDIA_TYPE = {
  photo: { code: 'photo', label: '现场照片 (.JPG)' },
  video: { code: 'video', label: '现场视频 (.MP4)' },
  paper: { code: 'paper', label: '纸质单据翻拍 (.JPG)' },
} as const
export type MediaTypeCode = keyof typeof MEDIA_TYPE

/** 危大工程 11 类标准类别字典（仅 01~11，不设第 12 类） */
export const HAZARD_CATEGORIES = [
  { code: '01', book: 'A-1', name: '基坑工程', short: '基坑工程' },
  { code: '02', book: 'A-2', name: '模板工程及支撑体系', short: '模板支撑' },
  { code: '03', book: 'A-3', name: '起重吊装及起重机械安装拆卸工程', short: '起重吊装' },
  { code: '04', book: 'A-4', name: '脚手架工程', short: '脚手架' },
  { code: '05', book: 'A-5', name: '拆除工程', short: '拆除工程' },
  { code: '06', book: 'A-6', name: '暗挖工程', short: '暗挖工程' },
  { code: '07', book: 'A-7', name: '建筑幕墙安装工程', short: '建筑幕墙' },
  { code: '08', book: 'A-8', name: '钢结构、网架和索膜结构安装工程', short: '钢结构网架' },
  { code: '09', book: 'A-9', name: '人工挖孔桩工程', short: '人工挖孔桩' },
  { code: '10', book: 'A-10', name: '水下作业工程', short: '水下作业' },
  { code: '11', book: 'A-11', name: '装配式建筑混凝土预制构件安装工程', short: '装配式安装' },
] as const
export type HazardCategoryCode = (typeof HAZARD_CATEGORIES)[number]['code']

export const HAZARD_CATEGORY_MAP = Object.fromEntries(
  HAZARD_CATEGORIES.map(item => [item.code, item]),
) as Record<HazardCategoryCode, (typeof HAZARD_CATEGORIES)[number]>

/** 00_非清单影像三类固定子目录（严格对齐 backend NonListScene） */
export const NON_CATALOG_SUBDIRS = {
  emergency: {
    key: 'emergency',
    backendScene: '跨类别应急演练',
    label: '跨类别应急演练',
    attachTag: '_YJ' as AttachTagCode,
    backendAttachTag: 'YJ' as BackendAttachTag,
    szSpOnly: false,
  },
  inspection: {
    key: 'inspection',
    backendScene: '综合督查',
    label: '综合督查',
    attachTag: '_JC' as AttachTagCode,
    backendAttachTag: 'JC' as BackendAttachTag,
    szSpOnly: true,
  },
  accident: {
    key: 'accident',
    backendScene: '事故调查取证',
    label: '事故调查取证',
    attachTag: null,
    backendAttachTag: null,
    szSpOnly: true,
  },
} as const
export type NonCatalogSubdirKey = keyof typeof NON_CATALOG_SUBDIRS
export type BackendNonListScene = (typeof NON_CATALOG_SUBDIRS)[NonCatalogSubdirKey]['backendScene']

/** 移动端底部导航栏 */
export type MobileTabKey = 'home' | 'tasks' | 'review' | 'queue' | 'profile'

export const MOBILE_TAB_META: Record<MobileTabKey, { label: string, icon: string, url: string }> = {
  home: { label: '首页', icon: 'home', url: '/pages/home/index' },
  tasks: { label: '任务', icon: 'list', url: '/pages/tasks/index' },
  review: { label: '批注', icon: 'edit', url: '/pages/director-review/index' },
  queue: { label: '队列', icon: 'upload', url: '/pages/upload-queue/index' },
  profile: { label: '我的', icon: 'user', url: '/pages/profile/index' },
}

export function getStatusLabel(code: string): string {
  return Object.values(NODE_TASK_STATUS).find(s => s.code === code)?.label ?? code
}

export function getCategoryShort(code: string): string {
  return HAZARD_CATEGORY_MAP[code as HazardCategoryCode]?.short ?? code
}

export function getStageLabel(code: string): string {
  return CONSTRUCTION_STAGE[code as ConstructionStageCode]?.label ?? code
}
