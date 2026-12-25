import { API_BASE_URL, apiFetch } from "./api";

export const GITHUB_LOGIN_URL = `${API_BASE_URL}/api/auth/github/login`;

export interface User {
  id: string;
  username: string;
  avatar_url: string | null;
}

export async function fetchCurrentUser(signal?: AbortSignal): Promise<User | null> {
  const res = await apiFetch("/api/auth/me", { signal });
  if (res.status === 401 || !res.ok) {
    return null;
  }
  const data: User = await res.json();
  return data;
}

export async function logoutSession(): Promise<void> {
  await apiFetch("/api/auth/logout", { method: "POST" });
}
