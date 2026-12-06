import { getApiBaseUrl, PLATFORM_CONFIG } from "@/constants/oauth";

import * as Auth from "@/lib/auth";



export class ApiError extends Error {

  constructor(

    public status: number,

    message: string,

  ) {

    super(message);

    this.name = "ApiError";

  }

}



export interface FintechAccount {

  id: number;

  accountName: string;

  accountType: string;

  accountNumber: string;

  balance: string;

  currency: string;

  status: "active" | "frozen" | "closed";

}



export interface FintechCard {

  id: number;

  cardBrand: string;

  cardNumber: string;

  holderName: string;

  expiryDate: string;

  status: "active" | "blocked" | "expired";

}



export interface FintechTransaction {

  id: number;

  transactionType: "transfer" | "deposit" | "withdrawal" | "payment" | "recharge";

  amount: string;

  recipientName?: string | null;

  recipientAccount?: string | null;

  description?: string | null;

  status: "pending" | "completed" | "failed" | "cancelled";

  referenceNumber?: string | null;

  currency?: string;

  fee?: string | null;

  createdAt: string | null;

  updatedAt?: string | null;

}



type ApiCallOptions = {

  skipAuth?: boolean;

  noRetry?: boolean;

};



let refreshPromise: Promise<boolean> | null = null;



async function clearLocalAuthState(): Promise<void> {

  await Auth.removeSessionToken();

  await Auth.removeRefreshToken();

  await Auth.clearUserInfo();

}



async function refreshAccessToken(): Promise<boolean> {

  if (!refreshPromise) {

    refreshPromise = (async () => {

      const rt = await Auth.getRefreshToken();

      if (!rt) {

        return false;

      }

      try {

        const res = await apiCall<{ access_token: string; refresh_token?: string }>(

          PLATFORM_CONFIG.endpoints.auth.refresh,

          {

            method: "POST",

            headers: { Authorization: `Bearer ${rt}` },

          },

          { skipAuth: true, noRetry: true },

        );

        if (!res.access_token) {

          return false;

        }

        await Auth.setSessionToken(res.access_token);

        if (res.refresh_token) {

          await Auth.setRefreshToken(res.refresh_token);

        }

        return true;

      } catch {

        return false;

      } finally {

        refreshPromise = null;

      }

    })();

  }

  return refreshPromise;

}



export async function apiCall<T>(

  endpoint: string,

  options: RequestInit = {},

  callOpts: ApiCallOptions = {},

): Promise<T> {

  const headers: Record<string, string> = {

    "Content-Type": "application/json",

    ...((options.headers as Record<string, string>) || {}),

  };



  if (!callOpts.skipAuth && !headers["Authorization"]) {

    const sessionToken = await Auth.getSessionToken();

    if (sessionToken) {

      headers["Authorization"] = `Bearer ${sessionToken}`;

    }

  }



  const baseUrl = getApiBaseUrl();

  const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;

  const url = baseUrl ? `${baseUrl}${cleanEndpoint}` : cleanEndpoint;



  const response = await fetch(url, {

    ...options,

    headers,

    credentials: "include",

  });



  if (response.status === 401 && !callOpts.noRetry && !callOpts.skipAuth) {

    const refreshed = await refreshAccessToken();

    if (refreshed) {

      return apiCall<T>(endpoint, options, { ...callOpts, noRetry: true });

    }

    await clearLocalAuthState();

  }



  if (!response.ok) {

    const errorText = await response.text();

    let errorMessage = errorText;

    try {

      const errorJson = JSON.parse(errorText);

      errorMessage = errorJson.error || errorJson.message || errorJson.msg || errorText;

    } catch {

      // keep raw text

    }

    throw new ApiError(response.status, errorMessage || `API call failed: ${response.statusText}`);

  }



  const contentType = response.headers.get("content-type");

  if (contentType && contentType.includes("application/json")) {

    return (await response.json()) as T;

  }



  const text = await response.text();

  if (!text) {

    return {} as T;

  }

  try {

    return JSON.parse(text) as T;

  } catch {

    return {} as T;

  }

}



export async function loginWithPassword(

  email: string,

  password: string,

): Promise<{ access_token: string; refresh_token?: string; user?: any }> {

  const result = await apiCall<{ access_token: string; refresh_token?: string; user?: any }>(

    PLATFORM_CONFIG.endpoints.auth.login,

    {

      method: "POST",

      body: JSON.stringify({ email, password }),

    },

    { skipAuth: true, noRetry: true },

  );

  if (result.access_token) {

    await Auth.setSessionToken(result.access_token);

  }

  if (result.refresh_token) {

    await Auth.setRefreshToken(result.refresh_token);

  }

  if (result.user) {

    await Auth.setUserInfo(result.user);

  }

  return result;

}



export async function logout(): Promise<void> {

  const refreshToken = await Auth.getRefreshToken();

  const baseUrl = getApiBaseUrl();

  const url = baseUrl

    ? `${baseUrl}${PLATFORM_CONFIG.endpoints.auth.logout}`

    : PLATFORM_CONFIG.endpoints.auth.logout;



  const headers: Record<string, string> = {

    "Content-Type": "application/json",

  };

  if (refreshToken) {

    headers["Authorization"] = `Bearer ${refreshToken}`;

  }



  const response = await fetch(url, {

    method: "POST",

    headers,

    credentials: "include",

  });



  if (response.ok || response.status === 401) {

    await clearLocalAuthState();

    return;

  }



  const errorText = await response.text();

  let errorMessage = errorText;

  try {

    const errorJson = JSON.parse(errorText);

    errorMessage = errorJson.error || errorJson.message || errorJson.msg || errorText;

  } catch {

    // keep raw text

  }

  throw new ApiError(response.status, errorMessage || `Logout failed: ${response.statusText}`);

}



export async function getMe(): Promise<{

  id: number;

  openId: string;

  name: string | null;

  email: string | null;

  loginMethod: string | null;

  lastSignedIn: string;

} | null> {

  try {

    const result = await apiCall<{ user?: any; data?: any }>(PLATFORM_CONFIG.endpoints.auth.me);

    const u = result.user || result.data || result;

    if (!u || !u.id) return null;

    return {

      id: Number(u.id),

      openId: String(u.id),

      name: u.username || u.name || u.email || null,

      email: u.email || null,

      loginMethod: "jwt",

      lastSignedIn: new Date().toISOString(),

    };

  } catch (error) {

    if (error instanceof ApiError && error.status === 401) {

      return null;

    }

    throw error;

  }

}



export async function fetchAccounts(): Promise<FintechAccount[]> {

  const res = await apiCall<{ accounts?: FintechAccount[] }>(

    PLATFORM_CONFIG.endpoints.banking.accounts,

  );

  return res.accounts ?? [];

}



export async function fetchCards(): Promise<FintechCard[]> {

  const res = await apiCall<{ cards?: FintechCard[] }>(

    PLATFORM_CONFIG.endpoints.banking.cards,

  );

  return res.cards ?? [];

}



export async function fetchTransactions(limit = 50): Promise<FintechTransaction[]> {

  const res = await apiCall<{ transactions?: FintechTransaction[] }>(

    `${PLATFORM_CONFIG.endpoints.banking.transactions}?limit=${limit}`,

  );

  return res.transactions ?? [];

}



export async function createTransfer(payload: {

  accountId?: number;

  recipientName: string;

  recipientAccount: string;

  amount: string;

  description?: string;

}): Promise<FintechTransaction> {

  const res = await apiCall<{ transaction: FintechTransaction }>(

    PLATFORM_CONFIG.endpoints.banking.transfers,

    {

      method: "POST",

      body: JSON.stringify(payload),

    },

  );

  return res.transaction;

}



export async function signShieldDisclosure(payload: {

  agreement_id: number;

  signature: string;

  accepted_rules?: boolean;

}): Promise<Record<string, unknown>> {

  return apiCall<Record<string, unknown>>(PLATFORM_CONFIG.endpoints.shield.signDisclosure, {

    method: "POST",

    body: JSON.stringify({ accepted_rules: true, ...payload }),

  });

}



export async function fetchScopedProxySnapshot(

  lenderId: number,

  borrowerId: string,

): Promise<Record<string, unknown>> {

  return apiCall<Record<string, unknown>>(PLATFORM_CONFIG.endpoints.shield.scopedProxySnapshot, {

    method: "POST",

    body: JSON.stringify({ lender_id: lenderId, borrower_id: borrowerId }),

  });

}



export async function createPlaidLinkToken(): Promise<{ link_token: string }> {

  return apiCall<{ link_token: string }>(PLATFORM_CONFIG.endpoints.plaid.createLinkToken, {

    method: "POST",

  });

}



export async function exchangePlaidPublicToken(

  publicToken: string,

  metadata?: Record<string, unknown>,

): Promise<Record<string, unknown>> {

  return apiCall<Record<string, unknown>>(PLATFORM_CONFIG.endpoints.plaid.exchangePublicToken, {

    method: "POST",

    body: JSON.stringify({ public_token: publicToken, metadata }),

  });

}



export async function fetchAccountSnapshot(): Promise<Record<string, unknown>> {

  return apiCall<Record<string, unknown>>(PLATFORM_CONFIG.endpoints.banking.accountSnapshot);

}



export async function exchangeOAuthCode(

  code: string,

  state: string,

): Promise<{ sessionToken: string; user: any }> {

  const params = new URLSearchParams({ code, state });

  const result = await apiCall<{ app_session_id: string; user: any }>(

    `/api/oauth/mobile?${params.toString()}`,

  );

  return { sessionToken: result.app_session_id, user: result.user };

}



export async function establishSession(token: string): Promise<boolean> {

  await Auth.setSessionToken(token);

  return true;

}



export interface FintechBeneficiary {

  id: number;

  beneficiaryName: string;

  accountNumber: string;

  bankName: string;

  isFrequent?: boolean;

}



export interface FintechPreferences {

  theme: "light" | "dark" | "auto";

  language: string;

  notificationsEnabled: boolean;

  biometricEnabled: boolean;

  twoFactorEnabled: boolean;
  sessionTimeout?: number;
}



export async function fetchTransactionById(id: number): Promise<FintechTransaction> {

  const res = await apiCall<{ transaction: FintechTransaction }>(

    `${PLATFORM_CONFIG.endpoints.banking.transactions}/${id}`,

  );

  return res.transaction;

}



export async function fetchBeneficiaries(): Promise<FintechBeneficiary[]> {

  const res = await apiCall<{ beneficiaries?: FintechBeneficiary[] }>(

    PLATFORM_CONFIG.endpoints.banking.beneficiaries,

  );

  return res.beneficiaries ?? [];

}



export async function createBeneficiary(payload: {

  beneficiaryName: string;

  accountNumber: string;

  bankName: string;

}): Promise<FintechBeneficiary> {

  const res = await apiCall<{ beneficiary: FintechBeneficiary }>(

    PLATFORM_CONFIG.endpoints.banking.beneficiaries,

    {

      method: "POST",

      body: JSON.stringify(payload),

    },

  );

  return res.beneficiary;

}



export async function deleteBeneficiary(id: number): Promise<void> {

  await apiCall(`${PLATFORM_CONFIG.endpoints.banking.beneficiaries}/${id}`, { method: "DELETE" });

}



export async function fetchPreferences(): Promise<FintechPreferences> {

  const res = await apiCall<{ preferences: FintechPreferences }>(

    PLATFORM_CONFIG.endpoints.banking.preferences,

  );

  return res.preferences;

}

