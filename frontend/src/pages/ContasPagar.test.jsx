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
import { formatarMoeda } from '../utils/contasPagar';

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

function inputPorNome(nome) {
  return container.querySelector(`input[name="${nome}"]`);
}

async function definirValor(input, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  await act(async () => {
    setter.call(input, valor);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {});
}

function selectTipoDocumento() {
  return [...container.querySelectorAll('select')].find((select) =>
    [...select.options].some((opcao) => opcao.value === '' && opcao.textContent.includes('Selecione')),
  );
}

function selectFormaPagamento() {
  return [...container.querySelectorAll('select')].find((select) =>
    [...select.options].some((opcao) => opcao.value === 'dda'),
  );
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
  apiFetchMock.mockImplementation(async (url, options = {}) => {
    if (url.includes('/contas-pagar/?')) {
      return { ok: true, headers: { get: () => '1' }, json: async () => [TITULO] };
    }
    if (url.endsWith('/contas-pagar/') && options.method === 'POST') {
      return { ok: true, json: async () => ({ id: 2, codigo: 'CP-2026-0002' }) };
    }
    if (url.endsWith('/contas-pagar/1/baixas') && options.method === 'POST') {
      return { ok: true, json: async () => ({ id: 99, comprovante_id: 100 }) };
    }
    if (url.endsWith('/contas-pagar/baixas/lote') && options.method === 'POST') {
      return {
        ok: true,
        json: async () => ({ quantidade: 1, itens: [{ id: 99, comprovante_id: 100 }] }),
      };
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
      return { ok: true, json: async () => ['COMBUSTIVEL', 'MATERIAL OBRAS', 'OUTROS'] };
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
    const selectTipo = selectTipoDocumento();
    expect(selectTipo).toBeTruthy();
    expect(container.textContent).toContain('Tipo do documento *');

    // Sem selecionar o tipo, não envia a baixa.
    await clicar(botaoPorTexto('Confirmar baixa'));
    expect(container.textContent).toContain('Selecione o tipo de documento.');
    expect(
      apiFetchMock.mock.calls.some(([url, options]) => url.endsWith('/baixas') && options?.method === 'POST'),
    ).toBe(false);

    // Tipo Pix/Boleto ajusta a forma de pagamento; os demais tipos não alteram.
    const selectForma = selectFormaPagamento();
    expect(selectForma).toBeTruthy();
    expect(selectForma.value).toBe('pix');
    await definirSelect(selectForma, 'ted');
    await definirSelect(selectTipo, 'Pix');
    expect(selectFormaPagamento().value).toBe('pix');
    await definirSelect(selectTipo, 'Boleto');
    expect(selectFormaPagamento().value).toBe('boleto');
    await definirSelect(selectFormaPagamento(), 'ted');
    await definirSelect(selectTipo, 'Nota Fiscal');
    expect(selectFormaPagamento().value).toBe('ted');

    await definirSelect(selectTipo, 'Pix');
    expect(selectFormaPagamento().value).toBe('pix');
    await clicar(botaoPorTexto('Confirmar baixa'));
    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/contas-pagar/1/baixas') && options?.method === 'POST',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo.tipo_documento).toBe('Pix');
    expect(corpo.forma_pagamento).toBe('pix');
  });

  it('exige tipo do documento na baixa em lote e envia o valor escolhido', async () => {
    await montar();
    await clicar(botaoPorTexto('Parcelas'));
    const checkbox = container.querySelector('input[title="Selecionar parcela para baixa em lote"]');
    expect(checkbox).toBeTruthy();
    await clicar(checkbox);
    await clicar(botaoPorTexto('Baixar selecionados'));
    expect(container.textContent).toContain('Baixa em lote (1)');
    const selectTipo = selectTipoDocumento();
    expect(selectTipo).toBeTruthy();

    await clicar(botaoPorTexto('Confirmar baixa de 1'));
    expect(container.textContent).toContain('Selecione o tipo de documento.');
    expect(
      apiFetchMock.mock.calls.some(([url, options]) => url.endsWith('/baixas/lote') && options?.method === 'POST'),
    ).toBe(false);

    // Tipo Boleto ajusta a forma de pagamento; outro tipo não altera.
    const selectForma = selectFormaPagamento();
    expect(selectForma).toBeTruthy();
    await definirSelect(selectForma, 'ted');
    await definirSelect(selectTipo, 'Nota Fiscal');
    expect(selectFormaPagamento().value).toBe('ted');
    await definirSelect(selectTipo, 'Boleto');
    expect(selectFormaPagamento().value).toBe('boleto');

    await clicar(botaoPorTexto('Confirmar baixa de 1'));
    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/contas-pagar/baixas/lote') && options?.method === 'POST',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo.tipo_documento).toBe('Boleto');
    expect(corpo.forma_pagamento).toBe('boleto');
  });

  it('abre a central de relatórios na aba Relatórios', async () => {
    await montar();
    await clicar(botaoPorTexto('Relatórios'));
    expect(container.textContent).toContain('Central de Relatórios');
    expect(container.textContent).toContain('Posição em Aberto');
  });

  it('calcula automaticamente o valor da parcela única e libera edição com várias parcelas', async () => {
    await montar();
    await clicar(botaoPorTexto('Novo título'));

    const inputTotal = inputPorNome('valor_total');
    const inputDesconto = inputPorNome('desconto');
    const parcelaInicial = container.querySelector('input[title*="calculado"]');
    expect(parcelaInicial).toBeTruthy();
    expect(parcelaInicial.disabled).toBe(true);
    expect(container.textContent).toContain('calculado automaticamente');

    await definirValor(inputTotal, '100000');
    expect(inputTotal.value).toBe(formatarMoeda(1000));
    expect(parcelaInicial.value).toBe(formatarMoeda(1000));
    await definirValor(inputDesconto, '10000');
    expect(inputDesconto.value).toBe(formatarMoeda(100));
    expect(parcelaInicial.value).toBe(formatarMoeda(900));

    await definirValor(inputPorNome('quantidade_parcelas'), '3');
    await clicar(botaoPorTexto('Gerar parcelas'));
    const camposParcela = [...container.querySelectorAll('input[title="Valor da parcela"]')];
    expect(camposParcela).toHaveLength(3);
    expect(camposParcela.map((campo) => campo.value)).toEqual([
      formatarMoeda(300),
      formatarMoeda(300),
      formatarMoeda(300),
    ]);
    expect(camposParcela.every((campo) => !campo.disabled)).toBe(true);

    const botoesRemover = () => [...container.querySelectorAll('button[title="Remover parcela"]')];
    await clicar(botoesRemover()[0]);
    expect(container.querySelectorAll('input[title="Valor da parcela"]')).toHaveLength(2);
    await clicar(botoesRemover()[0]);

    const parcelaFinal = container.querySelector('input[title*="calculado"]');
    expect(parcelaFinal).toBeTruthy();
    expect(parcelaFinal.value).toBe(formatarMoeda(900));
    expect(parcelaFinal.disabled).toBe(true);
  });

  it('permite digitar, selecionar fornecedor e salvar o novo título com o vínculo', async () => {
    await montar();
    await clicar(botaoPorTexto('Novo título'));
    expect(container.textContent).not.toContain('Tipo do documento');
    expect([...container.querySelectorAll('label')].some((label) => label.textContent.trim() === 'Descrição')).toBe(false);

    const inputFornecedor = inputPorNome('fornecedor_busca');
    expect(inputFornecedor).toBeTruthy();
    expect(inputFornecedor.placeholder).toContain('CNPJ');

    await definirValor(inputFornecedor, 'alfa');
    const opcoes = [...container.querySelectorAll('ul button')];
    expect(opcoes).toHaveLength(1);
    expect(opcoes[0].textContent).toContain('Fornecedor Alfa');

    await act(async () => {
      opcoes[0].dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });
    expect(inputFornecedor.value).toBe('Fornecedor Alfa');
    expect(container.querySelector('ul')).toBeNull();

    const selectCategoria = [...container.querySelectorAll('select')].find((select) =>
      [...select.options].some((opcao) => opcao.value === '' && opcao.textContent === 'Sem categoria'),
    );
    expect(selectCategoria).toBeTruthy();
    expect([...selectCategoria.options].map((opcao) => opcao.textContent)).toEqual([
      'Sem categoria',
      'COMBUSTIVEL',
      'MATERIAL OBRAS',
      'OUTROS',
    ]);
    await definirSelect(selectCategoria, 'MATERIAL OBRAS');

    await definirValor(inputPorNome('valor_total'), '10000');
    await clicar(botaoPorTexto('Criar título'));

    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/contas-pagar/') && options?.method === 'POST',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo.fornecedor_id).toBe(1);
    expect(corpo.fornecedor_nome).toBeNull();
    expect(corpo.tipo_documento).toBeUndefined();
    expect(corpo.categoria).toBe('MATERIAL OBRAS');
    expect(corpo.parcelas).toHaveLength(1);
    expect(corpo.parcelas[0].valor).toBe(100);
  });

  it('filtra a lista por fornecedor usando a busca com autocomplete', async () => {
    await montar();
    const inputFornecedor = container.querySelector('input[name="filtro_fornecedor"]');
    expect(inputFornecedor).toBeTruthy();
    await definirValor(inputFornecedor, 'alfa');
    const opcao = [...container.querySelectorAll('ul button')]
      .find((botao) => botao.textContent.includes('Fornecedor Alfa'));
    expect(opcao).toBeTruthy();
    await act(async () => {
      opcao.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });
    for (let i = 0; i < 20; i += 1) {
      const chamou = apiFetchMock.mock.calls.some(
        ([url]) => String(url).includes('/contas-pagar/?') && String(url).includes('fornecedor_id=1'),
      );
      if (chamou) break;
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
    }
    expect(
      apiFetchMock.mock.calls.some(
        ([url]) => String(url).includes('/contas-pagar/?') && String(url).includes('fornecedor_id=1'),
      ),
    ).toBe(true);
  });

  it('mantém categoria legada como opção ao editar um título', async () => {
    await montar();
    const botaoEditar = container.querySelector('button[title="Editar / ver título"]');
    expect(botaoEditar).toBeTruthy();
    await clicar(botaoEditar);

    const selectCategoria = [...container.querySelectorAll('select')].find((select) =>
      [...select.options].some((opcao) => opcao.textContent.includes('(legado)')),
    );
    expect(selectCategoria).toBeTruthy();
    expect(selectCategoria.value).toBe('Material');
    expect([...selectCategoria.options].map((opcao) => opcao.textContent)).toContain('Material (legado)');
  });
});
