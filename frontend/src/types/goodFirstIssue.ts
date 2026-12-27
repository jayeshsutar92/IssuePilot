export type GoodFirstIssueCategory =
  | "Docs"
  | "Test"
  | "Small Bug"
  | "Config/Chore"
  | "UI"
  | "Unclassified";

export interface GoodFirstIssueItem {
  issue_number: number;
  title: string;
  url: string;
  labels: string[];
  category: GoodFirstIssueCategory;
  beginner_score: number;
  why_good_first_issue: string;
  watch_out_for: string | null;
  is_labeled_gfi: boolean;
}

export interface CuratedRepo {
  owner: string;
  name: string;
  description: string;
  language: string;
}

export interface GoodFirstIssueScanRequest {
  owner: string;
  name: string;
  max_issues?: number;
}
