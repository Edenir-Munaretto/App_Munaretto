import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
  erroDaResposta: (dados, padrao) => dados?.detail || padrao,
}));

import Manutencao from './Manutencao';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const resposta = (json) => ({ ok: true, status: 200, json: async () => json });

const VEICULO = { id: 7, modelo: 'Fiat Strada', placa: 'ABC1234', docs_vencidos: 0, docs_proximos_vencimento: 0 };

const MANUTENCOES = [
  {
    id: 1, veiculo_id: 7, tipo: 'Troca de óleo', data_servico: '2026-12-01',
    oficina: 'Posto X', valor: 300, km_odometro: 1000, categoria: 'COMBUSTIVEL',
  },
  {
    id: 2, veiculo_id: 7, tipo: 'Troca de pneu', data_servico: '2026-12-02',
    oficina: 'Borracharia Y', valor: 200, km_odometro: 1100, categoria: 'BORRACHARIA',
  },
  {
    id: 3, veiculo_id: 7, tipo: 'Revisão do motor', data_servico: '2026-12-03',
    oficina: 'Oficina Z', valor: 500, km_odometro: 1200, categoria: 'MECANICA',
  },
  {
    id: 4, veiculo_id: 7, tipo: 'Lavagem simples', data_servico: '2026-12-04',
    oficina: 'Lava Jato', valor: 50, km_odometro: 1300, categoria: null,
  },
];

let container;
let raiz;

async function esperarTexto(texto) {
  for (let i = 0; i < 60 && !container.textContent.includes(texto); i += 1) {
    await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
  }
}

async function clicar(elemento) {
  await act(async () => {
    elemento.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
  });
  await act(async () => {});
}

async function definirSelect(select, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
  await act(async () => {
    setter.call(select, valor);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await act(async () => {});
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchMock.mockImplementation(async (url) => {
    const alvo = String(url);
    if (alvo.endsWith('/manutencao/veiculos')) return resposta([VEICULO]);
    if (alvo.endsWith('/manutencao/veiculos/7/manutencoes')) return resposta(MANUTENCOES);
    if (alvo.endsWith('/manutencao/veiculos/7/equipamentos')) return resposta([]);
    if (alvo.endsWith('/manutencao/veiculos/7/documentos')) return resposta([]);
    throw new Error(`Chamada inesperada: ${url}`);
  });
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
});

afterEach(() => {
  act(() => { raiz?.unmount(); });
  container?.remove();
  container = null;
  raiz = null;
});

describe('Manutencao - filtro por categoria', () => {
  it('filtra as manutenções do veículo por categoria (inclusive sem categoria)', async () => {
    await act(async () => { raiz.render(<Manutencao />); });
    await esperarTexto('Fiat Strada');

    const card = [...container.querySelectorAll('div.cursor-pointer')]
      .find((el) => el.textContent.includes('Fiat Strada') && el.textContent.includes('ABC1234'));
    expect(card).toBeTruthy();
    await clicar(card);
    await esperarTexto('Troca de óleo');

    expect(container.textContent).toContain('Troca de pneu');
    expect(container.textContent).toContain('Revisão do motor');
    expect(container.textContent).toContain('Lavagem simples');
    expect(container.textContent).toContain('4 registro(s)');

    const select = container.querySelector('select[aria-label="Filtrar manutenções por categoria"]');
    expect(select).toBeTruthy();
    expect([...select.options].map((o) => o.value)).toEqual([
      '',
      'MECANICA',
      'COMBUSTIVEL',
      'BORRACHARIA',
      'SEM_CATEGORIA',
    ]);

    await definirSelect(select, 'MECANICA');
    expect(container.textContent).toContain('Revisão do motor');
    expect(container.textContent).not.toContain('Troca de óleo');
    expect(container.textContent).not.toContain('Troca de pneu');
    expect(container.textContent).not.toContain('Lavagem simples');
    expect(container.textContent).toContain('1 registro(s)');

    await definirSelect(select, 'COMBUSTIVEL');
    expect(container.textContent).toContain('Troca de óleo');
    expect(container.textContent).not.toContain('Revisão do motor');

    await definirSelect(select, 'SEM_CATEGORIA');
    expect(container.textContent).toContain('Lavagem simples');
    expect(container.textContent).not.toContain('Troca de óleo');

    await clicar([...container.querySelectorAll('button')].find((b) => b.textContent.includes('Limpar filtros')));
    expect(container.textContent).toContain('Troca de óleo');
    expect(container.textContent).toContain('Troca de pneu');
    expect(container.textContent).toContain('Revisão do motor');
    expect(container.textContent).toContain('Lavagem simples');
    expect(container.textContent).toContain('4 registro(s)');
  });
});
