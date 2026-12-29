import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';

import FornecedorAutocomplete from './FornecedorAutocomplete';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const FORNECEDORES = [
  { id: 1, nome: 'Fornecedor Alfa', cpf_cnpj: '12.345.678/0001-90' },
  { id: 2, nome: 'Construtora Beta', cpf_cnpj: '98.765.432/0001-10' },
  { id: 3, nome: 'Águas e Energia', cpf_cnpj: null },
];

function Wrapper() {
  const [selecionado, setSelecionado] = useState(null);
  return (
    <div>
      <FornecedorAutocomplete
        fornecedores={FORNECEDORES}
        value={selecionado?.id || ''}
        onChange={(fornecedor, texto) => setSelecionado(fornecedor ? { ...fornecedor, texto } : null)}
      />
      <span data-testid="selecionado">{selecionado?.id || ''}</span>
    </div>
  );
}

const definirValor = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;

async function digitar(input, texto) {
  await act(async () => {
    definirValor.call(input, texto);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

async function teclar(input, key) {
  await act(async () => {
    input.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  });
}

describe('FornecedorAutocomplete', () => {
  let container;
  let root;
  let input;

  beforeEach(async () => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    await act(async () => {
      root.render(<Wrapper />);
    });
    input = container.querySelector('input');
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  it('busca por nome e CNPJ e seleciona com o mouse', async () => {
    await digitar(input, 'alfa');
    let opcoes = [...container.querySelectorAll('ul button')].map((botao) => botao.textContent);
    expect(opcoes).toHaveLength(1);
    expect(opcoes[0]).toContain('Fornecedor Alfa');
    expect(opcoes[0]).toContain('12.345.678/0001-90');

    const opcao = container.querySelector('ul button');
    await act(async () => {
      opcao.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });

    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('1');
    expect(input.value).toBe('Fornecedor Alfa');
    expect(container.querySelector('ul')).toBeNull();

    await digitar(input, '12345678000190');
    opcoes = [...container.querySelectorAll('ul button')].map((botao) => botao.textContent);
    expect(opcoes.some((texto) => texto.includes('Fornecedor Alfa'))).toBe(true);
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('');
  });

  it('busca sem diferenciar acentos e seleciona pelo teclado', async () => {
    await digitar(input, 'aguas');
    const opcoes = [...container.querySelectorAll('ul button')].map((botao) => botao.textContent);
    expect(opcoes.some((texto) => texto.includes('Águas e Energia'))).toBe(true);

    await digitar(input, 'beta');
    await teclar(input, 'ArrowDown');
    await teclar(input, 'Enter');
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('2');
    expect(input.value).toBe('Construtora Beta');
    expect(container.querySelector('ul')).toBeNull();

    await digitar(input, '');
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('');
    expect(input.value).toBe('');
  });

  it('fecha a lista com Escape e mostra aviso quando não encontra fornecedor', async () => {
    await digitar(input, 'inexistente');
    expect(container.textContent).toContain('Nenhum fornecedor encontrado para “inexistente”.');
    await teclar(input, 'Escape');
    expect(container.querySelector('ul')).toBeNull();
    expect(container.textContent).not.toContain('Nenhum fornecedor encontrado');
  });

  it('no modo relatório abre ao focar em Todos, permite limpar e descarta texto sem seleção', async () => {
    function RelatorioWrapper() {
      const [selecionado, setSelecionado] = useState('');
      return (
        <div>
          <FornecedorAutocomplete
            fornecedores={FORNECEDORES}
            value={selecionado}
            onChange={(fornecedor) => setSelecionado(fornecedor ? String(fornecedor.id) : '')}
            placeholder="Todos os fornecedores — digite nome ou CNPJ"
            abrirAoFocar
            mostrarOpcaoTodos
            mostrarLimpar
            reverterSemSelecao
          />
          <span data-testid="selecionado">{selecionado}</span>
        </div>
      );
    }
    await act(async () => root.render(<RelatorioWrapper />));
    const inputRel = container.querySelector('input');
    expect(inputRel.placeholder).toContain('Todos os fornecedores');
    expect(inputRel.value).toBe('');

    await act(async () => { inputRel.focus(); });
    expect(container.textContent).toContain('Todos os fornecedores');
    expect(container.querySelectorAll('ul button').length).toBeGreaterThan(0);

    await digitar(inputRel, 'alfa');
    const opcao = container.querySelector('ul button');
    await act(async () => {
      opcao.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    });
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('1');
    expect(inputRel.value).toBe('Fornecedor Alfa');

    const limpar = container.querySelector('button[aria-label="Limpar fornecedor"]');
    expect(limpar).toBeTruthy();
    await act(async () => {
      limpar.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    });
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('');
    expect(inputRel.value).toBe('');

    await digitar(inputRel, 'texto sem selecao');
    await act(async () => { inputRel.blur(); });
    await act(async () => { await new Promise((r) => setTimeout(r, 200)); });
    expect(inputRel.value).toBe('');
    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('');
  });
});
