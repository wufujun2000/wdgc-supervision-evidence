import { request } from "@utils";

const API_PATH = "/platform/user-admin";

export interface PlatformUserReasonForm {
  reason: string;
  confirm: true;
}

export interface PlatformUserPasswordResetResult {
  user_id: number;
  username: string;
  new_password: string;
}

export interface PlatformUserStatusForm {
  status: 0 | 1;
  reason: string;
  confirm: true;
}

/** 平台域受控账号管理 API（仅 SUPERADMIN）。 */
export const PlatformUserAdminAPI = {
  resetPassword(userId: number, body: PlatformUserReasonForm) {
    return request<ApiResponse<PlatformUserPasswordResetResult>>({
      url: `${API_PATH}/${userId}/password-reset`,
      method: "post",
      data: body,
    });
  },

  unbindWx(userId: number, body: PlatformUserReasonForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/${userId}/wx-unbind`,
      method: "post",
      data: body,
    });
  },

  setStatus(userId: number, body: PlatformUserStatusForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/${userId}/status`,
      method: "post",
      data: body,
    });
  },
};

export default PlatformUserAdminAPI;
