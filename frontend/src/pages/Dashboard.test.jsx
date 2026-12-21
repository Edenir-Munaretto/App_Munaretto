import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
}));

import Dashboard from './Dashboard';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let raiz;

function respostaResumo(extras = {}) {
  return {
    ok: true,
    json: async () => ({
      funcionarios: { total: 10, ativos: 7 },
      ferias: { ativas: 2 },
      asos: { 'Vencido': 1, 'Próximo ao Vencimento': 3 },
      cursos: { 'Vigente': 4, 'Próximo ao Vencimento': 2, 'Vencido': 1 },
      ...extras,
    }),
  };
}

async function montar(componente) {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(componente);
  });
  await act(async () => {});
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

afterEach(() => {
  act(() => {
    raiz?.unmount();
  });
  container?.remove();
  container = null;
  raiz = null;
});

describe('Dashboard', () => {
  it('exibe as estatísticas do resumo', async () => {
    apiFetchMock.mockResolvedValue(respostaResumo());
    await montar(<Dashboard />);

    const valores = [...container.querySelectorAll('h3')].map((el) => el.textContent);
    expect(valores).toEqual(['7', '2', '4']);
    expect(container.textContent).toContain('Cursos e Treinamentos');
  });

  it('não exibe a seção de notificações e prazos de férias', async () => {
    apiFetchMock.mockResolvedValue(
      respostaResumo({
        alertas_ferias: [
          {
            nome: 'Maria',
            data_limite: '01/12/2026',
            dias_restantes: 15,
            gravidade: 'warning',
            mensagem: 'Faltam 15 dias para o limite de gozo de Maria (01/12/2026).',
          },
        ],
      })
    );
    await montar(<Dashboard />);

    expect(container.textContent).not.toContain('Notificações e Prazos de Férias');
    expect(container.textContent).not.toContain('Maria');
  });
});
