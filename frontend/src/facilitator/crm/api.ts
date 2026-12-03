import { API_BASE_URL } from '@/config';
import { ApiError, createFacilitatorClient } from '@/facilitator/sdk';

type Listener = () => void;
const unauthenticatedListeners = new Set<Listener>();

/**
 * Facilitator API base. The Facilitator backend is a CRM add-on (routes under /facilitator/api/v1 on the CRM
 * backend), reached through the CRM's own same-origin proxy (/api/backend/...), which forwards the CRM session
 * token and adds the company-host signature. Requests become /api/backend/facilitator/api/v1/...
 */
export const FACILITATOR_API_URL = `${API_BASE_URL}/facilitator`;

/** Single Facilitator API client for the CRM pages (the CRM session token is applied by the AuthProvider). */
export const api = createFacilitatorClient({
  baseUrl: FACILITATOR_API_URL,
  onUnauthenticated: () => unauthenticatedListeners.forEach((l) => l()),
});

export function onUnauthenticated(listener: Listener) {
  unauthenticatedListeners.add(listener);
  return () => {
    unauthenticatedListeners.delete(listener);
  };
}

export { ApiError };

/** Human-readable message for any thrown error. */
export function errorMessage(error: unknown, fallback = 'Something went wrong'): string {
  if (error instanceof ApiError) {
    if (error.code === 'VALIDATION_FAILED' && Array.isArray(error.details) && error.details.length) {
      const first = error.details[0] as { path?: string; message?: string };
      return first.path ? `${first.path}: ${first.message}` : (first.message ?? error.message);
    }
    return error.message;
  }
  if (error instanceof Error) return error.message;
  return fallback;
}
