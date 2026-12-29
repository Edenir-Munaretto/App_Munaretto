import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

const { apiFetchMock } = vi.hoisted(() => ({ apiFetchMock: vi.fn() }));

vi.mock('../api', () => ({
  API_URL: 'http://api.test',
  apiFetch: apiFetchMock,
  erroDaResposta: (dados, padrao) => dados?.detail || padrao,
}));

import Inspecoes from './Inspecoes';
import { dbGet, dbPut, limparTudoLocal } from '../offline/db';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const resposta = (json) => ({ ok: true, status: 200, json: async () => json });

const OPCOES_VAZIAS = {
  atividades: [], modelos: [], obras: [], funcionarios: [], equipes: [],
};

describe('Inspecoes', () => {
  let container;
  let root;

  const esperarTexto = async (texto) => {
    for (let i = 0; i < 40 && !container.textContent.includes(texto); i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }
  };

  const botaoPorTexto = (texto) => Array.from(container.querySelectorAll('button'))
    .find((botao) => botao.textContent.trim() === texto);

  beforeEach(async () => {
    await limparTudoLocal();
    window.localStorage.clear();
    apiFetchMock.mockReset();
    apiFetchMock.mockImplementation(async (url) => {
      if (String(url).endsWith('/inspecoes/opcoes')) {
        return resposta({
          atividades: [{ id: 1, nome: 'Segurança', ativo: true }],
          modelos: [
            {
              id: 1,
              atividade_id: 1,
              nome: 'Inspeção de Segurança',
              ativo: true,
              itens: [
                {
                  id: 11,
                  grupo_ordem: 1,
                  grupo_nome: 'Verificações',
                  ordem: 1,
                  classificacao: '1.1',
                  pergunta: 'EPIs conferidos?',
                  exige_foto: false,
                },
              ],
            },
          ],
          obras: [],
          funcionarios: [],
          equipes: [],
        });
      }
      if (String(url).endsWith('/inspecoes/')) return resposta([]);
      return resposta({});
    });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  it('renderiza a lista e o formulário de nova inspeção', async () => {
    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Técnico', permissoes: ['inspecoes'] }}
        />,
      );
    });
    for (let i = 0; i < 20 && container.textContent.includes('Carregando inspeções'); i += 1) {
      // Cada espera em um act próprio permite o React processar o estado
      // assíncrono (IndexedDB + apiFetch).
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }

    expect(container.textContent).toContain('Inspeções');
    expect(container.textContent).toContain('Nova Inspeção');
    expect(container.textContent).toContain('Nenhuma inspeção encontrada');
  });

  it('exclui no servidor e remove a cópia local da inspeção', async () => {
    const linhaServidor = {
      id: 42,
      codigo: 'INS-2026-0042',
      usuario_id: 7,
      status: 'rascunho',
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_id: 1,
      modelo_nome: 'Inspeção de Segurança',
      local_inspecao: 'Obra Centro',
      data_inspecao: '2026-11-26',
      inspetor_nome: 'Gestor',
      created_at: '2026-11-26T10:00:00Z',
    };
    await dbPut('insp_inspecoes', {
      id_local: 'insp-local-1',
      id_servidor: 42,
      codigo: 'INS-2026-0042',
      usuario_id: 7,
      status: 'rascunho',
      sync_estado: 'sincronizada',
      pendente_sync: false,
      sync_erro: null,
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_nome: 'Inspeção de Segurança',
      local_inspecao: 'Obra Centro',
      data_inspecao: '2026-11-26',
      inspetor_nome: 'Gestor',
      itens: [],
      assinantes: [],
      criado_em: '2026-11-26T10:00:00Z',
      atualizado_em: '2026-11-26T10:00:00Z',
    });

    let listaServidor = [linhaServidor];
    apiFetchMock.mockImplementation(async (url, options = {}) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) {
        return resposta({ atividades: [], modelos: [], obras: [], funcionarios: [], equipes: [] });
      }
      if (alvo.endsWith('/inspecoes/')) return resposta(listaServidor);
      if (alvo.endsWith('/inspecoes/42') && options.method === 'DELETE') {
        listaServidor = [];
        return resposta({ success: true });
      }
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Gestor', permissoes: ['inspecoes'] }}
        />,
      );
    });
    for (let i = 0; i < 20 && !container.textContent.includes('INS-2026-0042'); i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }
    expect(container.textContent).toContain('INS-2026-0042');

    const botaoExcluir = container.querySelector('button[title="Excluir"]');
    await act(async () => { botaoExcluir.click(); });
    const confirmar = Array.from(container.querySelectorAll('button'))
      .find((botao) => botao.textContent.trim() === 'Excluir');
    await act(async () => { confirmar.click(); });

    for (let i = 0; i < 40 && container.textContent.includes('INS-2026-0042'); i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }
    expect(container.textContent).not.toContain('INS-2026-0042');
    expect(await dbGet('insp_inspecoes', 'insp-local-1')).toBeUndefined();
  });

  it('modo campo mostra abertas/pendentes e oculta concluídas e canceladas', async () => {
    const rascunho = {
      id: 1,
      codigo: 'INS-2026-0001',
      usuario_id: 7,
      status: 'rascunho',
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_id: 1,
      modelo_nome: 'Inspeção de Segurança',
      local_inspecao: 'Obra Norte',
      data_inspecao: '2026-11-27',
      inspetor_nome: 'Técnico',
      created_at: '2026-11-27T10:00:00Z',
    };
    const concluida = { ...rascunho, id: 2, codigo: 'INS-2026-0002', status: 'concluida' };
    const cancelada = { ...rascunho, id: 3, codigo: 'INS-2026-0003', status: 'cancelada' };

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.includes('/inspecoes/?status=rascunho')) return resposta([rascunho]);
      if (alvo.includes('/inspecoes/?somente_meus=true')) return resposta([rascunho]);
      if (alvo.endsWith('/inspecoes/')) return resposta([rascunho, concluida, cancelada]);
      if (alvo.endsWith('/inspecoes/1')) {
        return resposta({ inspecao: rascunho, itens: [], assinantes: [] });
      }
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Técnico', permissoes: ['inspecoes_campo'] }}
        />,
      );
    });
    await esperarTexto('INS-2026-0001');

    expect(container.textContent).toContain('INS-2026-0001');
    expect(container.textContent).not.toContain('INS-2026-0002');
    expect(container.textContent).not.toContain('INS-2026-0003');
    expect(container.textContent).toContain('Abertas e pendentes');
    expect(container.textContent).toContain('Concluídas p/ envio');
    expect(container.textContent).not.toContain('Todas as obras');
    expect(container.textContent).not.toContain('Todas as atividades');
    expect(container.textContent).not.toContain('Canceladas');
    const urls = apiFetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('/inspecoes/?status=rascunho'))).toBe(true);
    expect(urls.some((url) => url.includes('/inspecoes/?somente_meus=true'))).toBe(true);
  });

  it('modo campo mantém concluídas pendentes de envio visíveis', async () => {
    const base = {
      usuario_id: 7,
      status: 'concluida',
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_nome: 'Inspeção de Segurança',
      data_inspecao: '2026-11-27',
      inspetor_nome: 'Técnico',
      itens: [],
      assinantes: [],
      criado_em: '2026-11-27T10:00:00Z',
      atualizado_em: '2026-11-27T10:00:00Z',
    };
    await dbPut('insp_inspecoes', {
      ...base,
      id_local: 'insp-pendente-1',
      id_servidor: null,
      codigo: null,
      pendente_sync: true,
      sync_erro: null,
      local_inspecao: 'Obra Pendente',
    });
    await dbPut('insp_inspecoes', {
      ...base,
      id_local: 'insp-erro-1',
      id_servidor: 8,
      codigo: 'INS-2026-0008',
      pendente_sync: true,
      sync_erro: 'Falha de rede',
      local_inspecao: 'Obra com Erro',
    });

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.includes('/inspecoes/?status=rascunho')) return resposta([]);
      if (alvo.includes('/inspecoes/?somente_meus=true')) return resposta([]);
      if (alvo.endsWith('/inspecoes/')) return resposta([]);
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Técnico', permissoes: ['inspecoes_campo'] }}
        />,
      );
    });
    await esperarTexto('Obra Pendente');

    expect(container.textContent).toContain('Obra Pendente');
    expect(container.textContent).toContain('Não sincronizada');
    expect(container.textContent).toContain('Obra com Erro');
    expect(container.textContent).toContain('Erro de envio');
    expect(container.textContent).toContain('Falha de rede');
  });

  it('modo campo abre rascunho sincronizado com edição liberada', async () => {
    const rascunho = {
      id: 1,
      codigo: 'INS-2026-0001',
      usuario_id: 7,
      status: 'rascunho',
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_id: 1,
      modelo_nome: 'Inspeção de Segurança',
      tipo_resposta: 'conforme_nao_conforme_na',
      local_inspecao: 'Obra Norte',
      data_inspecao: '2026-11-27',
      iniciada_em: '2026-11-27T10:00:00Z',
      inspetor_nome: 'Técnico',
      created_at: '2026-11-27T10:00:00Z',
    };
    const detalhe = {
      inspecao: rascunho,
      itens: [
        {
          id: 11,
          origem_item_id: 'item-1',
          grupo_ordem: 1,
          grupo_nome: 'Verificações',
          ordem: 1,
          classificacao: '1.1',
          pergunta: 'EPIs conferidos?',
          exige_foto: false,
          resposta: null,
          fotos: [],
        },
      ],
      assinantes: [],
    };

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.includes('/inspecoes/?status=rascunho')) return resposta([]);
      if (alvo.includes('/inspecoes/?somente_meus=true')) return resposta([rascunho]);
      if (alvo.endsWith('/inspecoes/')) return resposta([rascunho]);
      if (alvo.endsWith('/inspecoes/1')) return resposta(detalhe);
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Técnico', permissoes: ['inspecoes_campo'] }}
        />,
      );
    });
    await esperarTexto('INS-2026-0001');
    await act(async () => { botaoPorTexto('Abrir').click(); });
    await esperarTexto('Finalizar inspeção');

    const botaoConforme = botaoPorTexto('Conforme');
    expect(botaoConforme).toBeTruthy();
    expect(botaoConforme.disabled).toBe(false);
  });

  it('técnico com as duas permissões alterna entre gestor e campo', async () => {
    const propria = {
      id: 1,
      codigo: 'INS-2026-0011',
      usuario_id: 7,
      status: 'rascunho',
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_nome: 'Inspeção de Segurança',
      local_inspecao: 'Minha obra',
      data_inspecao: '2026-11-27',
      inspetor_nome: 'Técnico',
      created_at: '2026-11-27T10:00:00Z',
    };
    const deOutro = {
      ...propria,
      id: 2,
      codigo: 'INS-2026-0012',
      usuario_id: 99,
      local_inspecao: 'Obra de outro técnico',
    };

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.includes('/inspecoes/?status=rascunho')) return resposta([]);
      if (alvo.includes('/inspecoes/?somente_meus=true')) return resposta([propria]);
      if (alvo.endsWith('/inspecoes/')) return resposta([propria, deOutro]);
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{
            id: 7,
            nome: 'Técnico',
            permissoes: ['inspecoes', 'inspecoes_campo'],
          }}
        />,
      );
    });
    await esperarTexto('INS-2026-0012');

    expect(container.textContent).toContain('INS-2026-0011');
    expect(container.textContent).toContain('INS-2026-0012');
    expect(botaoPorTexto('Campo')).toBeTruthy();
    expect(botaoPorTexto('Gestor')).toBeTruthy();

    await act(async () => { botaoPorTexto('Campo').click(); });
    for (let i = 0; i < 40 && container.textContent.includes('INS-2026-0012'); i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }

    expect(container.textContent).toContain('INS-2026-0011');
    expect(container.textContent).not.toContain('INS-2026-0012');
    expect(container.textContent).toContain('Abertas e pendentes');
    expect(container.textContent).not.toContain('Todas as obras');
    expect(window.localStorage.getItem('inspecoes_modo_7')).toBe('campo');
    const urlsCampo = apiFetchMock.mock.calls.map(([url]) => String(url));
    expect(urlsCampo.some((url) => url.includes('/inspecoes/?somente_meus=true'))).toBe(true);

    await act(async () => { botaoPorTexto('Gestor').click(); });
    await esperarTexto('INS-2026-0012');

    expect(container.textContent).toContain('INS-2026-0012');
    expect(container.textContent).toContain('Todas as obras');
    expect(window.localStorage.getItem('inspecoes_modo_7')).toBe('gestor');
  });

  it('reabre a inspeção que estava aberta antes de recarregar a página', async () => {
    await dbPut('insp_inspecoes', {
      id_local: 'insp-restaurada',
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
      local_inspecao: 'Obra Restaurada',
      data_inspecao: '2026-11-27',
      iniciada_em: '2026-11-27T10:00:00Z',
      inspetor_nome: 'Técnico',
      itens: [
        {
          item_local_id: 'item-restaurado',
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
    });
    window.localStorage.setItem(
      'inspecoes_aberta_7',
      JSON.stringify({ id_local: 'insp-restaurada', id_servidor: null }),
    );

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.includes('/inspecoes/?status=rascunho')) return resposta([]);
      if (alvo.includes('/inspecoes/?somente_meus=true')) return resposta([]);
      if (alvo.endsWith('/inspecoes/')) return resposta([]);
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Técnico', permissoes: ['inspecoes_campo'] }}
        />,
      );
    });
    await esperarTexto('Finalizar inspeção');

    expect(container.textContent).toContain('Obra Restaurada');
    expect(container.textContent).toContain('Finalizar inspeção');

    await act(async () => { container.querySelector('button[title="Voltar"]').click(); });
    await esperarTexto('Nova Inspeção');
    for (let i = 0; i < 20 && window.localStorage.getItem('inspecoes_aberta_7') !== null; i += 1) {
      await act(async () => { await new Promise((r) => setTimeout(r, 25)); });
    }
    expect(window.localStorage.getItem('inspecoes_aberta_7')).toBeNull();
  });

  it('gestor continua vendo concluídas e canceladas', async () => {
    const base = {
      usuario_id: 7,
      atividade_id: 1,
      atividade_nome: 'Segurança',
      modelo_id: 1,
      modelo_nome: 'Inspeção de Segurança',
      local_inspecao: 'Obra Centro',
      data_inspecao: '2026-11-27',
      inspetor_nome: 'Gestor',
      created_at: '2026-11-27T10:00:00Z',
    };
    const concluida = { ...base, id: 2, codigo: 'INS-2026-0002', status: 'concluida' };
    const cancelada = { ...base, id: 3, codigo: 'INS-2026-0003', status: 'cancelada' };

    apiFetchMock.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) return resposta(OPCOES_VAZIAS);
      if (alvo.endsWith('/inspecoes/')) return resposta([concluida, cancelada]);
      return resposta({});
    });

    await act(async () => {
      root.render(
        <Inspecoes
          usuarioAtual={{ id: 7, nome: 'Gestor', permissoes: ['inspecoes'] }}
        />,
      );
    });
    await esperarTexto('INS-2026-0002');

    expect(container.textContent).toContain('INS-2026-0002');
    expect(container.textContent).toContain('INS-2026-0003');
    expect(container.textContent).toContain('Todas as obras');
    expect(container.textContent).toContain('Todas as atividades');
    expect(container.textContent).toContain('Todos os status');
    expect(container.textContent).toContain('Canceladas');
    const urls = apiFetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('status=rascunho'))).toBe(false);
  });
});
