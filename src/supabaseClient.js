export const supabase = {
  rpc: async (fnName, params = {}) => {
    try {
      const response = await fetch(`/api/rpc/${fnName}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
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
        error: { message: 'Sin conexión con el servidor local de la tómbola.' },
      };
    }
  },
};