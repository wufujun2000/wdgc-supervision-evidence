import { request } from "@utils";

const API_PATH = "/platform/node-library";

export type DutyRoleValue = "SA" | "SP" | "SZ";
export type DutyRoleFilter = DutyRoleValue | "UNLABELED";

/** 平台标准节点库 API（仅 SUPERADMIN 与获授权 SYSADMIN）。全链路 snake_case。 */
export const NodeLibraryAPI = {
  listVersions() {
    return request<ApiResponse<BaselineVersionItem[]>>({
      url: `${API_PATH}/versions`,
      method: "get",
    });
  },

  createDraftVersion(body: BaselineVersionCreateForm) {
    return request<ApiResponse<BaselineVersionItem>>({
      url: `${API_PATH}/versions`,
      method: "post",
      data: body,
    });
  },

  cloneVersion(versionId: number, body: BaselineVersionCloneForm) {
    return request<ApiResponse<BaselineVersionItem>>({
      url: `${API_PATH}/versions/${versionId}/clone`,
      method: "post",
      data: body,
    });
  },

  publishVersion(versionId: number) {
    return request<ApiResponse<BaselineVersionItem>>({
      url: `${API_PATH}/versions/${versionId}/publish`,
      method: "post",
    });
  },

  listNodes(versionId: number, query?: StandardNodeListQuery) {
    return request<ApiResponse<StandardNodeItem[]>>({
      url: `${API_PATH}/versions/${versionId}/nodes`,
      method: "get",
      params: query,
    });
  },

  updateNodeDutyRole(versionId: number, nodeCode: string, minDutyRole: DutyRoleValue | null) {
    return request<ApiResponse<StandardNodeItem>>({
      url: `${API_PATH}/versions/${versionId}/nodes/${encodeURIComponent(nodeCode)}/duty-role`,
      method: "patch",
      data: { min_duty_role: minDutyRole },
    });
  },

  batchUpdateDutyRole(versionId: number, body: BatchUpdateDutyRoleForm) {
    return request<ApiResponse<BatchUpdateDutyRoleResult>>({
      url: `${API_PATH}/versions/${versionId}/nodes/batch-duty-role`,
      method: "post",
      data: body,
    });
  },
};

export default NodeLibraryAPI;

export interface BaselineVersionItem {
  id: number;
  version_code: string;
  name: string;
  /** 0:草稿 1:已发布 2:已归档 */
  status: number;
  source_basis?: string | null;
  remark?: string | null;
  node_count: number;
  v_count: number;
  p_count: number;
  published_time?: string | null;
  current_node_count: number;
  labeled_count: number;
  unlabeled_count: number;
}

export interface BaselineVersionCreateForm {
  version_code: string;
  name: string;
  source_basis?: string;
  remark?: string;
}

export interface BaselineVersionCloneForm {
  version_code: string;
  name: string;
  source_basis?: string;
  remark?: string;
}

export interface StandardNodeListQuery {
  category_code?: string;
  stage_code?: string;
  capture_mode?: "V" | "P";
  min_duty_role?: DutyRoleFilter;
  keyword?: string;
  include_disabled?: boolean;
}

export interface StandardNodeItem {
  id: number;
  version_id: number;
  node_code: string;
  volume: number;
  seq: number;
  category_code: string;
  stage_code: string;
  capture_mode: "V" | "P";
  min_duty_role?: DutyRoleValue | null;
  process_name: string;
  risk_desc?: string | null;
  supervision_duty?: string | null;
  capture_timing?: string | null;
  status: number;
}

export interface BatchUpdateDutyRoleForm {
  node_codes: string[];
  min_duty_role: DutyRoleValue | null;
}

export interface BatchUpdateDutyRoleResult {
  version_id: number;
  updated_count: number;
  min_duty_role?: DutyRoleValue | null;
  node_codes: string[];
}
