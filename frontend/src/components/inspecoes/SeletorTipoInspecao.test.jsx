import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';

import SeletorTipoInspecao from './SeletorTipoInspecao';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MODELOS = [
  {
    id: 1,
    nome: 'Inspeção A',
    tipo_resposta: 'sim_nao_na',
    tipo_servico: 'Guindauto',
    descricao: 'Checklist A',
    itens: [{ id: 1 }, { id: 2 }],
  },
  {
    id: 2,
    nome: 'Inspeção B',
    tipo_resposta: 'conforme_nao_conforme_na',
    itens: [{ id: 3 }],
  },
];

function Wrapper({ modelos = MODELOS }) {
  const [aberto, setAberto] = useState(true);
  const [selecionado, setSelecionado] = useState(String(modelos[0]?.id || ''));
  return (
    <>
      <SeletorTipoInspecao
        aberto={aberto}
        modelos={modelos}
        modeloSelecionadoId={selecionado}
        onSelecionar={(modelo) => {
          setSelecionado(String(modelo.id));
          setAberto(false);
        }}
        onFechar={() => setAberto(false)}
      />
      <span data-testid="selecionado">{selecionado}</span>
      <span data-testid="aberto">{String(aberto)}</span>
    </>
  );
}

describe('SeletorTipoInspecao', () => {
  let container;
  let root;

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  it('lista os modelos com itens, formato e tipo de serviço', async () => {
    await act(async () => root.render(<Wrapper />));

    expect(container.textContent).toContain('Tipo de inspeção');
    expect(container.textContent).toContain('Inspeção A');
    expect(container.textContent).toContain('Inspeção B');
    expect(container.textContent).toContain('2 item(ns)');
    expect(container.textContent).toContain('Sim/Não/N/A');
    expect(container.textContent).toContain('C/NC/N/A');
    expect(container.textContent).toContain('Guindauto');
  });

  it('seleciona um modelo e fecha o seletor', async () => {
    await act(async () => root.render(<Wrapper />));

    const botaoB = [...container.querySelectorAll('[role="dialog"] button')]
      .find((botao) => botao.textContent.includes('Inspeção B'));
    expect(botaoB).toBeTruthy();

    await act(async () => botaoB.click());

    expect(container.querySelector('[data-testid="selecionado"]').textContent).toBe('2');
    expect(container.querySelector('[data-testid="aberto"]').textContent).toBe('false');
  });

  it('fecha pelo botão de fechar', async () => {
    await act(async () => root.render(<Wrapper />));

    const fechar = container.querySelector('[aria-label="Fechar seleção de tipo de inspeção"]');
    await act(async () => fechar.click());
    expect(container.querySelector('[data-testid="aberto"]').textContent).toBe('false');
  });

  it('fecha pela tecla Esc', async () => {
    await act(async () => root.render(<Wrapper />));

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(container.querySelector('[data-testid="aberto"]').textContent).toBe('false');
  });

  it('mostra estado vazio quando não há modelos', async () => {
    await act(async () => root.render(<Wrapper modelos={[]} />));

    expect(container.textContent).toContain('Nenhum tipo de inspeção disponível');
    expect(container.querySelector('[role="dialog"]')).toBeTruthy();
  });
});
