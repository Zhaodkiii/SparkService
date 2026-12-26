import http from '../http';
import type { AdminUser, MenuNode } from '../../types';

export interface LoginResponse {
  access: string;
  refresh: string;
  user: AdminUser;
}

export interface AdminProduct {
  scope: string;
  name: string;
  capabilities: string[];
  clients: {id: string; name: string}[];
}

export interface ProfileResponse {
  products: AdminProduct[];
  user: AdminUser;
  roles: string[];
  identity_scopes: string[];
  permissions: string[];
  platform_permissions?: string[];
  menus: MenuNode[];
}

export function adminLogin(username: string, password: string, rememberMe = false) {
  return http.post<unknown, LoginResponse>('/api/admin/v1/auth/login/', {
    username,
    password,
    remember_me: rememberMe,
  });
}

export function fetchAdminProfile() {
  return http.get<unknown, ProfileResponse>('/api/admin/v1/auth/profile/');
}
