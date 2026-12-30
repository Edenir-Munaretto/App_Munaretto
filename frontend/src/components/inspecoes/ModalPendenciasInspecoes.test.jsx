import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import ModalPendenciasInspecoes from './ModalPendenciasInspecoes';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function montarPendentes(over = {}) {
  return {
    inspecoes: [
      {
        id_local: 'insp-local-1',
        id_servidor: null,
        codigo: null,
        modelo_nome: 'Inspeção de Segurança',
        local_inspecao: 'Obra Centro',
        sync_erro: 'Falha de rede',
      },
    ],
    fotos: [],
    ...over,
  };
}

function renderizar(props) {
  return <ModalPendenciasInspecoes aberto onFechar={() => {}} {...props} />;
}

describe('ModalPendenciasInspecoes', () => {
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

  it('pede confirmação antes de descartar inspeção ainda não criada no servidor', async () => {
    const onDescartar = vi.fn();
    await act(async () => root.render(renderizar({ pendentes: montarPendentes(), onDescartar })));

    const lixeira = container.querySelector('button[title="Descartar pendência"]');
    await act(async () => lixeira.click());

    expect(onDescartar).not.toHaveBeenCalled();
    expect(container.textContent).toContain('ainda não existe no servidor');
    expect(container.textContent).toContain('Descartar mesmo assim');

    const cancelar = [...container.querySelectorAll('button')]
      .find((botao) => botao.textContent === 'Cancelar');
    await act(async () => cancelar.click());

    expect(onDescartar).not.toHaveBeenCalled();
    expect(container.textContent).not.toContain('Descartar mesmo assim');
  });

  it('descarta a inspeção local somente após a segunda confirmação', async () => {
    const onDescartar = vi.fn();
    await act(async () => root.render(renderizar({ pendentes: montarPendentes(), onDescartar })));

    await act(async () => container.querySelector('button[title="Descartar pendência"]').click());
    const confirmar = [...container.querySelectorAll('button')]
      .find((botao) => botao.textContent === 'Descartar mesmo assim');
    await act(async () => confirmar.click());

    expect(onDescartar).toHaveBeenCalledTimes(1);
    expect(onDescartar).toHaveBeenCalledWith('inspecao', 'insp-local-1');
    expect(container.textContent).not.toContain('Descartar mesmo assim');
  });

  it('mantém descarte direto para inspeção já existente no servidor e para fotos', async () => {
    const onDescartar = vi.fn();
    const pendentes = montarPendentes({
      inspecoes: [
        {
          id_local: 'insp-servidor-1',
          id_servidor: 8,
          codigo: 'INS-2026-0008',
          modelo_nome: 'Inspeção de Segurança',
          local_inspecao: 'Obra Norte',
          sync_erro: null,
        },
      ],
      fotos: [
        {
          id_local: 'foto-1',
          classificacao: '1.1',
          arquivo: { nome: 'foto.jpg' },
          erro: null,
        },
      ],
    });
    await act(async () => root.render(renderizar({ pendentes, onDescartar })));

    await act(async () => container.querySelector('button[title="Descartar pendência"]').click());
    expect(onDescartar).toHaveBeenCalledWith('inspecao', 'insp-servidor-1');
    expect(container.textContent).not.toContain('Descartar mesmo assim');

    await act(async () => container.querySelector('button[title="Descartar foto"]').click());
    expect(onDescartar).toHaveBeenCalledWith('foto', 'foto-1');
  });
});
