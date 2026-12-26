import { shallowRef } from "vue";

export let sessionGeneration = 0;
const accessKey = "admin_access_token";
const refreshKey = "admin_refresh_token";
const accountKey = "admin_login_id";
let loginID = localStorage.getItem(accountKey);
export const currentAccess = shallowRef(localStorage.getItem(accessKey) ?? "");

// A different tab may have logged in as another employee before the storage
// event reaches this tab. Never refresh or retry a request under that account.
export function sameLogin() {
  return loginID === localStorage.getItem(accountKey);
}

export function refreshValue() {
  return sameLogin() ? localStorage.getItem(refreshKey) : null;
}

export function saveSession(access: string, refresh: string) {
  if (!sameLogin()) throw new Error("会话已变更");
  if (!loginID) {
    loginID = crypto.randomUUID();
    localStorage.setItem(accountKey, loginID);
  }
  localStorage.setItem(refreshKey, refresh);
  localStorage.setItem(accessKey, access);
  currentAccess.value = access;
}

export function clearSession() {
  sessionGeneration++;
  currentAccess.value = "";
  if (!sameLogin()) return;
  localStorage.removeItem(accessKey);
  localStorage.removeItem(refreshKey);
  localStorage.removeItem(accountKey);
  loginID = null;
}

export function syncSession() {
  if (!sameLogin()) {
    sessionGeneration++;
    currentAccess.value = "";
    return false;
  }
  currentAccess.value = localStorage.getItem(accessKey) ?? "";
  return true;
}
