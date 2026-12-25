// --- TYPE DEFINITIONS BASED ON OPENAPI SCHEMA ---

/**
 * Represents a single package search result, matching the PyPI format.
 */
interface SearchResult {
  name: string;
  version: string;
  package_exists: boolean;
  readme_cached: boolean; 
  package_cached: boolean;
  search_model?: string | null;
  readme_model?: string | null;
  package_model?: string | null;
  description?: string | null;
  summary?: string | null;
  author?: string | null;
  author_email?: string | null;
  maintainer?: string | null;
  maintainer_email?: string | null;
  home_page?: string | null;
  package_url?: string | null;
  release_url?: string | null;
  docs_url?: string | null;
  download_url?: string | null;
  bugtrack_url?: string | null;
  keywords?: string | null;
  license?: string | null;
  classifiers?: string[];
  platform?: string | null;
  requires_python?: string | null;
  project_urls?: { [key: string]: string };
}

interface SearchInfo {
  query: string;
  count: number;
  model_used?: string | null;
  models_tried?: string[];
  metadata_models_used?: string[];
}

/**
 * Represents the top-level response from the search API.
 */
interface SearchResponse {
  info: SearchInfo;
  results: SearchResult[];
}

/** A past search, from /search/history. Old ones do not know their model. */
interface SearchHistoryItem {
  query: string;
  count: number;
  created_at: string;
  model?: string | null;
}

/** A model to choose from. Prices are in dollars per million tokens. */
interface ModelInfo {
  id: string;
  name: string;
  context_length?: number | null;
  prompt_price?: number | null;
  completion_price?: number | null;
}

interface ModelsResponse {
  default: string;
  configured: string[];
  models: ModelInfo[];
  error?: string | null;
}

/**
 * Represents the response from the /availability endpoint.
 */
interface AvailabilityResponse {
  name: string;
  readme_cached: boolean;
  package_cached: boolean;
  readme_model?: string | null;
  package_model?: string | null;
  /** passed, failed or skipped */
  package_tests?: string | null;
}

/**
 * Input metadata to draft a README.
 */
interface ReadmeRequest {
  name: string;
  summary?: string | null;
  description?: string | null;
  license?: string | null;
  homepage?: string | null;
  documentation_url?: string | null;
  python_requires?: string | null;
}

/**
 * Payload to generate a package.
 */
interface PackageGenerateRequest {
  readme_markdown: string;
  metadata: object;
}

