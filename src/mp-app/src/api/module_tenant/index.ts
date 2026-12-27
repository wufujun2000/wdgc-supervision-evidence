import type {
  CaptureModeCode,
  ConstructionStageCode,
  HazardCategoryCode,
  NodeTaskStatusCode,
  ProjectRoleCode,
  ProjectStatusCode,
} from '@/constants/enums'
import { http } from '@/http'

const TENANT_BASE = '/tenant'

export interface ProjectOut {
  id: number
  tenant_id: number
  project_code: string
  name: string
  short_name: string | null
  status: ProjectStatusCode
  project_record_no: string | null
  region_province: string | null
  region_city: string | null
  region_district: string | null
  address: string | null
  owner_org_name: string | null
  general_contractor_name: string | null
  planned_start_date: string | null
  planned_completion_date: string | null
  actual_start_date: string | null
  actual_completion_date: string | null
  description: string | null
  director_mobile: string | null
}

export interface ProjectMemberOut {
  id: number
  tenant_id: number
  project_id: number
  member_id: number
  role_code: ProjectRoleCode
  status: number
  hazard_codes: HazardCategoryCode[]
  username: string | null
  name: string | null
}

export interface ProjectSelectableNodeItem {
  node_source: 'baseline' | 'ext'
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

export interface ProjectSelectableNodeCatalogOut {
  project_id: number
  baseline_version_id: number
  baseline_version_code: string
  actor_role: string
  items: ProjectSelectableNodeItem[]
}

export interface ProjectNodeOut {
  id: number
  uuid: string
  tenant_id: number
  project_id: number
  node_source: 'baseline' | 'ext'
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
  rectify_deadline: string | null
  submitted_by_user_id: number | null
  submitted_role: string | null
  submitted_at: string | null
  submit_note: string | null
  rectified_by_user_id: number | null
  rectified_role: string | null
  rectified_at: string | null
  rectify_note: string | null
  description: string | null
  lock_version: number
  created_id: number | null
  created_time: string
  updated_time: string
}

export interface ProjectNodeWorkbenchOut {
  total: number
  pending: number
  pending_rectify: number
  closed_normal: number
  closed_rectified: number
  closed: number
  completion_rate: number
}

export interface ProjectNodeCreateParams {
  node_source: 'baseline' | 'ext'
  standard_node_id: number | null
  tenant_node_ext_id: number | null
  site_part: string
  description?: string | null
}

export interface ProjectNodeSubmitParams {
  has_defect: boolean
  rectify_deadline?: string | null
  submit_note?: string | null
  expected_lock_version?: number | null
}

export interface ProjectNodeRectifyInfoUpdateParams {
  submit_note?: string | null
  rectify_deadline?: string | null
  expected_lock_version: number
}

export interface ProjectNodeRectifyCloseParams {
  rectify_note?: string | null
  expected_lock_version?: number | null
}

export interface ProjectNodeVoidOut {
  id: number
  project_id: number
  node_code: string
  site_part: string
  voided: boolean
}

export interface ProjectNodeReviewOut {
  id: number
  uuid: string
  tenant_id: number
  project_id: number
  project_node_id: number
  reviewer_user_id: number
  reviewer_role: string
  review_type: string
  content: string
  project_status_at_review: ProjectStatusCode
  created_time: string
}

export interface NodeCatalogQueryParams {
  category_code?: string
  stage_code?: string
  capture_mode?: string
  node_source?: 'baseline' | 'ext'
  keyword?: string
  only_selectable?: boolean
}

export interface ProjectNodesQueryParams {
  node_status?: NodeTaskStatusCode
  category_code?: HazardCategoryCode
}

/** 租户业务 API（项目、任命、节点目录、四态节点台账、隐患信息更新/销项与总监批注）。 */
export const TenantAPI = {
  listProjects() {
    return http.Get<ProjectOut[]>(`${TENANT_BASE}/projects/list`, { cacheFor: 0 })
  },

  getProject(projectId: number) {
    return http.Get<ProjectOut>(`${TENANT_BASE}/projects/${projectId}`, { cacheFor: 0 })
  },

  listProjectMembers(projectId: number, options?: { silent?: boolean }) {
    return http.Get<ProjectMemberOut[]>(`${TENANT_BASE}/projects/${projectId}/members`, {
      cacheFor: 0,
      ...(options?.silent ? { meta: { silent: true } } : {}),
    })
  },

  getNodeCatalog(projectId: number, params?: NodeCatalogQueryParams) {
    return http.Get<ProjectSelectableNodeCatalogOut>(`${TENANT_BASE}/projects/${projectId}/node-catalog`, {
      params,
      cacheFor: 0,
    })
  },

  listProjectNodes(projectId: number, params?: ProjectNodesQueryParams) {
    return http.Get<ProjectNodeOut[]>(`${TENANT_BASE}/projects/${projectId}/nodes`, {
      params,
      cacheFor: 0,
    })
  },

  getNodeWorkbench(projectId: number) {
    return http.Get<ProjectNodeWorkbenchOut>(`${TENANT_BASE}/projects/${projectId}/nodes/workbench`, {
      cacheFor: 0,
    })
  },

  createProjectNode(projectId: number, data: ProjectNodeCreateParams) {
    return http.Post<ProjectNodeOut>(`${TENANT_BASE}/projects/${projectId}/nodes`, data)
  },

  voidProjectNode(projectId: number, nodeId: number, reason?: string, expectedLockVersion?: number) {
    return http.Post<ProjectNodeVoidOut>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/void`, {
      reason: reason || null,
      expected_lock_version: expectedLockVersion ?? null,
    })
  },

  submitProjectNode(projectId: number, nodeId: number, data: ProjectNodeSubmitParams) {
    return http.Post<ProjectNodeOut>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/submit`, data)
  },

  updateRectifyInfo(projectId: number, nodeId: number, data: ProjectNodeRectifyInfoUpdateParams) {
    return http.Patch<ProjectNodeOut>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/rectify-info`, data)
  },

  rectifyCloseNode(projectId: number, nodeId: number, data: ProjectNodeRectifyCloseParams) {
    return http.Post<ProjectNodeOut>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/rectify-close`, data)
  },

  listNodeReviews(projectId: number, nodeId: number) {
    return http.Get<ProjectNodeReviewOut[]>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/reviews`, {
      cacheFor: 0,
    })
  },

  addNodeReview(projectId: number, nodeId: number, content: string) {
    return http.Post<ProjectNodeReviewOut>(`${TENANT_BASE}/projects/${projectId}/nodes/${nodeId}/reviews`, {
      content,
    })
  },
}
