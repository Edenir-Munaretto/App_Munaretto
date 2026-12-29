import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => ({
  API_URL: 'http://api.teste/api',
  apiFetch: vi.fn(),
  erroDaResposta: (_dados, fallback) => fallback,
}));

import { apiFetch } from '../api';
import { dbGet, dbPut, limparTudoLocal } from './db';
import {
  atualizarMetadadosLocal,
  contarPendentesInspecoes,
  criarInspecaoLocal,
  finalizarInspecaoLocal,
  haInspecoesDeOutroUsuario,
  obterInspecaoLocal,
  prepararPacoteInspecoes,
  registrarFotoLocal,
  removerInspecaoLocalPorServidor,
  salvarObservacaoLocal,
  salvarRespostaLocal,
} from './inspecoes';
import { sincronizarInspecoes } from './syncInspecoes';

const MODELO = {
  id: 1,
  atividade_id: 1,
  nome: 'Inspeção de Segurança',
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
    {
      id: 12,
      grupo_ordem: 1,
      grupo_nome: 'Verificações',
      ordem: 2,
      classificacao: '1.2',
      pergunta: 'Área sinalizada?',
      exige_foto: true,
    },
  ],
};

function formBase(overrides = {}) {
  return {
    atividade: { id: 1, nome: 'Segurança' },
    modelo: MODELO,
    obra: { id: 7, nome: 'Obra Centro' },
    funcionario: { id: 10, nome: 'João Técnico', cargo: 'Eletricista' },
    equipe: { id: 5, nome: 'Equipe A', numero: '101', membros: [{ funcionario_id: 10, nome: 'João Técnico', cargo: 'Eletricista', lider: true }] },
    local_inspecao: 'Rua Comandante Caleffi, 55',
    data_inspecao: '2026-11-26',
    inspetor_nome: 'Técnico Campo',
    encarregado: 'João Técnico',
    veiculo: 'Caminhonete',
    setor: 'Segurança',
    assinantes: [{ funcionario_id: 10, nome: 'João Técnico', cargo: 'Eletricista' }],
    usuarioId: 7,
    ...overrides,
  };
}

describe('offline de inspeções', () => {
  beforeEach(async () => {
    await limparTudoLocal();
    apiFetch.mockReset();
  });

  it('cria o rascunho local com snapshot do modelo', async () => {
    const registro = await criarInspecaoLocal(formBase());
    expect(registro.id_local).toMatch(/^insp-/);
    expect(registro.status).toBe('rascunho');
    expect(registro.pendente_sync).toBe(true);
    expect(registro.itens).toHaveLength(2);
    expect(registro.obra_nome).toBe('Obra Centro');
    expect(registro.equipe_nome).toBe('Equipe A');
  });

  it('bloqueia finalização sem resposta/observação/foto e libera quando completo', async () => {
    const registro = await criarInspecaoLocal(formBase());
    await expect(finalizarInspecaoLocal(registro.id_local)).rejects.toThrow(/sem resposta/);

    await salvarRespostaLocal(registro.id_local, '1.1', 'conforme');
    await salvarRespostaLocal(registro.id_local, '1.2', 'nao_conforme', '');
    await expect(finalizarInspecaoLocal(registro.id_local)).rejects.toThrow(/observação obrigatória/);

    await salvarRespostaLocal(registro.id_local, '1.2', 'nao_conforme', 'Área sem sinalização');
    const arquivo = new File(['foto'], 'evidencia.jpg', { type: 'image/jpeg' });
    await registrarFotoLocal({
      idLocal: registro.id_local,
      classificacao: '1.2',
      arquivo,
      capturado_em: '2026-11-26T10:00:00Z',
      geolocalizacao: '-27.0,-52.0',
    });

    const finalizada = await finalizarInspecaoLocal(registro.id_local);
    expect(finalizada.status).toBe('concluida');
    const local = await obterInspecaoLocal(registro.id_local);
    expect(local.itens.find((i) => i.classificacao === '1.2').fotos).toHaveLength(1);
  });

  it('salva observação do item mesmo sem resposta e preserva a resposta existente', async () => {
    const registro = await criarInspecaoLocal(formBase());
    const item = registro.itens[0];

    await salvarObservacaoLocal(registro.id_local, item.classificacao, 'Constatação inicial', item.item_local_id);
    let local = await obterInspecaoLocal(registro.id_local);
    let atualizado = local.itens.find((i) => i.item_local_id === item.item_local_id);
    expect(atualizado.observacao).toBe('Constatação inicial');
    expect(atualizado.resposta).toBeNull();

    await salvarRespostaLocal(registro.id_local, item.classificacao, 'conforme');
    await salvarObservacaoLocal(registro.id_local, item.classificacao, 'Observação revisada', item.item_local_id);
    local = await obterInspecaoLocal(registro.id_local);
    atualizado = local.itens.find((i) => i.item_local_id === item.item_local_id);
    expect(atualizado.resposta).toBe('conforme');
    expect(atualizado.observacao).toBe('Observação revisada');
  });

  it('serializa gravações concorrentes no mesmo rascunho sem perder dados', async () => {
    const registro = await criarInspecaoLocal(formBase());
    const item = registro.itens[0];
    const outroItem = registro.itens[1];
    await Promise.all([
      salvarObservacaoLocal(registro.id_local, item.classificacao, 'Observação do item', item.item_local_id),
      atualizarMetadadosLocal(registro.id_local, { observacoes: 'Observação geral' }),
      salvarRespostaLocal(registro.id_local, outroItem.classificacao, 'conforme'),
    ]);
    const local = await obterInspecaoLocal(registro.id_local);
    const atualizado = local.itens.find((i) => i.item_local_id === item.item_local_id);
    const respondido = local.itens.find((i) => i.item_local_id === outroItem.item_local_id);
    expect(atualizado.observacao).toBe('Observação do item');
    expect(atualizado.resposta).toBeNull();
    expect(respondido.resposta).toBe('conforme');
    expect(local.observacoes).toBe('Observação geral');
  });

  it('modelo Sim/Não/N/A usa o tipo de serviço e dispensa observação por item', async () => {
    const modelo = {
      ...MODELO,
      nome: 'Inspeção de Segurança do Caminhão Guindauto',
      tipo_resposta: 'sim_nao_na',
      tipo_servico: 'Guindauto',
      itens: MODELO.itens.map((item) => ({ ...item, exige_foto: false })),
    };
    const registro = await criarInspecaoLocal(formBase({ modelo }));
    expect(registro.tipo_resposta).toBe('sim_nao_na');
    expect(registro.tipo_servico).toBe('Guindauto');

    await expect(
      salvarRespostaLocal(registro.id_local, '1.1', 'conforme'),
    ).rejects.toThrow(/Resposta inválida/);

    await salvarRespostaLocal(registro.id_local, '1.1', 'sim');
    await salvarRespostaLocal(registro.id_local, '1.2', 'nao');
    const finalizada = await finalizarInspecaoLocal(registro.id_local);
    expect(finalizada.status).toBe('concluida');
  });

  it('conta pendências e identifica dados de outro usuário', async () => {
    const registro = await criarInspecaoLocal(formBase({ usuarioId: 7 }));
    const contagem = await contarPendentesInspecoes();
    expect(contagem.inspecoes).toBe(1);
    expect(await haInspecoesDeOutroUsuario(7)).toBe(false);
    expect(await haInspecoesDeOutroUsuario(8)).toBe(true);
    expect(registro.usuario_id).toBe(7);
  });

  it('sincroniza criação, foto e finalização e remove a cópia local', async () => {
    // O fake-indexeddb do jsdom não preserva Blob; o FormData é stubado para
    // evitar o TypeError do append (o upload real é validado no navegador).
    class FormDataFake {
      constructor() { this.campos = {}; }

      append(chave, valor) { this.campos[chave] = valor; }

      get(chave) { return this.campos[chave]; }
    }
    vi.stubGlobal('FormData', FormDataFake);

    apiFetch.mockImplementation(async (url, options = {}) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/sincronizar')) {
        const corpo = JSON.parse(options.body);
        const op = corpo.operacoes[0];
        return {
          ok: true,
          status: 200,
          json: async () => ({
            resultados: [
              {
                ok: true,
                id_local: op.id_local,
                inspecao_id: 1,
                codigo: 'INS-2026-0001',
              },
            ],
          }),
        };
      }
      if (alvo.includes('/fotos')) {
        return { ok: true, status: 201, json: async () => ({ id: 99, url_temporaria: 'https://foto' }) };
      }
      return { ok: false, status: 404, json: async () => null };
    });

    const registro = await criarInspecaoLocal(formBase());
    await salvarRespostaLocal(registro.id_local, '1.1', 'conforme');
    await salvarRespostaLocal(registro.id_local, '1.2', 'na', 'Não se aplica');
    const arquivo = new File(['foto'], 'evidencia.jpg', { type: 'image/jpeg' });
    const foto = await registrarFotoLocal({
      idLocal: registro.id_local,
      classificacao: '1.2',
      arquivo,
      capturado_em: '2026-11-26T10:00:00Z',
    });
    await finalizarInspecaoLocal(registro.id_local);

    const resumo = await sincronizarInspecoes();
    expect(resumo.falhas).toEqual([]);
    expect(resumo.inspecoes).toBe(1);
    expect(resumo.fotos).toBe(1);

    // Concluída e sincronizada: registro, fotos e cache saem do aparelho.
    expect(await obterInspecaoLocal(registro.id_local)).toBeNull();
    expect(await dbGet('insp_fotos', foto.id_local)).toBeUndefined();

    const pendentes = await contarPendentesInspecoes();
    expect(pendentes.total).toBe(0);
    vi.unstubAllGlobals();
  });

  it('envia respostas antes de finalizar uma inspeção já criada no servidor', async () => {
    const operacoes = [];
    apiFetch.mockImplementation(async (url, options = {}) => {
      const corpo = JSON.parse(options.body);
      const op = corpo.operacoes[0];
      operacoes.push(op);
      return {
        ok: true,
        status: 200,
        json: async () => ({
          resultados: [
            {
              ok: true,
              id_local: op.id_local,
              inspecao_id: 1,
              codigo: 'INS-2026-0001',
            },
          ],
        }),
      };
    });

    const modelo = {
      ...MODELO,
      tipo_resposta: 'sim_nao_na',
      tipo_servico: 'Guindauto',
      itens: MODELO.itens.map((item) => ({ ...item, exige_foto: false })),
    };
    const registro = await criarInspecaoLocal(formBase({ modelo }));
    await salvarRespostaLocal(registro.id_local, '1.1', 'sim');
    await salvarRespostaLocal(registro.id_local, '1.2', 'nao');
    await finalizarInspecaoLocal(registro.id_local);

    // Simula a inspeção já criada no servidor por um sync anterior, mas ainda
    // sem as respostas que foram preenchidas depois no dispositivo.
    const atual = await dbGet('insp_inspecoes', registro.id_local);
    await dbPut('insp_inspecoes', {
      ...atual,
      id_servidor: 1,
      codigo: 'INS-2026-0001',
      pendente_sync: true,
    });

    const resumo = await sincronizarInspecoes();
    expect(resumo.falhas).toEqual([]);
    expect(operacoes.map((op) => op.tipo)).toEqual([
      'salvar_inspecao',
      'finalizar_inspecao',
    ]);
    const respostas = Object.fromEntries(
      operacoes[0].payload.itens.map((item) => [item.classificacao, item.resposta]),
    );
    expect(respostas).toEqual({ '1.1': 'sim', '1.2': 'nao' });
  });

  it('mantém a cópia local quando uma foto falha no envio', async () => {
    class FormDataFake {
      constructor() { this.campos = {}; }

      append(chave, valor) { this.campos[chave] = valor; }

      get(chave) { return this.campos[chave]; }
    }
    vi.stubGlobal('FormData', FormDataFake);

    apiFetch.mockImplementation(async (url, options = {}) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/sincronizar')) {
        const op = JSON.parse(options.body).operacoes[0];
        return {
          ok: true,
          status: 200,
          json: async () => ({
            resultados: [
              { ok: true, id_local: op.id_local, inspecao_id: 1, codigo: 'INS-2026-0001' },
            ],
          }),
        };
      }
      if (alvo.includes('/fotos')) {
        return { ok: false, status: 500, json: async () => ({ detail: 'Falha no upload' }) };
      }
      return { ok: false, status: 404, json: async () => null };
    });

    const registro = await criarInspecaoLocal(formBase());
    await salvarRespostaLocal(registro.id_local, '1.1', 'conforme');
    await salvarRespostaLocal(registro.id_local, '1.2', 'na', 'Não se aplica');
    const arquivo = new File(['foto'], 'evidencia.jpg', { type: 'image/jpeg' });
    await registrarFotoLocal({ idLocal: registro.id_local, classificacao: '1.2', arquivo });
    await finalizarInspecaoLocal(registro.id_local);

    const resumo = await sincronizarInspecoes();
    expect(resumo.falhas).toHaveLength(1);
    const local = await obterInspecaoLocal(registro.id_local);
    expect(local).not.toBeNull();
    expect(local.status).toBe('concluida');
    expect(local.pendente_sync).toBe(true);
    vi.unstubAllGlobals();
  });

  it('pacote offline baixa apenas rascunhos e descarta cópias importadas de concluídas', async () => {
    await dbPut('insp_inspecoes', {
      id_local: 'srv-42',
      id_servidor: 42,
      codigo: 'INS-2026-0042',
      importada_servidor: true,
      status: 'concluida',
      pendente_sync: false,
      sync_estado: 'sincronizada',
      usuario_id: 7,
      itens: [],
      assinantes: [],
    });
    await dbPut('insp_inspecoes', {
      id_local: 'insp-pendente',
      id_servidor: null,
      status: 'concluida',
      importada_servidor: false,
      pendente_sync: true,
      usuario_id: 7,
      itens: [],
      assinantes: [],
    });
    await dbPut('insp_fotos_cache', {
      chave: '42:99',
      inspecao_id: 42,
      foto_id: 99,
      blob: new Blob(['foto']),
      mime_type: 'image/jpeg',
      em: Date.now(),
    });

    apiFetch.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ atividades: [], modelos: [], obras: [], funcionarios: [], equipes: [] }),
        };
      }
      if (alvo.includes('/inspecoes/?status=rascunho')) {
        return { ok: true, status: 200, json: async () => [] };
      }
      return { ok: false, status: 404, json: async () => null };
    });

    await prepararPacoteInspecoes();

    const urls = apiFetch.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('/inspecoes/?status=rascunho'))).toBe(true);
    expect(await dbGet('insp_inspecoes', 'srv-42')).toBeUndefined();
    expect(await dbGet('insp_fotos_cache', '42:99')).toBeUndefined();
    expect(await dbGet('insp_inspecoes', 'insp-pendente')).toMatchObject({ pendente_sync: true });
  });

  it('pacote offline do modo campo baixa somente as inspeções do próprio técnico', async () => {
    apiFetch.mockImplementation(async (url) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/opcoes')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ atividades: [], modelos: [], obras: [], funcionarios: [], equipes: [] }),
        };
      }
      if (alvo.includes('/inspecoes/?status=rascunho')) {
        return { ok: true, status: 200, json: async () => [] };
      }
      return { ok: false, status: 404, json: async () => null };
    });

    await prepararPacoteInspecoes({ somenteMeus: true });

    const urls = apiFetch.mock.calls.map(([url]) => String(url));
    expect(urls.some((url) => url.includes('/inspecoes/?status=rascunho') && url.includes('somente_meus=true'))).toBe(true);
  });

  it('não altera as stores do Modo Campo de O.S.', async () => {
    class FormDataFake {
      constructor() { this.campos = {}; }

      append(chave, valor) { this.campos[chave] = valor; }

      get(chave) { return this.campos[chave]; }
    }
    vi.stubGlobal('FormData', FormDataFake);

    await dbPut('fila', { id_local: 'op-os-1', os_id: 1, tipo: 'material', status: 'pendente' });
    await dbPut('fotos', { id_local: 'foto-os-1', os_id: 1, checklist_item_id: 1, status: 'pendente' });
    await dbPut('os_lista', { os_id: 1, id: 1, codigo: 'OS-1', status: 'aberta' });
    await dbPut('os', { os_id: 1, id: 1, codigo: 'OS-1', status: 'aberta' });

    apiFetch.mockImplementation(async (url, options = {}) => {
      const alvo = String(url);
      if (alvo.endsWith('/inspecoes/sincronizar')) {
        const op = JSON.parse(options.body).operacoes[0];
        return {
          ok: true,
          status: 200,
          json: async () => ({
            resultados: [
              { ok: true, id_local: op.id_local, inspecao_id: 1, codigo: 'INS-2026-0001' },
            ],
          }),
        };
      }
      if (alvo.includes('/fotos')) {
        return { ok: true, status: 201, json: async () => ({ id: 99 }) };
      }
      if (alvo.endsWith('/inspecoes/opcoes')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ atividades: [], modelos: [], obras: [], funcionarios: [], equipes: [] }),
        };
      }
      if (alvo.includes('/inspecoes/?status=rascunho')) {
        return { ok: true, status: 200, json: async () => [] };
      }
      return { ok: false, status: 404, json: async () => null };
    });

    const registro = await criarInspecaoLocal(formBase());
    await salvarRespostaLocal(registro.id_local, '1.1', 'conforme');
    await salvarRespostaLocal(registro.id_local, '1.2', 'na', 'Não se aplica');
    await finalizarInspecaoLocal(registro.id_local);

    await sincronizarInspecoes();
    await prepararPacoteInspecoes();

    expect(await dbGet('fila', 'op-os-1')).toMatchObject({ status: 'pendente' });
    expect(await dbGet('fotos', 'foto-os-1')).toMatchObject({ status: 'pendente' });
    expect(await dbGet('os_lista', 1)).toMatchObject({ codigo: 'OS-1', status: 'aberta' });
    expect(await dbGet('os', 1)).toMatchObject({ codigo: 'OS-1', status: 'aberta' });
    vi.unstubAllGlobals();
  });

  it('remove cópia local, fotos e cache de uma inspeção excluída no servidor', async () => {
    const registro = await criarInspecaoLocal(formBase());
    const atual = await dbGet('insp_inspecoes', registro.id_local);
    await dbPut('insp_inspecoes', {
      ...atual,
      id_servidor: 42,
      codigo: 'INS-2026-0042',
      pendente_sync: false,
      sync_estado: 'sincronizada',
    });
    const arquivo = new File(['foto'], 'evidencia.jpg', { type: 'image/jpeg' });
    const foto = await registrarFotoLocal({
      idLocal: registro.id_local,
      classificacao: '1.1',
      arquivo,
    });
    await dbPut('insp_fotos_cache', {
      chave: '42:99',
      inspecao_id: 42,
      foto_id: 99,
      blob: arquivo,
      mime_type: 'image/jpeg',
      em: Date.now(),
    });

    await removerInspecaoLocalPorServidor(42);

    expect(await dbGet('insp_inspecoes', registro.id_local)).toBeUndefined();
    expect(await dbGet('insp_fotos', foto.id_local)).toBeUndefined();
    expect(await dbGet('insp_fotos_cache', '42:99')).toBeUndefined();
  });
});
