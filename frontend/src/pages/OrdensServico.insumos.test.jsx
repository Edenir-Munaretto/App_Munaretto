import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import { TabInsumos } from './OrdensServico';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const lancamentos = Array.from({ length: 12 }, (_, i) => ({
  id: i + 1,
  produto_id: 100 + i,
  quantidade_usada: 2,
  quantidade_pecas: 1,
  fator_usc: 2,
  tipo_usc: 'normal',
  codigo_servico: `COD-${i + 1}`,
  data_lancamento: `2026-09-${String(20 - i).padStart(2, '0')}T10:00:00Z`,
  produtos: { nome: `Serviço ${i + 1}`, unidade: 'pç' },
}));

describe('TabInsumos', () => {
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

  it('lista todos os lançamentos da O.S, sem limitar aos 10 últimos', async () => {
    const osDetalhe = {
      id: 1,
      tipo: 'construcao',
      status: 'aberta',
      materiais: { itens: [], total_aplicado: 0, total_lancamentos: lancamentos.length },
      lancamentos,
    };
    await act(async () => {
      root.render(
        <TabInsumos
          osDetalhe={osDetalhe}
          produtos={[]}
          onAtualizado={() => {}}
          mostrarToast={() => {}}
          podeEditar
          podeEstornar
        />,
      );
    });
    const texto = container.textContent;
    for (const lancamento of lancamentos) {
      expect(texto).toContain(lancamento.produtos.nome);
    }
    expect(texto).toContain(`Ver todos os lançamentos (${lancamentos.length})`);
  });
});
