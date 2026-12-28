const TOKEN_KEY = 'fitsaas_token';

const API_URL = (() => {
  // Em produção no Render, deriva a URL do backend a partir do hostname do
  // frontend (funciona mesmo com sufixo aleatório, ex.: -x05c).
  if (/fitsaas-frontend/.test(window.location.hostname)) {
    return `https://${window.location.hostname.replace('fitsaas-frontend', 'fitsaas-backend')}`;
  }
  return import.meta.env.VITE_API_URL || '';
})();

let token = localStorage.getItem(TOKEN_KEY) || '';
let handleExpired = () => {};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export const hasToken = () => Boolean(token);

export function setToken(value) {
  // Outra aba pode ter entrado com outra conta: só remove o próprio token.
  if (value) localStorage.setItem(TOKEN_KEY, value);
  else if (localStorage.getItem(TOKEN_KEY) === token) localStorage.removeItem(TOKEN_KEY);
  token = value;
}

export function onSessionExpired(callback) {
  handleExpired = callback;
}

export async function api(path, { method = 'GET', body } = {}) {
  const sentToken = token;
  let response;
  try {
    response = await fetch(`${API_URL}/api${path}`, {
      method,
      headers: {
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(sentToken ? { Authorization: `Bearer ${sentToken}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError('Servidor indisponivel. Tente novamente em instantes.', 0);
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && sentToken && sentToken === token) handleExpired();
    const detail = typeof data?.detail === 'string' ? data.detail : null;
    throw new ApiError(detail || `Erro do servidor (${response.status}).`, response.status);
  }
  return data;
}
