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

const OPCOES_TACOGRAFO = {
  atividades: [{ id: 1, nome: 'Segurança', ativo: true }],
  modelos: [
    {
      id: 20,
      atividade_id: 1,
      nome: 'Inspeção de Segurança - Disco de Tacógrafo',
      ativo: true,
      tipo_resposta: 'sim_nao_na',
      assinatura_cargo: 'motorista',
      itens: [{ id: 1 }],
    },
    {
      id: 21,
      atividade_id: 1,
      nome: 'Inspeção Geral',
      ativo: true,
      tipo_resposta: 'conforme_nao_conforme_na',
      itens: [{ id: 2 }],
    },
  ],
  obras: [],
  funcionarios: [
    { id: 10, nome: 'Ana Motorista', cargo: 'Motorista Muqueiro' },
    { id: 11, nome: 'Bruno Servente', cargo: 'Servente' },
  ],
  equipes: [
    {
      id: 5,
      nome: 'Equipe A',
      numero: '101',
      ativa: true,
      membros: [
        { funcionario_id: 10, nome: 'Ana Motorista', cargo: 'Motorista Muqueiro', lider: true },
        { funcionario_id: 11, nome: 'Bruno Servente', cargo: 'Servente', lider: false },
      ],
    },
  ],
};

function definirSelect(select, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
  setter.call(select, valor);
  select.dispatchEvent(new Event('change', { bubbles: true }));
}

function digitarInput(input, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(input, valor);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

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

  it('funcionário e equipe são exclusivos e definem os assinantes automáticos', async () => {
    const onCriar = vi.fn().mockResolvedValue(undefined);
    await act(async () => {
      root.render(
        <FormularioNovaInspecao
          aberto
          onFechar={() => {}}
          onCriar={onCriar}
          opcoes={OPCOES_TACOGRAFO}
          usuarioAtual={{ id: 7, nome: 'Técnico' }}
          gestor={false}
        />,
      );
    });
    await act(async () => {});

    const acharSelect = (textoOpcao) => [...container.querySelectorAll('select')]
      .find((select) => [...select.options].some((opcao) => opcao.textContent.includes(textoOpcao)));
    const selectFuncionario = acharSelect('Sem funcionário específico');
    const selectEquipe = acharSelect('Equipe A');
    expect(selectFuncionario).toBeTruthy();
    expect(selectEquipe).toBeTruthy();
    expect(selectFuncionario.disabled).toBe(false);
    expect(selectEquipe.disabled).toBe(false);

    const painel = () => [...container.querySelectorAll('p')]
      .find((p) => p.textContent.includes('Assinante(s) do relatório'));
    expect(painel().parentElement.textContent).toContain('Sem seleção, o inspetor constará como assinante.');
    expect(container.querySelector('input[type="checkbox"]')).toBeNull();

    const encarregado = container.querySelector('input[placeholder="Preenchido pelo líder da equipe"]');
    expect(encarregado).toBeTruthy();

    // Selecionar equipe desabilita funcionário e lista todos os membros,
    // mesmo o modelo tendo assinatura_cargo="motorista" no cadastro.
    await act(async () => definirSelect(selectEquipe, '5'));
    await act(async () => {});
    expect(selectEquipe.disabled).toBe(false);
    expect(selectFuncionario.disabled).toBe(true);
    expect(encarregado.value).toBe('Ana Motorista');
    expect(painel().parentElement.textContent).toContain('Ana Motorista');
    expect(painel().parentElement.textContent).toContain('Bruno Servente');
    expect(container.querySelector('input[type="checkbox"]')).toBeNull();

    // Limpar a equipe reabilita funcionário; o encarregado permanece.
    await act(async () => definirSelect(selectEquipe, ''));
    await act(async () => {});
    expect(selectEquipe.disabled).toBe(false);
    expect(selectFuncionario.disabled).toBe(false);
    expect(encarregado.value).toBe('Ana Motorista');
    expect(painel().parentElement.textContent).toContain('Sem seleção, o inspetor constará como assinante.');

    // Selecionar funcionário desabilita equipe e lista somente ele.
    await act(async () => definirSelect(selectFuncionario, '11'));
    await act(async () => {});
    expect(selectFuncionario.disabled).toBe(false);
    expect(selectEquipe.disabled).toBe(true);
    expect(encarregado.value).toBe('Ana Motorista');
    expect(painel().parentElement.textContent).toContain('Bruno Servente');
    expect(painel().parentElement.textContent).not.toContain('Ana Motorista');

    // Limpar o funcionário volta a habilitar a equipe.
    await act(async () => definirSelect(selectFuncionario, ''));
    await act(async () => {});
    expect(selectEquipe.disabled).toBe(false);
    expect(selectFuncionario.disabled).toBe(false);

    // Seleciona novamente o funcionário e envia a inspeção.
    await act(async () => definirSelect(selectFuncionario, '11'));
    await act(async () => {});
    const local = container.querySelector('input[placeholder^="Ex.: Concórdia"]');
    await act(async () => digitarInput(local, 'Pátio da empresa'));
    await act(async () => {
      container.querySelector('form').dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true }),
      );
    });
    await act(async () => {});

    expect(onCriar).toHaveBeenCalledTimes(1);
    const dados = onCriar.mock.calls[0][0];
    expect(dados.modelo.id).toBe(20);
    expect(dados.funcionario).toEqual({ id: 11, nome: 'Bruno Servente', cargo: 'Servente' });
    expect(dados.equipe).toBeNull();
    expect(dados.assinantes).toEqual([
      { funcionario_id: 11, nome: 'Bruno Servente', cargo: 'Servente' },
    ]);
  });

  it('equipe selecionada em modelo sem filtro assina todos os membros', async () => {
    const onCriar = vi.fn().mockResolvedValue(undefined);
    await act(async () => {
      root.render(
        <FormularioNovaInspecao
          aberto
          onFechar={() => {}}
          onCriar={onCriar}
          opcoes={OPCOES_TACOGRAFO}
          usuarioAtual={{ id: 7, nome: 'Técnico' }}
          gestor={false}
        />,
      );
    });
    await act(async () => {});

    const gatilho = [...container.querySelectorAll('button')]
      .find((botao) => botao.textContent.includes('Disco de Tacógrafo'));
    await act(async () => gatilho.click());
    const dialogo = container.querySelector('[role="dialog"]');
    expect(dialogo).toBeTruthy();
    const botaoGeral = [...dialogo.querySelectorAll('button')]
      .find((botao) => botao.textContent.includes('Inspeção Geral'));
    await act(async () => botaoGeral.click());
    await act(async () => {});

    const selectEquipe = [...container.querySelectorAll('select')]
      .find((select) => [...select.options].some((opcao) => opcao.textContent.includes('Equipe A')));
    await act(async () => definirSelect(selectEquipe, '5'));
    await act(async () => {});

    const painel = [...container.querySelectorAll('p')]
      .find((p) => p.textContent.includes('Assinante(s) do relatório'));
    expect(painel.parentElement.textContent).toContain('Ana Motorista');
    expect(painel.parentElement.textContent).toContain('Bruno Servente');

    const local = container.querySelector('input[placeholder^="Ex.: Concórdia"]');
    await act(async () => digitarInput(local, 'Pátio da empresa'));
    await act(async () => {
      container.querySelector('form').dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true }),
      );
    });
    await act(async () => {});

    expect(onCriar).toHaveBeenCalledTimes(1);
    const dados = onCriar.mock.calls[0][0];
    expect(dados.modelo.id).toBe(21);
    expect(dados.funcionario).toBeNull();
    expect(dados.equipe.id).toBe(5);
    expect(dados.assinantes).toEqual([
      { funcionario_id: 10, nome: 'Ana Motorista', cargo: 'Motorista Muqueiro' },
      { funcionario_id: 11, nome: 'Bruno Servente', cargo: 'Servente' },
    ]);
  });
});
