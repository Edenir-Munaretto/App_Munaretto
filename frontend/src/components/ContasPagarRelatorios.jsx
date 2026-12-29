import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CalendarDays, ChevronDown, FileSpreadsheet, FileText } from 'lucide-react';
import { abrirPdfAutenticado, baixarArquivoAutenticado } from '../utils/abrirPdf';
import FornecedorAutocomplete from './FornecedorAutocomplete';
import {
  GRUPOS_RELATORIOS,
  OPCOES_FORMA_PAGAMENTO,
  OPCOES_TIPO_DOCUMENTO,
  RELATORIOS_CONTAS_PAGAR,
  caminhoRelatorio,
  montarQueryRelatorio,
  nomeArquivoRelatorio,
  obterRelatorio,
  validarParametrosRelatorio,
  valoresPadraoRelatorio,
} from '../utils/contasPagarRelatorios';

function CampoRelatorio({ campo, valor, onChange }) {
  if (campo.tipo === 'checkbox') {
    return (
      <label className="flex items-center gap-2 px-3 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm font-semibold text-slate-700 cursor-pointer">
        <input
          type="checkbox"
          checked={Boolean(valor)}
          onChange={(e) => onChange(e.target.checked)}
          className="w-4 h-4 accent-primary-600"
        />
        {campo.rotulo}
      </label>
    );
  }
  if (campo.tipo === 'select') {
    return (
      <label className="space-y-1.5 text-xs font-bold text-slate-500">
        <span className="block">{campo.rotulo}</span>
        <select
          value={valor ?? ''}
          onChange={(e) => onChange(e.target.value)}
          className="w-full px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-primary-500/20 focus:border-primary-500"
        >
          {(campo.opcoes || []).map((opcao) => (
            <option key={opcao.value} value={opcao.value}>
              {opcao.label}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <label className="space-y-1.5 text-xs font-bold text-slate-500">
      <span className="block">{campo.rotulo}</span>
      <input
        type={campo.tipo === 'month' ? 'month' : campo.tipo === 'date' ? 'date' : 'text'}
        value={valor ?? ''}
        onChange={(e) => onChange(e.target.value)}
        className="w-full px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-primary-500/20 focus:border-primary-500"
      />
    </label>
  );
}

function CampoMultiSelect({ rotulo, opcoes = [], valor = [], onChange, textoVazio = 'Todas' }) {
  const [aberto, setAberto] = useState(false);
  const raizRef = useRef(null);
  const selecionadas = Array.isArray(valor) ? valor : (valor ? [valor] : []);

  useEffect(() => {
    if (!aberto) return undefined;
    const aoClicarFora = (evento) => {
      if (raizRef.current && !raizRef.current.contains(evento.target)) setAberto(false);
    };
    const aoTeclar = (evento) => {
      if (evento.key === 'Escape') setAberto(false);
    };
    document.addEventListener('mousedown', aoClicarFora);
    document.addEventListener('keydown', aoTeclar);
    return () => {
      document.removeEventListener('mousedown', aoClicarFora);
      document.removeEventListener('keydown', aoTeclar);
    };
  }, [aberto]);

  const rotuloDe = (valorOpcao) => (
    opcoes.find((opcao) => opcao.valor === valorOpcao)?.rotulo || valorOpcao
  );

  const alternar = (valorOpcao) => {
    const proximas = selecionadas.includes(valorOpcao)
      ? selecionadas.filter((v) => v !== valorOpcao)
      : [...selecionadas, valorOpcao];
    onChange?.(proximas);
  };

  const textoBotao = selecionadas.length === 0
    ? textoVazio
    : selecionadas.length <= 2
      ? selecionadas.map(rotuloDe).join(', ')
      : `${selecionadas.length} selecionadas`;

  return (
    <div ref={raizRef} className="relative space-y-1.5 text-xs font-bold text-slate-500">
      <span className="block">{rotulo}</span>
      <button
        type="button"
        onClick={() => setAberto((atual) => !atual)}
        aria-label={rotulo}
        aria-haspopup="listbox"
        aria-expanded={aberto}
        className="w-full min-h-[42px] px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-primary-500/20 focus:border-primary-500 flex items-center justify-between gap-2 text-left"
      >
        <span className="truncate">{textoBotao}</span>
        <ChevronDown
          size={15}
          className={`shrink-0 text-slate-400 transition-transform ${aberto ? 'rotate-180' : ''}`}
        />
      </button>
      {aberto && (
        <div
          role="group"
          aria-label={`Opções de ${rotulo}`}
          className="absolute z-30 left-0 right-0 mt-1 bg-white border border-slate-200 rounded-xl shadow-lg p-2 space-y-1 max-h-64 overflow-y-auto"
        >
          <div className="flex items-center justify-between gap-2 px-1 pb-1 border-b border-slate-100">
            <button
              type="button"
              onClick={() => onChange?.(opcoes.map((opcao) => opcao.valor))}
              className="text-[11px] font-bold text-primary-700 hover:underline cursor-pointer"
            >
              Selecionar todas
            </button>
            <button
              type="button"
              onClick={() => onChange?.([])}
              className="text-[11px] font-bold text-slate-500 hover:underline cursor-pointer"
            >
              Limpar
            </button>
          </div>
          {opcoes.length === 0 ? (
            <p className="px-2 py-2 text-xs font-medium text-slate-400">Nenhuma categoria disponível.</p>
          ) : opcoes.map((opcao) => (
            <label
              key={opcao.valor}
              className="flex items-center gap-2 px-2 py-2 rounded-lg hover:bg-slate-50 text-sm font-semibold text-slate-700 cursor-pointer"
            >
              <input
                type="checkbox"
                checked={selecionadas.includes(opcao.valor)}
                onChange={() => alternar(opcao.valor)}
                className="w-4 h-4 accent-primary-600"
              />
              <span>{opcao.rotulo}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

function ContasPagarRelatorios({ fornecedores = [], categorias = [], mostrarToast }) {
  const [relatorioId, setRelatorioId] = useState('posicao_aberta');
  const [valores, setValores] = useState(() => valoresPadraoRelatorio('posicao_aberta'));
  const [gerando, setGerando] = useState(null);
  const relatorio = useMemo(() => obterRelatorio(relatorioId), [relatorioId]);

  const selecionarRelatorio = (id) => {
    setRelatorioId(id);
    setValores(valoresPadraoRelatorio(id));
  };

  const alterarCampo = (nome, valor) => {
    setValores((atual) => ({ ...atual, [nome]: valor }));
  };

  const gerar = async (formato) => {
    if (gerando) return;
    const erro = validarParametrosRelatorio(relatorioId, valores);
    if (erro) {
      mostrarToast?.(erro, 'error');
      return;
    }
    setGerando(formato);
    try {
      const caminho = caminhoRelatorio(relatorioId, valores, formato);
      if (formato === 'pdf') {
        const ok = await abrirPdfAutenticado(caminho, mostrarToast);
        if (ok) mostrarToast?.('Relatório PDF gerado com sucesso.');
      } else {
        const ok = await baixarArquivoAutenticado(
          caminho,
          nomeArquivoRelatorio(relatorioId, 'xlsx'),
          mostrarToast,
        );
        if (ok) mostrarToast?.('Relatório XLSX gerado com sucesso.');
      }
    } finally {
      setGerando(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
        <div>
          <h3 className="font-bold text-slate-800 flex items-center gap-2">
            <FileText size={18} className="text-primary-600" />
            Central de Relatórios
          </h3>
          <p className="text-xs text-slate-500 mt-1">
            Escolha o relatório, ajuste os filtros e gere em PDF ou XLSX. Os dados refletem o momento da emissão.
          </p>
        </div>

        {GRUPOS_RELATORIOS.map((grupo) => (
          <div key={grupo} className="space-y-2">
            <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">{grupo}</p>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
              {RELATORIOS_CONTAS_PAGAR.filter((item) => item.grupo === grupo).map((item) => {
                const ativo = item.id === relatorioId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => selecionarRelatorio(item.id)}
                    className={`text-left p-3.5 rounded-xl border transition-all cursor-pointer ${
                      ativo
                        ? 'border-primary-500 bg-primary-50/60 shadow-sm'
                        : 'border-slate-200 bg-white hover:border-primary-200 hover:bg-slate-50'
                    }`}
                  >
                    <p className={`text-sm font-bold ${ativo ? 'text-primary-800' : 'text-slate-800'}`}>
                      {item.titulo}
                    </p>
                    <p className="text-[11px] text-slate-500 mt-1 leading-relaxed">{item.descricao}</p>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {relatorio && (
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-5">
          <div className="flex flex-col md:flex-row md:items-start justify-between gap-3 border-b border-slate-100 pb-4">
            <div>
              <h4 className="font-bold text-slate-800">{relatorio.titulo}</h4>
              <p className="text-xs text-slate-500 mt-1">{relatorio.descricao}</p>
              <p className="text-[11px] text-slate-500 mt-2 flex items-center gap-1.5">
                <CalendarDays size={13} className="text-slate-400" />
                Base de data: <span className="font-semibold text-slate-700">{relatorio.baseData}</span>
              </p>
            </div>
            <div className="flex flex-col sm:flex-row gap-2">
              <button
                type="button"
                onClick={() => gerar('pdf')}
                disabled={Boolean(gerando)}
                className="flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold shadow-md shadow-primary-900/10 transition-all cursor-pointer disabled:opacity-50"
              >
                <FileText size={16} />
                {gerando === 'pdf' ? 'Gerando PDF...' : 'Gerar PDF'}
              </button>
              <button
                type="button"
                onClick={() => gerar('xlsx')}
                disabled={Boolean(gerando)}
                className="flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-sm font-bold border border-slate-200 transition-all cursor-pointer disabled:opacity-50"
              >
                <FileSpreadsheet size={16} />
                {gerando === 'xlsx' ? 'Gerando XLSX...' : 'Gerar XLSX'}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {(relatorio.campos || []).map((campo) => (
              <CampoRelatorio
                key={campo.nome}
                campo={campo}
                valor={valores[campo.nome]}
                onChange={(valor) => alterarCampo(campo.nome, valor)}
              />
            ))}

            <div className="space-y-1.5 text-xs font-bold text-slate-500">
              <span className="block">Fornecedor</span>
              <FornecedorAutocomplete
                key={relatorioId}
                fornecedores={fornecedores}
                value={valores.fornecedor_id ?? ''}
                onChange={(fornecedor) => alterarCampo('fornecedor_id', fornecedor ? String(fornecedor.id) : '')}
                name="relatorio_fornecedor"
                placeholder="Todos os fornecedores — digite nome ou CNPJ"
                className="w-full"
                inputClassName="w-full min-h-[42px] px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 outline-none focus:border-primary-500 focus:ring-2 focus:ring-primary-500/20 disabled:bg-slate-100"
                abrirAoFocar
                mostrarOpcaoTodos
                mostrarLimpar
                reverterSemSelecao
              />
            </div>

            <CampoMultiSelect
              rotulo="Categoria"
              opcoes={categorias.map((categoria) => ({ valor: categoria, rotulo: categoria }))}
              valor={valores.categoria}
              onChange={(valor) => alterarCampo('categoria', valor)}
              textoVazio="Todas"
            />

            <label className="space-y-1.5 text-xs font-bold text-slate-500">
              <span className="block">Tipo de documento</span>
              <select
                value={valores.tipo_documento ?? ''}
                onChange={(e) => alterarCampo('tipo_documento', e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-primary-500/20 focus:border-primary-500"
              >
                <option value="">Todos</option>
                {OPCOES_TIPO_DOCUMENTO.map((opcao) => (
                  <option key={opcao.value} value={opcao.value}>
                    {opcao.label}
                  </option>
                ))}
              </select>
            </label>

            {relatorio.aceitaForma && (
              <label className="space-y-1.5 text-xs font-bold text-slate-500">
                <span className="block">Forma de pagamento</span>
                <select
                  value={valores.forma_pagamento ?? ''}
                  onChange={(e) => alterarCampo('forma_pagamento', e.target.value)}
                  className="w-full px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-primary-500/20 focus:border-primary-500"
                >
                  <option value="">Todas</option>
                  {OPCOES_FORMA_PAGAMENTO.map((opcao) => (
                    <option key={opcao.value} value={opcao.value}>
                      {opcao.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>

          <p className="text-[11px] text-slate-400">
            Query gerada: <code>{montarQueryRelatorio(relatorioId, valores, 'pdf')}</code>
          </p>
        </div>
      )}
    </div>
  );
}

export default ContasPagarRelatorios;
