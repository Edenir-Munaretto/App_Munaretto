import { hojeISO, TIPOS_DOCUMENTO, FORMAS_PAGAMENTO } from './contasPagar';

const GRUPOS = {
  posicao: 'Posição e vencimentos',
  pagamentos: 'Pagamentos',
  fornecedores: 'Fornecedores e período',
  controle: 'Controle',
};

const OPCOES_AGRUPAMENTO_VENCER = [
  { value: 'vencimento', label: 'Por vencimento' },
  { value: 'fornecedor', label: 'Por fornecedor' },
];

const OPCOES_AGRUPAMENTO_VENCIDAS = [
  { value: 'fornecedor', label: 'Por fornecedor' },
  { value: 'faixa', label: 'Por faixa de atraso' },
];

const OPCOES_AGRUPAMENTO_PAGAS = [
  { value: 'fornecedor', label: 'Por fornecedor' },
  { value: 'forma_pagamento', label: 'Por forma de pagamento' },
  { value: 'dia', label: 'Por dia' },
];

export const RELATORIOS_CONTAS_PAGAR = [
  {
    id: 'posicao_aberta',
    titulo: 'Posição em Aberto',
    descricao: 'Contas a pagar em aberto hoje, com aging e totais por fornecedor.',
    grupo: GRUPOS.posicao,
    baseData: 'Snapshot de hoje',
    campos: [],
  },
  {
    id: 'contas_a_vencer',
    titulo: 'Contas a Vencer',
    descricao: 'Parcelas em aberto com vencimento no período selecionado.',
    grupo: GRUPOS.posicao,
    baseData: 'Data de vencimento',
    campos: [
      { nome: 'vencimento_de', rotulo: 'Vencimento de', tipo: 'date' },
      { nome: 'vencimento_ate', rotulo: 'Vencimento até', tipo: 'date' },
      { nome: 'agrupar_por', rotulo: 'Agrupamento', tipo: 'select', opcoes: OPCOES_AGRUPAMENTO_VENCER },
    ],
  },
  {
    id: 'contas_vencidas',
    titulo: 'Contas Vencidas',
    descricao: 'Parcelas vencidas em aberto, com dias de atraso e aging.',
    grupo: GRUPOS.posicao,
    baseData: 'Snapshot de hoje',
    campos: [
      { nome: 'agrupar_por', rotulo: 'Agrupamento', tipo: 'select', opcoes: OPCOES_AGRUPAMENTO_VENCIDAS },
    ],
  },
  {
    id: 'previsao_saidas',
    titulo: 'Previsão de Saídas',
    descricao: 'Saldo futuro em aberto agrupado por semana ou mês para planejamento de caixa.',
    grupo: GRUPOS.posicao,
    baseData: 'Data de vencimento',
    campos: [
      { nome: 'vencimento_de', rotulo: 'Vencimento de', tipo: 'date' },
      { nome: 'vencimento_ate', rotulo: 'Vencimento até', tipo: 'date' },
      {
        nome: 'agrupamento',
        rotulo: 'Agrupar por',
        tipo: 'select',
        opcoes: [
          { value: 'semana', label: 'Semana' },
          { value: 'mes', label: 'Mês' },
        ],
      },
      { nome: 'incluir_vencidas', rotulo: 'Incluir vencidas em bloco separado', tipo: 'checkbox' },
    ],
  },
  {
    id: 'contas_pagas',
    titulo: 'Contas Pagas',
    descricao: 'Pagamentos realizados por data de pagamento, com principal, juros, multa, desconto e desembolso.',
    grupo: GRUPOS.pagamentos,
    baseData: 'Data de pagamento',
    aceitaForma: true,
    campos: [
      { nome: 'pagamento_de', rotulo: 'Pagamento de', tipo: 'date' },
      { nome: 'pagamento_ate', rotulo: 'Pagamento até', tipo: 'date' },
      { nome: 'agrupar_por', rotulo: 'Agrupamento', tipo: 'select', opcoes: OPCOES_AGRUPAMENTO_PAGAS },
    ],
  },
  {
    id: 'por_fornecedor',
    titulo: 'Posição e Pagamentos por Fornecedor',
    descricao: 'Consolidado por fornecedor: saldo em aberto, vencido, a vencer e pagamentos do período.',
    grupo: GRUPOS.fornecedores,
    baseData: 'Snapshot de hoje + data de pagamento',
    aceitaForma: true,
    campos: [
      { nome: 'pagamento_de', rotulo: 'Pagamento de', tipo: 'date' },
      { nome: 'pagamento_ate', rotulo: 'Pagamento até', tipo: 'date' },
    ],
  },
  {
    id: 'resumo_periodo',
    titulo: 'Resumo do Período',
    descricao: 'Vencimentos, pagamentos, lançamentos, cancelamentos e posição atual no período.',
    grupo: GRUPOS.fornecedores,
    baseData: 'Múltiplas bases indicadas no relatório',
    campos: [
      { nome: 'data_de', rotulo: 'Data inicial', tipo: 'date' },
      { nome: 'data_ate', rotulo: 'Data final', tipo: 'date' },
    ],
  },
  {
    id: 'recorrencias',
    titulo: 'Despesas Recorrentes',
    descricao: 'Templates ativos, valor mensal e títulos gerados ou pendentes no mês.',
    grupo: GRUPOS.controle,
    baseData: 'Mês de referência',
    campos: [{ nome: 'mes', rotulo: 'Mês de referência', tipo: 'month' }],
  },
  {
    id: 'auditoria',
    titulo: 'Auditoria de Alterações',
    descricao: 'Histórico de ações do período: criações, edições, baixas, estornos e cancelamentos.',
    grupo: GRUPOS.controle,
    baseData: 'Data/hora do histórico',
    campos: [
      { nome: 'data_de', rotulo: 'Data inicial', tipo: 'date' },
      { nome: 'data_ate', rotulo: 'Data final', tipo: 'date' },
      {
        nome: 'acao',
        rotulo: 'Ação',
        tipo: 'select',
        opcoes: [
          { value: '', label: 'Todas' },
          { value: 'criacao', label: 'Criação' },
          { value: 'edicao', label: 'Edição' },
          { value: 'cancelamento', label: 'Cancelamento' },
          { value: 'baixa', label: 'Baixa' },
          { value: 'edicao_baixa', label: 'Edição de baixa' },
          { value: 'estorno_baixa', label: 'Estorno de baixa' },
          { value: 'recorrencia', label: 'Recorrência' },
        ],
      },
    ],
  },
];

export const GRUPOS_RELATORIOS = [GRUPOS.posicao, GRUPOS.pagamentos, GRUPOS.fornecedores, GRUPOS.controle];

export function obterRelatorio(id) {
  return RELATORIOS_CONTAS_PAGAR.find((relatorio) => relatorio.id === id) || null;
}

export function somarDiasISO(dataISO, dias) {
  const [ano, mes, dia] = String(dataISO).slice(0, 10).split('-').map(Number);
  const data = new Date(Date.UTC(ano, mes - 1, dia + dias));
  return data.toISOString().slice(0, 10);
}

export function intervaloMesAtual() {
  const hoje = hojeISO();
  const [ano, mes] = hoje.split('-').map(Number);
  const ultimoDia = new Date(Date.UTC(ano, mes, 0)).getUTCDate();
  return {
    inicio: `${ano}-${String(mes).padStart(2, '0')}-01`,
    fim: `${ano}-${String(mes).padStart(2, '0')}-${String(ultimoDia).padStart(2, '0')}`,
  };
}

export function mesAtual() {
  return hojeISO().slice(0, 7);
}

export function valoresPadraoRelatorio(id) {
  const hoje = hojeISO();
  const mes = intervaloMesAtual();
  const base = {
    fornecedor_id: '',
    categoria: [],
    tipo_documento: '',
    forma_pagamento: '',
  };
  if (id === 'contas_a_vencer') {
    return { ...base, vencimento_de: hoje, vencimento_ate: somarDiasISO(hoje, 30), agrupar_por: 'vencimento' };
  }
  if (id === 'contas_vencidas') {
    return { ...base, agrupar_por: 'fornecedor' };
  }
  if (id === 'previsao_saidas') {
    return {
      ...base,
      vencimento_de: hoje,
      vencimento_ate: somarDiasISO(hoje, 90),
      agrupamento: 'semana',
      incluir_vencidas: false,
    };
  }
  if (id === 'contas_pagas') {
    return { ...base, pagamento_de: mes.inicio, pagamento_ate: mes.fim, agrupar_por: 'fornecedor' };
  }
  if (id === 'por_fornecedor') {
    return { ...base, pagamento_de: mes.inicio, pagamento_ate: mes.fim };
  }
  if (id === 'resumo_periodo') {
    return { ...base, data_de: mes.inicio, data_ate: mes.fim };
  }
  if (id === 'recorrencias') {
    return { ...base, mes: mesAtual() };
  }
  if (id === 'auditoria') {
    return { ...base, data_de: mes.inicio, data_ate: mes.fim, acao: '' };
  }
  return base;
}

export function validarParametrosRelatorio(id, valores) {
  const relatorio = obterRelatorio(id);
  if (!relatorio) return 'Relatório inválido.';
  const datas = (relatorio.campos || []).filter((campo) => campo.tipo === 'date').map((campo) => campo.nome);
  if (datas.length === 2) {
    const [inicio, fim] = datas;
    const valorInicio = valores[inicio];
    const valorFim = valores[fim];
    if ((id === 'contas_a_vencer' || id === 'previsao_saidas') && valorInicio && valorInicio < hojeISO()) {
      return 'A data inicial de vencimento não pode ser anterior a hoje.';
    }
    if (valorInicio && valorFim && valorFim < valorInicio) {
      return 'A data final não pode ser anterior à data inicial.';
    }
  }
  if (id === 'recorrencias' && valores.mes) {
    if (!/^\d{4}-\d{2}$/.test(valores.mes) || Number(valores.mes.slice(5, 7)) < 1 || Number(valores.mes.slice(5, 7)) > 12) {
      return 'Mês inválido. Use o formato AAAA-MM.';
    }
  }
  return null;
}

export function montarQueryRelatorio(id, valores, formato) {
  const relatorio = obterRelatorio(id);
  if (!relatorio) return '';
  const params = new URLSearchParams();
  params.set('formato', formato);
  const campos = [
    ...(relatorio.campos || []).map((campo) => campo.nome),
    'fornecedor_id',
    'categoria',
    'tipo_documento',
    ...(relatorio.aceitaForma ? ['forma_pagamento'] : []),
  ];
  for (const nome of campos) {
    const valor = valores?.[nome];
    if (Array.isArray(valor)) {
      for (const item of valor) {
        if (item === null || item === undefined || item === '') continue;
        params.append(nome, String(item));
      }
      continue;
    }
    if (valor === null || valor === undefined || valor === '' || valor === false) continue;
    params.set(nome, valor === true ? 'true' : String(valor));
  }
  return params.toString();
}

export function caminhoRelatorio(id, valores, formato) {
  return `/contas-pagar/relatorios/${id}?${montarQueryRelatorio(id, valores, formato)}`;
}

export function nomeArquivoRelatorio(id, formato, dataISO = hojeISO()) {
  return `contas_pagar_${id}_${String(dataISO).replace(/-/g, '')}.${formato}`;
}

export const OPCOES_TIPO_DOCUMENTO = TIPOS_DOCUMENTO.map((tipo) => ({ value: tipo, label: tipo }));
export const OPCOES_FORMA_PAGAMENTO = FORMAS_PAGAMENTO;
