import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
  erroDaResposta: (dados, padrao) => dados?.detail || padrao,
}));

vi.mock('../utils/abrirPdf', () => ({
  abrirPdfAutenticado: vi.fn(),
  baixarArquivoAutenticado: vi.fn(),
}));

import ContasPagar from './ContasPagar';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const TITULO = {
  id: 1,
  codigo: 'CP-2026-0001',
  fornecedor_id: 1,
  fornecedor_nome: 'Fornecedor Alfa',
  cnpj: '12.345.678/0001-90',
  tipo_documento: 'Nota Fiscal',
  numero_nf: '1234',
  data_emissao: '2026-10-01',
  descricao: 'Material elétrico',
  categoria: 'Material',
  valor_total: 300,
  desconto: 0,
  data_vencimento: '2026-10-20',
  ativo: true,
  status: 'Parcial',
  em_atraso: false,
  tem_baixas: true,
  saldo: 200,
  quantidade_parcelas: 2,
  parcelas: [
    {
      id: 11,
      conta_id: 1,
      numero: 1,
      data_vencimento: '2026-10-10',
      valor: 150,
      valor_pago: 100,
      desconto_baixas: 0,
      saldo: 50,
      situacao: 'Vencida',
      dias_atraso: 5,
      baixas: [
        {
          id: 21,
          parcela_id: 11,
          data_pagamento: '2026-10-05',
          valor_pago: 100,
          juros: 0,
          multa: 0,
          desconto: 0,
          forma_pagamento: 'pix',
          comprovante_id: 31,
        },
      ],
    },
    {
      id: 12,
      conta_id: 1,
      numero: 2,
      data_vencimento: '2026-11-10',
      valor: 150,
      valor_pago: 0,
      desconto_baixas: 0,
      saldo: 150,
      situacao: 'Aberta',
      dias_atraso: 0,
      baixas: [],
    },
  ],
};

let container;
let raiz;

async function montar() {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(<ContasPagar />);
  });
  await act(async () => {});
}

async function clicar(elemento) {
  await act(async () => {
    elemento.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
  });
  await act(async () => {});
}

function botaoPorTexto(texto) {
  return [...container.querySelectorAll('button')].find((botao) => botao.textContent.includes(texto));
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchMock.mockImplementation(async (url) => {
    if (url.includes('/contas-pagar/?')) {
      return { ok: true, headers: { get: () => '1' }, json: async () => [TITULO] };
    }
    if (url.includes('/contas-pagar/resumo')) {
      return {
        ok: true,
        json: async () => ({
          vence_hoje: { valor: 0, quantidade: 0 },
          proximos_7_dias: { valor: 0, quantidade: 0 },
          atrasados: { valor: 50, quantidade: 1 },
          pago_no_mes: { valor: 100, quantidade: 1 },
          total_aberto: { valor: 200, quantidade: 2 },
        }),
      };
    }
    if (url.endsWith('/contas-pagar/fornecedores/')) {
      return { ok: true, json: async () => [{ id: 1, nome: 'Fornecedor Alfa' }] };
    }
    if (url.endsWith('/contas-pagar/categorias')) {
      return { ok: true, json: async () => ['Material'] };
    }
    throw new Error(`Chamada inesperada: ${url}`);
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

describe('ContasPagar', () => {
  it('lista títulos, expande parcelas e abre modal de baixa', async () => {
    await montar();

    const texto = container.textContent.replace(/\u00a0/g, ' ');
    expect(texto).toContain('CP-2026-0001');
    expect(texto).toContain('Fornecedor Alfa');
    expect(texto).toContain('R$ 200,00');

    await clicar(botaoPorTexto('Parcelas'));
    expect(container.textContent).toContain('Parcela 1/2');
    expect(container.textContent).toContain('comprovante #31');
    expect(botaoPorTexto('Baixar')).toBeTruthy();

    await clicar(botaoPorTexto('Baixar'));
    expect(container.textContent).toContain('Baixar parcela');
    expect(container.textContent).toContain('Saldo restante');
    expect(container.textContent).toContain('Confirmar baixa');
  });

  it('abre a central de relatórios na aba Relatórios', async () => {
    await montar();
    await clicar(botaoPorTexto('Relatórios'));
    expect(container.textContent).toContain('Central de Relatórios');
    expect(container.textContent).toContain('Posição em Aberto');
  });
});
