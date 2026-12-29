import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  RELATORIOS_CONTAS_PAGAR,
  caminhoRelatorio,
  intervaloMesAtual,
  montarQueryRelatorio,
  nomeArquivoRelatorio,
  somarDiasISO,
  validarParametrosRelatorio,
  valoresPadraoRelatorio,
} from './contasPagarRelatorios';

describe('catálogo de relatórios de contas a pagar', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 9, 15, 12, 0, 0));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('possui os 9 tipos previstos no plano', () => {
    expect(RELATORIOS_CONTAS_PAGAR).toHaveLength(9);
    expect(RELATORIOS_CONTAS_PAGAR.map((r) => r.id)).toEqual([
      'posicao_aberta',
      'contas_a_vencer',
      'contas_vencidas',
      'previsao_saidas',
      'contas_pagas',
      'por_fornecedor',
      'resumo_periodo',
      'recorrencias',
      'auditoria',
    ]);
  });

  it('define defaults por relatório', () => {
    expect(valoresPadraoRelatorio('contas_a_vencer')).toMatchObject({
      vencimento_de: '2026-10-15',
      vencimento_ate: '2026-11-14',
      agrupar_por: 'vencimento',
    });
    expect(valoresPadraoRelatorio('previsao_saidas')).toMatchObject({
      vencimento_de: '2026-10-15',
      vencimento_ate: '2027-01-13',
      agrupamento: 'semana',
      incluir_vencidas: false,
    });
    expect(valoresPadraoRelatorio('contas_pagas')).toMatchObject({
      pagamento_de: '2026-10-01',
      pagamento_ate: '2026-10-31',
      agrupar_por: 'fornecedor',
    });
    expect(valoresPadraoRelatorio('por_fornecedor')).toMatchObject({
      pagamento_de: '2026-10-01',
      pagamento_ate: '2026-10-31',
    });
    expect(valoresPadraoRelatorio('resumo_periodo')).toMatchObject({ data_de: '2026-10-01', data_ate: '2026-10-31' });
    expect(valoresPadraoRelatorio('recorrencias')).toMatchObject({ mes: '2026-10' });
    expect(valoresPadraoRelatorio('posicao_aberta').categoria).toEqual([]);
    expect(intervaloMesAtual()).toEqual({ inicio: '2026-10-01', fim: '2026-10-31' });
    expect(somarDiasISO('2026-12-25', 10)).toBe('2027-01-04');
  });

  it('monta query string apenas com campos aplicáveis e preenchidos', () => {
    const query = montarQueryRelatorio(
      'contas_a_vencer',
      {
        ...valoresPadraoRelatorio('contas_a_vencer'),
        fornecedor_id: '7',
        categoria: '',
        tipo_documento: 'Boleto',
        forma_pagamento: 'pix',
      },
      'pdf',
    );
    expect(query).toContain('formato=pdf');
    expect(query).toContain('vencimento_de=2026-10-15');
    expect(query).toContain('vencimento_ate=2026-11-14');
    expect(query).toContain('fornecedor_id=7');
    expect(query).toContain('tipo_documento=Boleto');
    expect(query).not.toContain('categoria=');
    expect(query).not.toContain('forma_pagamento=');

    const queryMassa = montarQueryRelatorio(
      'previsao_saidas',
      { ...valoresPadraoRelatorio('previsao_saidas'), incluir_vencidas: true },
      'xlsx',
    );
    expect(queryMassa).toContain('incluir_vencidas=true');
    expect(queryMassa).toContain('formato=xlsx');

    const queryPagas = montarQueryRelatorio(
      'contas_pagas',
      { ...valoresPadraoRelatorio('contas_pagas'), forma_pagamento: 'pix' },
      'pdf',
    );
    expect(queryPagas).toContain('forma_pagamento=pix');
    expect(caminhoRelatorio('posicao_aberta', {}, 'pdf')).toBe(
      '/contas-pagar/relatorios/posicao_aberta?formato=pdf',
    );
    expect(nomeArquivoRelatorio('posicao_aberta', 'xlsx', '2026-10-15')).toBe(
      'contas_pagar_posicao_aberta_20261015.xlsx',
    );
  });

  it('monta query com múltiplas categorias selecionadas', () => {
    const query = montarQueryRelatorio(
      'posicao_aberta',
      { categoria: ['COMBUSTIVEL', 'MECANICA'] },
      'pdf',
    );
    expect(query).toContain('formato=pdf');
    expect(query.match(/(^|&)categoria=/g)).toHaveLength(2);
    expect(query).toContain('categoria=COMBUSTIVEL');
    expect(query).toContain('categoria=MECANICA');
  });

  it('valida datas e mês no frontend', () => {
    expect(
      validarParametrosRelatorio('contas_a_vencer', {
        vencimento_de: '2026-10-14',
        vencimento_ate: '2026-11-14',
      }),
    ).toContain('anterior a hoje');
    expect(
      validarParametrosRelatorio('resumo_periodo', {
        data_de: '2026-10-20',
        data_ate: '2026-10-10',
      }),
    ).toContain('anterior');
    expect(validarParametrosRelatorio('resumo_periodo', { data_de: '2026-10-01', data_ate: '2026-10-31' })).toBeNull();
    expect(validarParametrosRelatorio('recorrencias', { mes: '2026-13' })).toContain('Mês inválido');
    expect(validarParametrosRelatorio('desconhecido', {})).toContain('inválido');
  });
});
