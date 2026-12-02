import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
  erroDaResposta: (_data, padrao) => padrao,
}));

import Funcionarios from './Funcionarios';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let raiz;

function resposta(data) {
  return { ok: true, json: async () => data };
}

async function montar(usuarioAtual) {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(<Funcionarios usuarioAtual={usuarioAtual} />);
  });
  await act(async () => {});
}

async function abrirCadastro() {
  const botao = [...container.querySelectorAll('button')].find(
    (b) => b.textContent.includes('Cadastrar Funcionário')
  );
  expect(botao).toBeTruthy();
  await act(async () => {
    botao.click();
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchMock.mockImplementation((url) => {
    if (url.includes('/funcionarios/cargos')) {
      return Promise.resolve(resposta([{ id: 1, nome: 'Eletricista' }]));
    }
    if (url.includes('/funcionarios/stats')) {
      return Promise.resolve(resposta({ total: 0, ativos: 0, inativos: 0, desligados: 0 }));
    }
    return Promise.resolve(resposta([]));
  });
});

afterEach(() => {
  act(() => {
    raiz?.unmount();
  });
  container?.remove();
  container = null;
  raiz = null;
});

describe('Funcionarios - cargos', () => {
  it('usuário do módulo Funcionários vê a coluna e o campo de cargo', async () => {
    await montar({ permissoes: ['funcionarios'] });

    expect(container.textContent).toContain('Cargo');
    await abrirCadastro();

    const select = container.querySelector('select[name="cargo_id"]');
    expect(select).toBeTruthy();
    expect([...select.options].map((o) => o.textContent)).toContain('Eletricista');
  });

  it('carrega os cargos pela rota do módulo Funcionários, sem exigir SST', async () => {
    await montar({ permissoes: ['funcionarios'] });

    const urls = apiFetchMock.mock.calls.map(([url]) => url);
    expect(urls).toContain('http://api.test/funcionarios/cargos');
    expect(urls.some((url) => url.includes('/sst/cargos'))).toBe(false);
  });

  it('usuário apenas do SST continua vendo o cargo', async () => {
    await montar({ permissoes: ['sst'] });

    await abrirCadastro();
    expect(container.querySelector('select[name="cargo_id"]')).toBeTruthy();
  });
});
