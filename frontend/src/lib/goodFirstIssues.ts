import { apiFetch } from "@/lib/api";
import type {
  CuratedRepo,
  GoodFirstIssueItem,
  GoodFirstIssueScanRequest,
} from "@/types/goodFirstIssue";

const REPO_SEGMENT_REGEX = /^[A-Za-z0-9_.-]{1,100}$/;

function isValidRepoSegment(segment: string): boolean {
  return Boolean(
    segment &&
      segment !== "." &&
      segment !== ".." &&
      REPO_SEGMENT_REGEX.test(segment),
  );
}

export function parseRepoInput(
  rawInput: string,
): { owner: string; name: string } | null {
  const trimmed = rawInput.trim();
  if (!trimmed) {
    return null;
  }

  let candidate = trimmed;
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      if (
        parsed.hostname.toLowerCase() !== "github.com" &&
        parsed.hostname.toLowerCase() !== "www.github.com"
      ) {
        return null;
      }
      candidate = parsed.pathname.replace(/^\/+|\/+$/g, "");
    } catch {
      return null;
    }
  } else {
    candidate = candidate.replace(/^\/+|\/+$/g, "");
  }

  const parts = candidate.split("/").filter(Boolean);
  if (parts.length < 2) {
    return null;
  }

  const owner = parts[0].trim();
  const name = parts[1].replace(/\.git$/i, "").trim();

  if (!isValidRepoSegment(owner) || !isValidRepoSegment(name)) {
    return null;
  }

  return { owner, name };
}

export function sanitizeExternalUrl(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

async function readErrorMessage(
  response: Response,
  fallbackMessage: string,
): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
  } catch {
    // Ignore non-JSON error responses
  }
  return fallbackMessage;
}

export async function fetchCuratedStarterRepos(
  signal?: AbortSignal,
): Promise<CuratedRepo[]> {
  const response = await apiFetch("/api/good-first-issues/curated", { signal });
  if (!response.ok) {
    const message = await readErrorMessage(
      response,
      "Failed to load curated starter repositories.",
    );
    throw new Error(message);
  }
  return (await response.json()) as CuratedRepo[];
}

export async function scanGoodFirstIssues(
  payload: GoodFirstIssueScanRequest,
  signal?: AbortSignal,
): Promise<GoodFirstIssueItem[]> {
  const response = await apiFetch("/api/good-first-issues/scan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) {
    const message = await readErrorMessage(
      response,
      "Failed to scan repository for good first issues.",
    );
    throw new Error(message);
  }

  return (await response.json()) as GoodFirstIssueItem[];
}
