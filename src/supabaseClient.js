const NGROK_URL = 'https://unsuited-scraggly-resort.ngrok-free.dev';
const ES_LOCAL = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
const API_BASE = ES_LOCAL ? '' : NGROK_URL;

export const supabase = {
  rpc: async (fnName, params = {}) => {
    try {
      const response = await fetch(`${API_BASE}/api/rpc/${fnName}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'ngrok-skip-browser-warning': '1',
        },
        body: JSON.stringify(params),
      });

      const payload = await response.json();

      if (!response.ok) {
        return {
          data: null,
          error: { message: payload.detail || 'Error en el servidor local.' },
        };
      }

      return { data: payload, error: null };
    } catch {
      return {
        data: null,
        error: { message: 'La tómbola aún no está activa. Intenta en unos momentos.' },
      };
    }
  },
};