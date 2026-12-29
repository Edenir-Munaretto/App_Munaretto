import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import EditorInspecao from './EditorInspecao';
import { dbGet, dbPut, limparTudoLocal } from '../../offline/db';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const BASE = {
  id_local: 'insp-editor',
  id_servidor: null,
  codigo: null,
  usuario_id: 7,
  status: 'rascunho',
  pendente_sync: true,
  sync_estado: 'pendente',
  sync_erro: null,
  atividade_id: 1,
  atividade_nome: 'Segurança',
  modelo_id: 1,
  modelo_nome: 'Inspeção de Segurança',
  tipo_resposta: 'conforme_nao_conforme_na',
  local_inspecao: 'Obra Centro',
  data_inspecao: '2026-11-27',
  iniciada_em: '2026-11-27T10:00:00Z',
  inspetor_nome: 'Técnico',
  observacoes: null,
  itens: [
    {
      item_local_id: 'item-1',
      grupo_ordem: 1,
      grupo_nome: 'Verificações',
      ordem: 1,
      classificacao: '1.1',
      pergunta: 'EPIs conferidos?',
      exige_foto: false,
      resposta: null,
      observacao: null,
      fotos: [],
    },
  ],
  assinantes: [],
  criado_em: '2026-11-27T10:00:00Z',
  atualizado_em: '2026-11-27T10:00:00Z',
};

function digitar(textarea, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
  setter.call(textarea, valor);
  textarea.dispatchEvent(new Event('input', { bubbles: true }));
}

describe('EditorInspecao', () => {
  let container;
  let root;

  beforeEach(async () => {
    await limparTudoLocal();
    await dbPut('insp_inspecoes', BASE);
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  it('salva observações automaticamente enquanto digita, mesmo sem blur e sem resposta', async () => {
    await act(async () => {
      root.render(
        <EditorInspecao
          inspecao={BASE}
          onFechar={() => {}}
          onAtualizado={() => {}}
          onSincronizar={() => {}}
          onImprimir={() => {}}
          onExcluir={() => {}}
          podeEditar
          sincronizando={false}
          mostrarToast={vi.fn()}
        />,
      );
    });

    const obsItem = container.querySelector('textarea[placeholder="Descreva a constatação..."]');
    const obsGeral = container.querySelector('textarea[placeholder^="Registre observações"]');
    expect(obsItem).toBeTruthy();
    expect(obsGeral).toBeTruthy();

    await act(async () => {
      digitar(obsItem, 'Constatação digitada');
      digitar(obsGeral, 'Observação geral digitada');
    });

    let registro = null;
    for (let i = 0; i < 40; i += 1) {
      registro = await dbGet('insp_inspecoes', BASE.id_local);
      if (registro?.itens?.[0]?.observacao === 'Constatação digitada'
        && registro?.observacoes === 'Observação geral digitada') break;
      await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
    }

    expect(registro.itens[0].observacao).toBe('Constatação digitada');
    expect(registro.itens[0].resposta).toBeNull();
    expect(registro.observacoes).toBe('Observação geral digitada');
  });
});
