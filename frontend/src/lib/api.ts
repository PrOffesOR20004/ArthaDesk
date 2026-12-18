export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export type ApiErrorCategory =
  | "BACKEND_UNREACHABLE"
  | "DATABASE_UNAVAILABLE"
  | "CREDENTIALS_MISSING"
  | "DAILY_APPROVAL_REQUIRED"
  | "INVALID_OR_EXPIRED_TOKEN"
  | "MISSING_ENTITLEMENT"
  | "RATE_LIMITED"
  | "GROWW_API_REJECTED"
  | "PROVIDER_OUTAGE"
  | "BACKEND_ERROR"
  | "CLIENT_ERROR";

export class ApiClientError extends Error {
  status: number | null;
  url: string;
  category: ApiErrorCategory;
  code: string | null;

  constructor(opts: {
    message: string;
    status: number | null;
    url: string;
    category: ApiErrorCategory;
    code?: string | null;
  }) {
    super(opts.message);
    this.name = "ApiClientError";
    this.status = opts.status;
    this.url = opts.url;
    this.category = opts.category;
    this.code = opts.code ?? null;
  }
}

function inferCategoryFromStatus(status: number): ApiErrorCategory {
  if (status === 401) return "INVALID_OR_EXPIRED_TOKEN";
  if (status === 403) return "MISSING_ENTITLEMENT";
  if (status === 429) return "RATE_LIMITED";
  if (status === 503) return "DATABASE_UNAVAILABLE";
  if (status === 502 || status === 504) return "PROVIDER_OUTAGE";
  if (status >= 500) return "BACKEND_ERROR";
  return "GROWW_API_REJECTED";
}

export function formatErrorCategory(category: string | null | undefined): string {
  const map: Record<string, string> = {
    BACKEND_UNREACHABLE: "Backend Unreachable",
    DATABASE_UNAVAILABLE: "Database Unavailable",
    CREDENTIALS_MISSING: "Credentials Missing",
    DAILY_APPROVAL_REQUIRED: "Groww Daily Approval Required",
    INVALID_OR_EXPIRED_TOKEN: "Invalid / Expired Token",
    MISSING_ENTITLEMENT: "Missing Plan Entitlement",
    RATE_LIMITED: "Rate Limited (429)",
    GROWW_API_REJECTED: "Groww API Rejected",
    PROVIDER_OUTAGE: "Groww Provider Outage",
    BACKEND_ERROR: "Backend Error",
    CLIENT_ERROR: "Request Error",
  };
  return (category && map[category]) || category || "Error";
}

export async function apiFetch<T = any>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const url = `${API_BASE}${path}`;
  let res: Response;
  try {
    res = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options?.headers || {}),
      },
      cache: "no-store",
    });
  } catch (err: any) {
    const origin = typeof window !== "undefined" ? window.location.origin : "browser";
    const rawMsg = err?.message || "Network error";
    throw new ApiClientError({
      message: `Cannot reach ArthaDesk FastAPI backend at ${url} (${rawMsg}). Check that FastAPI is running on ${API_BASE}, PostgreSQL is up, and CORS permits ${origin}.`,
      status: null,
      url,
      category: "BACKEND_UNREACHABLE",
      code: "BACKEND_UNREACHABLE",
    });
  }

  if (!res.ok) {
    let msg = `API error ${res.status} on ${path}`;
    let code: string | null = null;
    let category: ApiErrorCategory = inferCategoryFromStatus(res.status);
    try {
      const body = await res.json();
      msg = body.detail || body.message || msg;
      code = body.error_code || body.code || null;
      if (body.error_category) {
        category = body.error_category as ApiErrorCategory;
      }
    } catch {
      // keep fallback HTTP status message when response body is non-JSON
    }
    throw new ApiClientError({
      message: msg,
      status: res.status,
      url,
      category,
      code,
    });
  }
  return res.json();
}

export function formatINR(val: number | string | null | undefined): string {
  if (val === null || val === undefined || val === "") return "—";
  const num = typeof val === "string" ? parseFloat(val) : val;
  if (Number.isNaN(num)) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatNum(val: number | string | null | undefined, digits = 2): string {
  if (val === null || val === undefined || val === "") return "—";
  const num = typeof val === "string" ? parseFloat(val) : val;
  if (Number.isNaN(num)) return "—";
  return num.toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${val >= 0 ? "+" : ""}${val.toFixed(2)}%`;
}

export function formatIST(iso: string | null | undefined): string {
  if (!iso) return "Never";
  try {
    return (
      new Date(iso).toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }) + " IST"
    );
  } catch {
    return iso;
  }
}
