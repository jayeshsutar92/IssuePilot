"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { ThemeToggle } from "../ThemeToggle";
import { useAuth } from "@/context/AuthContext";
import { GITHUB_LOGIN_URL, isTrustedGitHubAvatarUrl } from "@/lib/auth";
import {
  fetchCuratedStarterRepos,
  parseRepoInput,
  sanitizeExternalUrl,
  scanGoodFirstIssues,
} from "@/lib/goodFirstIssues";
import type {
  CuratedRepo,
  GoodFirstIssueCategory,
  GoodFirstIssueItem,
} from "@/types/goodFirstIssue";

function getScoreBadgeClasses(score: number): string {
  if (score >= 8) {
    return "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800/60";
  }
  if (score >= 5) {
    return "bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-950/40 dark:text-indigo-300 dark:border-indigo-800/60";
  }
  return "bg-slate-100 text-slate-700 border-slate-300 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700";
}

function getCategoryBadgeClasses(category: GoodFirstIssueCategory): string {
  switch (category) {
    case "Docs":
      return "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/40 dark:text-sky-300 dark:border-sky-800/60";
    case "Test":
      return "bg-teal-50 text-teal-700 border-teal-200 dark:bg-teal-950/40 dark:text-teal-300 dark:border-teal-800/60";
    case "Small Bug":
      return "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800/60";
    case "Config/Chore":
      return "bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-950/40 dark:text-purple-300 dark:border-purple-800/60";
    case "UI":
      return "bg-pink-50 text-pink-700 border-pink-200 dark:bg-pink-950/40 dark:text-pink-300 dark:border-pink-800/60";
    default:
      return "bg-slate-100 text-slate-700 border-slate-300 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700";
  }
}

export default function ExplorePage() {
  const router = useRouter();
  const { user, isLoading: isAuthLoading, isAuthenticated, logout } = useAuth();

  const [repoInput, setRepoInput] = useState("");
  const [curatedRepos, setCuratedRepos] = useState<CuratedRepo[]>([]);
  const [curatedError, setCuratedError] = useState("");
  const [isLoadingCurated, setIsLoadingCurated] = useState(false);

  const [issues, setIssues] = useState<GoodFirstIssueItem[]>([]);
  const [scannedRepo, setScannedRepo] = useState<{
    owner: string;
    name: string;
  } | null>(null);
  const [isScanning, setIsScanning] = useState(false);
  const [scanError, setScanError] = useState("");

  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) {
      return;
    }

    let cancelled = false;
    const controller = new AbortController();

    const loadCurated = async () => {
      setIsLoadingCurated(true);
      setCuratedError("");
      try {
        const data = await fetchCuratedStarterRepos(controller.signal);
        if (!cancelled) {
          setCuratedRepos(data);
        }
      } catch (err) {
        if (!(err instanceof DOMException && err.name === "AbortError") && !cancelled) {
          setCuratedError(
            err instanceof Error
              ? err.message
              : "Failed to load curated starter repositories.",
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingCurated(false);
        }
      }
    };

    void loadCurated();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [isAuthLoading, isAuthenticated]);

  const runScan = async (owner: string, name: string) => {
    if (isScanning) {
      return;
    }
    setIsScanning(true);
    setScanError("");
    setScannedRepo({ owner, name });

    try {
      const results = await scanGoodFirstIssues({ owner, name, max_issues: 30 });
      setIssues(results);
    } catch (err) {
      setIssues([]);
      setScanError(
        err instanceof Error
          ? err.message
          : "Failed to scan repository for good first issues.",
      );
    } finally {
      setIsScanning(false);
    }
  };

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = parseRepoInput(repoInput);
    if (!parsed) {
      setScanError(
        "Enter a valid repository as owner/repo or https://github.com/owner/repo.",
      );
      return;
    }
    await runScan(parsed.owner, parsed.name);
  };

  const handleCuratedClick = async (repo: CuratedRepo) => {
    setRepoInput(`${repo.owner}/${repo.name}`);
    await runScan(repo.owner, repo.name);
  };

  const handleLogout = async () => {
    await logout();
    setRepoInput("");
    setCuratedRepos([]);
    setCuratedError("");
    setIssues([]);
    setScannedRepo(null);
    setScanError("");
    router.push("/");
  };

  if (isAuthLoading) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-[#0B0C10] text-slate-900 dark:text-zinc-100 flex items-center justify-center p-6">
        <div className="flex items-center space-x-3 text-sm font-medium text-slate-600 dark:text-zinc-400">
          <svg
            className="animate-spin h-5 w-5 text-indigo-600 dark:text-indigo-400"
            fill="none"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <circle
              className="opacity-25"
              cx="12"
              cy="12"
              r="10"
              stroke="currentColor"
              strokeWidth="4"
            />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
            />
          </svg>
          <span>Checking GitHub session...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated || !user) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-[#0B0C10] text-slate-900 dark:text-zinc-100 flex flex-col items-center justify-center p-6 relative">
        <div className="absolute top-6 right-6">
          <ThemeToggle />
        </div>
        <div className="max-w-md w-full bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800/80 rounded-2xl p-8 shadow-xl text-center space-y-6">
          <div className="flex items-center justify-center space-x-3">
            <svg
              className="w-8 h-8 text-indigo-600 dark:text-indigo-400"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 21a9.004 9.004 0 008.716-6.747M12 21a9.004 9.004 0 01-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 017.843 4.582M12 3a8.997 8.997 0 00-7.843 4.582m15.686 0A11.953 11.953 0 0112 10.5c-2.905 0-5.54-1.037-7.614-2.766"
              />
            </svg>
            <span className="font-extrabold text-xl tracking-tight bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 bg-clip-text text-transparent">
              IssuePilot
            </span>
          </div>
          <div className="space-y-2">
            <h1 className="text-xl font-bold text-slate-900 dark:text-white">
              Sign in to explore good first issues
            </h1>
            <p className="text-xs text-slate-500 dark:text-zinc-400 leading-relaxed">
              Authenticate with your GitHub account to scan open-source repositories and discover beginner-friendly issues scored by AI.
            </p>
          </div>
          <a
            href={GITHUB_LOGIN_URL}
            className="w-full py-3 px-4 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 text-white font-bold text-sm hover:from-indigo-500 hover:to-purple-500 transition-all shadow-lg shadow-indigo-500/20 inline-flex items-center justify-center space-x-2.5"
          >
            <svg
              className="w-5 h-5"
              viewBox="0 0 24 24"
              fill="currentColor"
              aria-hidden="true"
            >
              <path
                fillRule="evenodd"
                clipRule="evenodd"
                d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z"
              />
            </svg>
            <span>Sign in with GitHub</span>
          </a>
          <div>
            <Link
              href="/"
              className="text-xs font-medium text-slate-500 hover:text-slate-800 dark:text-zinc-400 dark:hover:text-zinc-200 transition-colors"
            >
              Back to home
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-[#0B0C10] text-slate-900 dark:text-zinc-100 font-sans">
      <header className="h-16 border-b border-slate-200 dark:border-zinc-800/60 flex justify-between items-center px-6 md:px-8 bg-white/80 dark:bg-[#0B0C10]/80 backdrop-blur sticky top-0 z-10">
        <div className="flex items-center space-x-6">
          <Link href="/" className="flex items-center space-x-2.5">
            <svg
              className="w-7 h-7 text-indigo-600 dark:text-indigo-400"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 21a9.004 9.004 0 008.716-6.747M12 21a9.004 9.004 0 01-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 017.843 4.582M12 3a8.997 8.997 0 00-7.843 4.582m15.686 0A11.953 11.953 0 0112 10.5c-2.905 0-5.54-1.037-7.614-2.766"
              />
            </svg>
            <span className="font-extrabold text-lg tracking-tight bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 bg-clip-text text-transparent">
              IssuePilot
            </span>
          </Link>
          <nav aria-label="Primary navigation" className="flex items-center space-x-2">
            <Link
              href="/dashboard"
              className="px-3 py-1.5 rounded-lg text-sm font-medium text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800/60 hover:text-slate-900 dark:hover:text-zinc-100 transition-colors"
            >
              Dashboard
            </Link>
            <Link
              href="/explore"
              aria-current="page"
              className="px-3 py-1.5 rounded-lg text-sm font-semibold bg-indigo-50 text-indigo-700 dark:bg-indigo-950/50 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800/60"
            >
              Explore GFI
            </Link>
          </nav>
        </div>

        <div className="flex items-center space-x-3 text-xs text-slate-500 dark:text-zinc-500">
          <ThemeToggle />
          <div className="flex items-center space-x-2 pl-3 border-l border-slate-200 dark:border-zinc-800">
            {isTrustedGitHubAvatarUrl(user.avatar_url) ? (
              <Image
                src={user.avatar_url}
                alt={`${user.username} avatar`}
                width={24}
                height={24}
                unoptimized
                className="w-6 h-6 rounded-full object-cover border border-slate-300 dark:border-zinc-700"
              />
            ) : (
              <span className="w-6 h-6 rounded-full bg-indigo-600 text-white text-[11px] font-bold flex items-center justify-center uppercase">
                {user.username.slice(0, 1)}
              </span>
            )}
            <span className="hidden sm:inline text-slate-700 dark:text-zinc-200 font-semibold max-w-[120px] truncate">
              {user.username}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="ml-1 px-2.5 py-1 rounded-lg bg-slate-200/80 dark:bg-zinc-800 hover:bg-slate-300 dark:hover:bg-zinc-700 text-slate-700 dark:text-zinc-300 font-semibold transition-colors"
            >
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8 space-y-10">
        {/* Hero / Scanner Section */}
        <section className="rounded-2xl bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800 p-6 md:p-8 shadow-sm space-y-6">
          <div className="space-y-2 max-w-2xl">
            <h1 className="text-2xl md:text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
              Good First Issue Finder
            </h1>
            <p className="text-sm text-slate-600 dark:text-zinc-400">
              Scan any public or accessible GitHub repository to surface beginner-friendly open issues ranked by complexity, scope clarity, and starter readiness.
            </p>
          </div>

          <form onSubmit={handleFormSubmit} className="flex flex-col sm:flex-row gap-3">
            <label htmlFor="gfi-repo-input" className="sr-only">
              GitHub repository owner/name or URL
            </label>
            <input
              id="gfi-repo-input"
              type="text"
              value={repoInput}
              onChange={(e) => setRepoInput(e.target.value)}
              placeholder="e.g. tiangolo/fastapi or https://github.com/tiangolo/fastapi"
              disabled={isScanning}
              className="flex-1 px-4 py-3 rounded-xl bg-slate-50 dark:bg-[#0B0C10] border border-slate-300 dark:border-zinc-700 text-sm text-slate-900 dark:text-zinc-100 placeholder:text-slate-400 dark:placeholder:text-zinc-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={isScanning}
              className="px-6 py-3 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 text-white font-semibold text-sm hover:from-indigo-500 hover:to-purple-500 transition-all shadow-md shadow-indigo-500/20 disabled:opacity-60 disabled:cursor-not-allowed inline-flex items-center justify-center space-x-2 shrink-0"
            >
              {isScanning ? (
                <>
                  <svg
                    className="animate-spin h-4 w-4 text-white"
                    fill="none"
                    viewBox="0 0 24 24"
                    aria-hidden="true"
                  >
                    <circle
                      className="opacity-25"
                      cx="12"
                      cy="12"
                      r="10"
                      stroke="currentColor"
                      strokeWidth="4"
                    />
                    <path
                      className="opacity-75"
                      fill="currentColor"
                      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
                    />
                  </svg>
                  <span>Scanning...</span>
                </>
              ) : (
                <span>Scan for Good First Issues</span>
              )}
            </button>
          </form>

          {scanError && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50 dark:bg-red-950/30 px-4 py-3 text-sm text-red-700 dark:text-red-300"
            >
              {scanError}
            </div>
          )}
        </section>

        {/* Curated Starter Repositories */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Curated Starter Repositories
            </h2>
            <span className="text-xs text-slate-500 dark:text-zinc-400">
              Click a repository to scan immediately
            </span>
          </div>

          {curatedError && (
            <div className="rounded-xl border border-amber-200 dark:border-amber-900/60 bg-amber-50 dark:bg-amber-950/30 px-4 py-3 text-sm text-amber-800 dark:text-amber-300">
              {curatedError}
            </div>
          )}

          {isLoadingCurated ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {[1, 2, 3].map((idx) => (
                <div
                  key={idx}
                  className="h-28 rounded-2xl bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800 animate-pulse"
                />
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {curatedRepos.map((repo) => {
                const isSelected =
                  scannedRepo?.owner.toLowerCase() === repo.owner.toLowerCase() &&
                  scannedRepo?.name.toLowerCase() === repo.name.toLowerCase();
                return (
                  <button
                    key={`${repo.owner}/${repo.name}`}
                    type="button"
                    disabled={isScanning}
                    onClick={() => handleCuratedClick(repo)}
                    className={`text-left rounded-2xl p-5 border transition-all disabled:opacity-60 disabled:cursor-not-allowed ${
                      isSelected
                        ? "bg-indigo-50/70 dark:bg-indigo-950/30 border-indigo-400 dark:border-indigo-500/70 shadow-sm"
                        : "bg-white dark:bg-[#12131C] border-slate-200 dark:border-zinc-800 hover:border-indigo-300 dark:hover:border-indigo-700 hover:shadow-sm"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="font-mono text-sm font-bold text-slate-900 dark:text-white truncate">
                        {repo.owner}/{repo.name}
                      </span>
                      <span className="px-2 py-0.5 rounded-md text-[11px] font-semibold bg-slate-100 dark:bg-zinc-800 text-slate-700 dark:text-zinc-300 shrink-0">
                        {repo.language}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 dark:text-zinc-400 line-clamp-2 leading-relaxed">
                      {repo.description}
                    </p>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        {/* Ranked Results List */}
        {scannedRepo && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                Starter Issues for{" "}
                <span className="font-mono text-indigo-600 dark:text-indigo-400">
                  {scannedRepo.owner}/{scannedRepo.name}
                </span>
              </h2>
              {!isScanning && (
                <span className="text-xs font-medium text-slate-500 dark:text-zinc-400">
                  {issues.length} {issues.length === 1 ? "issue" : "issues"} found
                </span>
              )}
            </div>

            {isScanning ? (
              <div className="rounded-2xl bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800 p-10 text-center space-y-3">
                <svg
                  className="animate-spin h-6 w-6 text-indigo-600 dark:text-indigo-400 mx-auto"
                  fill="none"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <circle
                    className="opacity-25"
                    cx="12"
                    cy="12"
                    r="10"
                    stroke="currentColor"
                    strokeWidth="4"
                  />
                  <path
                    className="opacity-75"
                    fill="currentColor"
                    d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
                  />
                </svg>
                <p className="text-sm text-slate-600 dark:text-zinc-400">
                  Fetching open issues and scoring beginner suitability...
                </p>
              </div>
            ) : issues.length === 0 && !scanError ? (
              <div className="rounded-2xl bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800 p-8 text-center">
                <p className="text-sm text-slate-600 dark:text-zinc-400">
                  No qualifying beginner-friendly open issues were found in the recent window for this repository.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {issues.map((item) => {
                  const safeUrl = sanitizeExternalUrl(item.url);
                  return (
                    <article
                      key={item.issue_number}
                      className="rounded-2xl bg-white dark:bg-[#12131C] border border-slate-200 dark:border-zinc-800 p-6 shadow-sm space-y-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="space-y-2 min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${getScoreBadgeClasses(
                                item.beginner_score,
                              )}`}
                            >
                              Score {item.beginner_score}/10
                            </span>
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${getCategoryBadgeClasses(
                                item.category,
                              )}`}
                            >
                              {item.category}
                            </span>
                            {item.is_labeled_gfi ? (
                              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800/60">
                                Labeled GFI
                              </span>
                            ) : (
                              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-violet-50 text-violet-700 border border-violet-200 dark:bg-violet-950/40 dark:text-violet-300 dark:border-violet-800/60">
                                Unlabeled Discovery
                              </span>
                            )}
                          </div>

                          <h3 className="text-base md:text-lg font-bold text-slate-900 dark:text-white break-words">
                            <span className="font-mono text-slate-500 dark:text-zinc-400 mr-2">
                              #{item.issue_number}
                            </span>
                            {item.title}
                          </h3>
                        </div>

                        {safeUrl && (
                          <a
                            href={safeUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-3.5 py-2 rounded-xl bg-slate-100 dark:bg-zinc-800 hover:bg-slate-200 dark:hover:bg-zinc-700 text-xs font-semibold text-slate-800 dark:text-zinc-100 transition-colors inline-flex items-center space-x-1.5 shrink-0"
                          >
                            <span>Open on GitHub</span>
                            <svg
                              className="w-3.5 h-3.5"
                              fill="none"
                              viewBox="0 0 24 24"
                              stroke="currentColor"
                              strokeWidth="2"
                              aria-hidden="true"
                            >
                              <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                d="M13.5 6H5.25A2.25 2.25 0 003 8.25v10.5A2.25 2.25 0 005.25 21h10.5A2.25 2.25 0 0018 18.75V10.5m-10.5 6L21 3m0 0h-5.25M21 3v5.25"
                              />
                            </svg>
                          </a>
                        )}
                      </div>

                      <p className="text-sm text-slate-700 dark:text-zinc-300 leading-relaxed">
                        {item.why_good_first_issue}
                      </p>

                      {item.watch_out_for && (
                        <div className="rounded-xl border border-amber-200 dark:border-amber-900/50 bg-amber-50/70 dark:bg-amber-950/20 px-4 py-2.5 text-xs text-amber-900 dark:text-amber-300">
                          <span className="font-semibold">Watch out for: </span>
                          {item.watch_out_for}
                        </div>
                      )}

                      {item.labels.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {item.labels.map((label) => (
                            <span
                              key={label}
                              className="px-2 py-0.5 rounded-md text-[11px] font-mono bg-slate-100 dark:bg-zinc-800/80 text-slate-600 dark:text-zinc-400 border border-slate-200 dark:border-zinc-700/70"
                            >
                              {label}
                            </span>
                          ))}
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
