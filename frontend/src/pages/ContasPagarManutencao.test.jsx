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

const resposta = (json, extra = {}) => ({ ok: true, status: 200, json: async () => json, ...extra });

const TITULO_CRIADO = {
  id: 55,
  codigo: 'CP-2026-0055',
  fornecedor_id: 1,
  fornecedor_nome: 'Oficina X',
  categoria: 'MECANICA',
  numero_nf: '123',
  data_emissao: '2026-12-01',
  descricao: 'Troca de óleo',
  valor_total: 500,
  desconto: 50,
  data_vencimento: '2026-12-20',
  ativo: true,
  status: 'Em aberto',
  tem_baixas: false,
  saldo: 450,
  parcelas: [{ id: 1, numero: 1, data_vencimento: '2026-12-20', valor: 450, saldo: 450 }],
};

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

function botaoPorTexto(texto) {
  return [...container.querySelectorAll('button')].find((botao) => botao.textContent.includes(texto));
}

async function definirValor(input, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  await act(async () => {
    setter.call(input, valor);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {});
}

async function definirValorTextArea(textarea, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
  await act(async () => {
    setter.call(textarea, valor);
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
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

function inputPorNome(nome) {
  return container.querySelector(`input[name="${nome}"]`);
}

function acharSelectCategoria() {
  return [...container.querySelectorAll('select')].find((select) =>
    [...select.options].some((opcao) => opcao.value === '' && opcao.textContent === 'Sem categoria'),
  );
}

async function montar(permissoes) {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(
      <ContasPagar usuarioAtual={{ id: 1, nome: 'Financeiro', permissoes }} />,
    );
  });
  await act(async () => {});
}

async function preencherTituloEEnviar(categoria = 'MECANICA') {
  await clicar(botaoPorTexto('Novo título'));
  const inputFornecedor = inputPorNome('fornecedor_busca');
  await definirValor(inputFornecedor, 'Oficina X');
  const opcao = [...container.querySelectorAll('ul button')].find((b) => b.textContent.includes('Oficina X'));
  await act(async () => {
    opcao.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
  });
  await definirSelect(acharSelectCategoria(), categoria);
  await definirValor(inputPorNome('valor_total'), '50000');
  await definirValor(inputPorNome('desconto'), '5000');
  await clicar(botaoPorTexto('Criar título'));
}

beforeEach(() => {
  apiFetchMock.mockReset();
  apiFetchMock.mockImplementation(async (url, options = {}) => {
    const alvo = String(url);
    if (alvo.endsWith('/contas-pagar/') && options.method === 'POST') {
      return resposta(TITULO_CRIADO);
    }
    if (alvo.includes('/contas-pagar/?')) {
      return resposta([], { headers: { get: () => '0' } });
    }
    if (alvo.includes('/contas-pagar/resumo')) {
      return resposta({
        vence_hoje: { valor: 0, quantidade: 0 },
        proximos_7_dias: { valor: 0, quantidade: 0 },
        atrasados: { valor: 0, quantidade: 0 },
        pago_no_mes: { valor: 0, quantidade: 0 },
        total_aberto: { valor: 0, quantidade: 0 },
      });
    }
    if (alvo.endsWith('/contas-pagar/fornecedores/')) {
      return resposta([{ id: 1, nome: 'Oficina X', cpf_cnpj: '' }]);
    }
    if (alvo.endsWith('/contas-pagar/categorias')) {
      return resposta(['COMBUSTIVEL', 'MECANICA', 'BORRACHARIA', 'OUTROS']);
    }
    if (alvo.endsWith('/manutencao/veiculos')) {
      return resposta([{ id: 7, modelo: 'Fiat Strada', placa: 'ABC1234' }]);
    }
    if (alvo.endsWith('/manutencao/manutencoes') && options.method === 'POST') {
      return resposta({ id: 99, ...JSON.parse(options.body) });
    }
    if (alvo.includes('/contas-pagar/55') && options.method === 'DELETE') {
      return resposta({ success: true, manutencoes_excluidas: 0 });
    }
    throw new Error(`Chamada inesperada: ${url} (${options.method || 'GET'})`);
  });
});

afterEach(() => {
  act(() => { raiz?.unmount(); });
  container?.remove();
  container = null;
  raiz = null;
});

describe('Integração Contas a Pagar x Manutenção', () => {
  it('oferece lançar manutenção para categoria elegível e envia os dados pré-preenchidos', async () => {
    await montar(['contas_pagar', 'manutencao']);
    await preencherTituloEEnviar('MECANICA');

    await esperarTexto('Lançar em Manutenções?');
    expect(container.textContent).toContain('Sim, lançar manutenção');

    await clicar(botaoPorTexto('Sim, lançar manutenção'));
    await esperarTexto('Nova Manutenção');
    await esperarTexto('Fiat Strada — ABC1234');

    expect(container.textContent).toContain('Registro informativo para controle da frota');
    expect(container.textContent).toContain('Fornecedor');
    expect(container.textContent).not.toContain('Tipo de serviço');
    expect(inputPorNome('fornecedor').value).toBe('Oficina X');
    expect(inputPorNome('data_servico').value).toBe('2026-12-01');
    expect(inputPorNome('valor').value).toMatch(/^R\$\s?450,00$/);
    expect(container.querySelector('textarea[name="descricao"]').value).toBe('Troca de óleo');
    expect(container.querySelector('textarea[name="observacao"]').value).toBe('NF 123 · Título CP-2026-0055');

    // Sem escolher o veículo não envia.
    await clicar(botaoPorTexto('Registrar Manutenção'));
    await esperarTexto('Selecione o veículo.');
    expect(
      apiFetchMock.mock.calls.some(([url, options]) => url.endsWith('/manutencao/manutencoes') && options?.method === 'POST'),
    ).toBe(false);

    await definirSelect(container.querySelector('select[name="veiculo_id"]'), '7');
    await clicar(botaoPorTexto('Registrar Manutenção'));
    await act(async () => { await new Promise((r) => setTimeout(r, 30)); });

    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/manutencao/manutencoes') && options?.method === 'POST',
    );
    expect(chamada).toBeTruthy();
    const corpo = JSON.parse(chamada[1].body);
    expect(corpo).toMatchObject({
      veiculo_id: 7,
      conta_pagar_id: 55,
      tipo: 'Mecânica',
      oficina: 'Oficina X',
      data_servico: '2026-12-01',
      valor: 450,
      descricao: 'Troca de óleo',
      observacao: 'NF 123 · Título CP-2026-0055',
    });
  });

  it('não oferece manutenção quando o usuário não tem a permissão', async () => {
    await montar(['contas_pagar']);
    await preencherTituloEEnviar('MECANICA');

    for (let i = 0; i < 10; i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }
    expect(container.textContent).not.toContain('Lançar em Manutenções?');
    expect(apiFetchMock.mock.calls.some(([url]) => String(url).includes('/manutencao/'))).toBe(false);
  });

  it('ao cancelar título com manutenção vinculada, envia excluir_manutencoes marcado por padrão', async () => {
    apiFetchMock.mockImplementation(async (url, options = {}) => {
      const alvo = String(url);
      if (alvo.includes('/contas-pagar/?')) {
        return resposta([TITULO_CRIADO], { headers: { get: () => '1' } });
      }
      if (alvo.includes('/contas-pagar/resumo')) {
        return resposta({
          vence_hoje: { valor: 0, quantidade: 0 },
          proximos_7_dias: { valor: 0, quantidade: 0 },
          atrasados: { valor: 0, quantidade: 0 },
          pago_no_mes: { valor: 0, quantidade: 0 },
          total_aberto: { valor: 450, quantidade: 1 },
        });
      }
      if (alvo.endsWith('/contas-pagar/fornecedores/')) {
        return resposta([{ id: 1, nome: 'Oficina X', cpf_cnpj: '' }]);
      }
      if (alvo.endsWith('/contas-pagar/categorias')) {
        return resposta(['COMBUSTIVEL', 'MECANICA', 'BORRACHARIA', 'OUTROS']);
      }
      if (alvo.includes('/manutencao/manutencoes?conta_pagar_id=55')) {
        return resposta([
          {
            id: 99,
            veiculo_id: 7,
            veiculo_modelo: 'Fiat Strada',
            veiculo_placa: 'ABC1234',
            tipo: 'Troca de óleo',
            data_servico: '2026-12-01',
          },
        ]);
      }
      if (alvo.endsWith('/contas-pagar/55') && options.method === 'DELETE') {
        return resposta({ success: true, manutencoes_excluidas: 1 });
      }
      throw new Error(`Chamada inesperada: ${url} (${options.method || 'GET'})`);
    });

    await montar(['contas_pagar', 'manutencao']);
    await esperarTexto('CP-2026-0055');

    const botaoCancelar = container.querySelector('button[title="Cancelar título"]');
    expect(botaoCancelar).toBeTruthy();
    await clicar(botaoCancelar);
    await esperarTexto('Este título gerou 1 manutenção(ões) na frota');
    expect(container.textContent).toContain('Fiat Strada (ABC1234)');

    const checkbox = [...container.querySelectorAll('input[type="checkbox"]')]
      .find((el) => el.parentElement?.textContent.includes('Excluir também'));
    expect(checkbox).toBeTruthy();
    expect(checkbox.checked).toBe(true);

    const textarea = container.querySelector('textarea[placeholder="Motivo do cancelamento *"]');
    await definirValorTextArea(textarea, 'Título errado');
    await clicar(botaoPorTexto('Confirmar cancelamento'));

    const chamada = apiFetchMock.mock.calls.find(
      ([url, options]) => url.endsWith('/contas-pagar/55') && options?.method === 'DELETE',
    );
    expect(chamada).toBeTruthy();
    expect(JSON.parse(chamada[1].body)).toEqual({
      motivo: 'Título errado',
      excluir_manutencoes: true,
    });
  });
});
