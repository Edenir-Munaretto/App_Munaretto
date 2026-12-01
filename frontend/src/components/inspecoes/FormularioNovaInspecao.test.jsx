import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import FormularioNovaInspecao from './FormularioNovaInspecao';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const OPCOES = {
  atividades: [{ id: 1, nome: 'Segurança', ativo: true }],
  modelos: [
    {
      id: 10,
      atividade_id: 1,
      nome: 'Inspeção A',
      ativo: true,
      tipo_resposta: 'sim_nao_na',
      tipo_servico: 'Guindauto',
      itens: [{ id: 1 }],
    },
    {
      id: 11,
      atividade_id: 1,
      nome: 'Inspeção B',
      ativo: true,
      tipo_resposta: 'conforme_nao_conforme_na',
      itens: [{ id: 2 }],
    },
  ],
  obras: [],
  funcionarios: [],
  equipes: [],
};

describe('FormularioNovaInspecao', () => {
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

  it('troca o tipo de inspeção pelo seletor próprio', async () => {
    await act(async () => {
      root.render(
        <FormularioNovaInspecao
          aberto
          onFechar={() => {}}
          onCriar={vi.fn()}
          opcoes={OPCOES}
          usuarioAtual={{ id: 7, nome: 'Técnico' }}
          gestor={false}
        />,
      );
    });

    const gatilho = [...container.querySelectorAll('button')]
      .find((botao) => botao.textContent.includes('Inspeção A'));
    expect(gatilho).toBeTruthy();
    expect(gatilho.textContent).toContain('Sim/Não/N/A');
    expect(gatilho.textContent).toContain('Guindauto');

    await act(async () => gatilho.click());

    const dialogo = container.querySelector('[role="dialog"]');
    expect(dialogo).toBeTruthy();
    const botaoB = [...dialogo.querySelectorAll('button')]
      .find((botao) => botao.textContent.includes('Inspeção B'));
    expect(botaoB).toBeTruthy();

    await act(async () => botaoB.click());

    expect(container.querySelector('[role="dialog"]')).toBeNull();
    const novoGatilho = [...container.querySelectorAll('button')]
      .find((botao) => botao.textContent.includes('Inspeção B'));
    expect(novoGatilho).toBeTruthy();
    expect(novoGatilho.textContent).toContain('C/NC/N/A');
  });
});
