import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { abrirPdfMock, baixarArquivoMock } = vi.hoisted(() => ({
  abrirPdfMock: vi.fn(),
  baixarArquivoMock: vi.fn(),
}));

vi.mock('../utils/abrirPdf', () => ({
  abrirPdfAutenticado: abrirPdfMock,
  baixarArquivoAutenticado: baixarArquivoMock,
}));

import ContasPagarRelatorios from './ContasPagarRelatorios';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let raiz;

async function montar(componente) {
  container = document.createElement('div');
  document.body.appendChild(container);
  raiz = createRoot(container);
  await act(async () => {
    raiz.render(componente);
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

async function digitar(input, texto) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  await act(async () => {
    setter.call(input, texto);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {});
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 9, 15, 12, 0, 0));
  abrirPdfMock.mockReset();
  baixarArquivoMock.mockReset();
});

afterEach(() => {
  act(() => {
    raiz?.unmount();
  });
  container?.remove();
  container = null;
  raiz = null;
  vi.useRealTimers();
});

describe('ContasPagarRelatorios', () => {
  it('exibe catálogo, parâmetros e gerar PDF do relatório selecionado', async () => {
    const toast = vi.fn();
    abrirPdfMock.mockResolvedValue(true);
    await montar(
      <ContasPagarRelatorios
        fornecedores={[{ id: 7, nome: 'Fornecedor Alfa' }]}
        categorias={['MATERIAL OBRAS', 'OUTROS']}
        mostrarToast={toast}
      />,
    );

    expect(container.textContent).toContain('Central de Relatórios');
    expect(container.textContent).toContain('Posição em Aberto');
    expect(container.textContent).toContain('Contas a Vencer');
    expect(container.textContent).toContain('Contas Pagas');
    expect(container.textContent).toContain('Auditoria de Alterações');

    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock).toHaveBeenCalledTimes(1);
    expect(abrirPdfMock.mock.calls[0][0]).toBe('/contas-pagar/relatorios/posicao_aberta?formato=pdf');
    expect(toast).toHaveBeenCalledWith('Relatório PDF gerado com sucesso.');
  });

  it('seleciona Contas a Vencer e gera XLSX com filtros', async () => {
    const toast = vi.fn();
    baixarArquivoMock.mockResolvedValue(true);
    await montar(
      <ContasPagarRelatorios
        fornecedores={[{ id: 7, nome: 'Fornecedor Alfa' }]}
        categorias={['MATERIAL OBRAS', 'OUTROS']}
        mostrarToast={toast}
      />,
    );

    await clicar(botaoPorTexto('Contas a Vencer'));
    expect(container.textContent).toContain('Vencimento de');
    expect(container.textContent).toContain('Vencimento até');

    const inputFornecedor = container.querySelector('input[name="relatorio_fornecedor"]');
    expect(inputFornecedor).toBeTruthy();
    expect(inputFornecedor.placeholder).toContain('Todos os fornecedores');
    await digitar(inputFornecedor, 'alfa');
    const opcaoFornecedor = [...container.querySelectorAll('ul button')]
      .find((botao) => botao.textContent.includes('Fornecedor Alfa'));
    expect(opcaoFornecedor).toBeTruthy();
    await act(async () => {
      opcaoFornecedor.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });

    await clicar(botaoPorTexto('Gerar XLSX'));
    expect(baixarArquivoMock).toHaveBeenCalledTimes(1);
    const [caminho, nome] = baixarArquivoMock.mock.calls[0];
    expect(caminho).toContain('/contas-pagar/relatorios/contas_a_vencer?');
    expect(caminho).toContain('formato=xlsx');
    expect(caminho).toContain('vencimento_de=2026-10-15');
    expect(caminho).toContain('vencimento_ate=2026-11-14');
    expect(caminho).toContain('fornecedor_id=7');
    expect(nome).toBe('contas_pagar_contas_a_vencer_20261015.xlsx');
    expect(toast).toHaveBeenCalledWith('Relatório XLSX gerado com sucesso.');
  });

  it('permite selecionar múltiplas categorias e envia todas na query', async () => {
    const toast = vi.fn();
    abrirPdfMock.mockResolvedValue(true);
    await montar(
      <ContasPagarRelatorios
        fornecedores={[]}
        categorias={['COMBUSTIVEL', 'MECANICA', 'OUTROS']}
        mostrarToast={toast}
      />,
    );

    const botaoCategoria = container.querySelector('button[aria-label="Categoria"]');
    expect(botaoCategoria).toBeTruthy();
    expect(botaoCategoria.textContent).toContain('Todas');
    await clicar(botaoCategoria);

    const opcoes = [...container.querySelectorAll('[role="group"] input[type="checkbox"]')];
    expect(opcoes).toHaveLength(3);
    await clicar(opcoes[0]);
    await clicar(opcoes[1]);
    expect(botaoCategoria.textContent).toContain('COMBUSTIVEL, MECANICA');

    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock).toHaveBeenCalledTimes(1);
    const url = abrirPdfMock.mock.calls[0][0];
    expect(url).toContain('/contas-pagar/relatorios/posicao_aberta?');
    expect(url.match(/(^|[?&])categoria=/g)).toHaveLength(2);
    expect(url).toContain('categoria=COMBUSTIVEL');
    expect(url).toContain('categoria=MECANICA');

    await clicar(botaoPorTexto('Limpar'));
    expect(botaoCategoria.textContent).toContain('Todas');
    abrirPdfMock.mockClear();
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock.mock.calls[0][0]).not.toContain('categoria=');
  });

  it('inicia o fornecedor em Todos e permite limpar a seleção', async () => {
    const toast = vi.fn();
    abrirPdfMock.mockResolvedValue(true);
    await montar(
      <ContasPagarRelatorios
        fornecedores={[{ id: 7, nome: 'Fornecedor Alfa', cpf_cnpj: '12.345.678/0001-90' }]}
        mostrarToast={toast}
      />,
    );

    const inputFornecedor = container.querySelector('input[name="relatorio_fornecedor"]');
    expect(inputFornecedor.value).toBe('');
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock.mock.calls[0][0]).not.toContain('fornecedor_id=');

    await digitar(inputFornecedor, '12345678000190');
    const opcao = [...container.querySelectorAll('ul button')]
      .find((botao) => botao.textContent.includes('Fornecedor Alfa'));
    expect(opcao).toBeTruthy();
    await act(async () => {
      opcao.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });
    expect(inputFornecedor.value).toBe('Fornecedor Alfa');

    abrirPdfMock.mockClear();
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock.mock.calls[0][0]).toContain('fornecedor_id=7');

    const limpar = container.querySelector('button[aria-label="Limpar fornecedor"]');
    expect(limpar).toBeTruthy();
    await clicar(limpar);
    expect(inputFornecedor.value).toBe('');

    abrirPdfMock.mockClear();
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock.mock.calls[0][0]).not.toContain('fornecedor_id=');
  });

  it('inclui opção de vencidas na previsão e bloqueia geração com data inválida', async () => {
    const toast = vi.fn();
    abrirPdfMock.mockResolvedValue(true);
    await montar(<ContasPagarRelatorios mostrarToast={toast} />);

    await clicar(botaoPorTexto('Previsão de Saídas'));
    const checkbox = container.querySelector('input[type="checkbox"]');
    await clicar(checkbox);
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock.mock.calls[0][0]).toContain('incluir_vencidas=true');

    await clicar(botaoPorTexto('Resumo do Período'));
    const inputsData = [...container.querySelectorAll('input[type="date"]')];
    const setterValor = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    await act(async () => {
      setterValor.call(inputsData[1], '2026-09-01');
      inputsData[1].dispatchEvent(new Event('input', { bubbles: true }));
    });
    abrirPdfMock.mockClear();
    toast.mockClear();
    await clicar(botaoPorTexto('Gerar PDF'));
    expect(abrirPdfMock).not.toHaveBeenCalled();
    expect(toast).toHaveBeenCalledWith('A data final não pode ser anterior à data inicial.', 'error');
  });
});
