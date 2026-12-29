import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
  erroDaResposta: (dados, padrao) => dados?.detail || padrao,
}));

import ModalManutencao from './ModalManutencao';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const VEICULO = { id: 7, modelo: 'Fiat Strada', placa: 'ABC1234' };

let container;
let raiz;

async function montar(props) {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(
      <ModalManutencao
        veiculoFixo={VEICULO}
        onFechar={() => {}}
        onSalvo={() => {}}
        showToast={vi.fn()}
        {...props}
      />,
    );
  });
  await act(async () => {});
}

async function definirValor(input, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  await act(async () => {
    setter.call(input, valor);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {});
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchMock.mockResolvedValue({ ok: true, json: async () => ({ id: 1 }) });
});

afterEach(() => {
  act(() => { raiz?.unmount(); });
  container?.remove();
  container = null;
  raiz = null;
});

describe('ModalManutencao', () => {
  it('cria manutenção no veículo fixo sem enviar vínculo de Contas a Pagar', async () => {
    await montar({ tipoPadrao: 'Mecânica' });
    expect(container.textContent).toContain('Fiat Strada — ABC1234');
    expect(container.textContent).not.toContain('Selecione o veículo...');
    expect(container.querySelector('input[name="tipo"]')).toBeNull();
    expect(container.textContent).not.toContain('Tipo de serviço');
    expect(container.textContent).toContain('Fornecedor');

    await definirValor(container.querySelector('input[name="data_servico"]'), '2026-12-10');
    await act(async () => {
      container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    });
    await act(async () => {});

    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/manutencao/manutencoes') && options?.method === 'POST',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo.veiculo_id).toBe(7);
    expect(corpo.tipo).toBe('Mecânica');
    expect(corpo.conta_pagar_id).toBeUndefined();
  });

  it('edita manutenção existente sem reenviar conta_pagar_id (preserva vínculo no backend)', async () => {
    await montar({
      manutencao: {
        id: 9,
        veiculo_id: 7,
        tipo: 'Troca de pneus',
        descricao: '4 pneus',
        data_servico: '2026-11-01',
        oficina: 'Pneu Centro',
        valor: 1200,
        km_odometro: 45000,
        observacao: 'Garantia',
        conta_pagar_id: 55,
      },
    });
    expect(container.textContent).toContain('Editar Manutenção');
    expect(container.querySelector('input[name="valor"]').value).toMatch(/^R\$\s?1\.200,00$/);
    expect(container.querySelector('input[name="fornecedor"]').value).toBe('Pneu Centro');

    await act(async () => {
      container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    });
    await act(async () => {});

    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/manutencao/manutencoes/9') && options?.method === 'PUT',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo.conta_pagar_id).toBeUndefined();
    expect(corpo.tipo).toBe('Troca de pneus');
    expect(corpo.oficina).toBe('Pneu Centro');
  });
});
