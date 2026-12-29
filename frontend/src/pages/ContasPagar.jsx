import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Banknote,
  Check,
  ChevronDown,
  ChevronUp,
  Download,
  Edit2,
  FileSpreadsheet,
  FileText,
  Plus,
  Repeat,
  Search,
  Trash2,
  Undo2,
  Upload,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import { API_URL, apiFetch, erroDaResposta } from '../api';
import ModalConfirmacao from '../components/ModalConfirmacao';
import ErroCarregamento from '../components/ErroCarregamento';
import ContasPagarRelatorios from '../components/ContasPagarRelatorios';
import FornecedorAutocomplete from '../components/FornecedorAutocomplete';
import ModalManutencao, { tipoManutencaoDaCategoria } from '../components/manutencao/ModalManutencao';
import { baixarArquivoAutenticado } from '../utils/abrirPdf';
import {
  FORMAS_PAGAMENTO,
  TIPOS_DOCUMENTO,
  calcularPrevisaoBaixa,
  dividirParcelas,
  formatarData,
  formatarDataHora,
  formatarMoeda,
  hojeISO,
  novoIdempotencyKey,
  rotuloFormaPagamento,
  validarParcelas,
  valorLiquidoTitulo,
} from '../utils/contasPagar';
import { nomeArquivoRelatorio } from '../utils/contasPagarRelatorios';

const LIMITE_PAGINA = 50;
const CATEGORIAS_MANUTENCAO = new Set(['MECANICA', 'COMBUSTIVEL', 'BORRACHARIA']);

const FILTROS_INICIAIS = {
  status: 'Em aberto',
  em_atraso: '',
  fornecedor_id: '',
  categoria: '',
  tipo_documento: '',
  vencimento_de: '',
  vencimento_ate: '',
  busca: '',
};

const CONTAS_VAZIAS = {
  vence_hoje: { valor: 0, quantidade: 0 },
  proximos_7_dias: { valor: 0, quantidade: 0 },
  atrasados: { valor: 0, quantidade: 0 },
  pago_no_mes: { valor: 0, quantidade: 0, principal: 0, juros: 0, multa: 0 },
  total_aberto: { valor: 0, quantidade: 0 },
};

function paramsDeFiltros(filtros, extras = {}) {
  const params = new URLSearchParams();
  Object.entries({ ...filtros, ...extras }).forEach(([chave, valor]) => {
    if (chave === 'status' && valor === 'Todos') return;
    if (valor !== '' && valor !== null && valor !== undefined && valor !== false) {
      params.set(chave, valor === true ? 'true' : String(valor));
    }
  });
  return params;
}

function CampoMoeda({ valor, onChange, className, placeholder = 'R$ 0,00', ...props }) {
  const numero = Number(valor);
  const texto = valor === '' || valor === null || valor === undefined || Number.isNaN(numero)
    ? ''
    : formatarMoeda(numero);
  const aoAlterar = (e) => {
    const digitos = String(e.target.value || '').replace(/\D/g, '').slice(0, 15);
    if (!digitos) {
      onChange('');
      return;
    }
    onChange(Math.round(Number(digitos)) / 100);
  };
  return (
    <input
      {...props}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      value={texto}
      onChange={aoAlterar}
      placeholder={placeholder}
      className={className}
    />
  );
}

function BadgeStatusConta({ status, emAtraso }) {
  const cores =
    status === 'Pago'
      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : status === 'Cancelado'
        ? 'bg-slate-100 text-slate-500 border-slate-200'
        : status === 'Parcial'
          ? 'bg-sky-50 text-sky-700 border-sky-200'
          : status === 'Vencido' || emAtraso
            ? 'bg-rose-50 text-rose-700 border-rose-200'
            : 'bg-amber-50 text-amber-700 border-amber-200';
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${cores}`}>
      {status}
      {emAtraso && status !== 'Vencido' && status !== 'Cancelado' && status !== 'Pago' ? ' · atrasado' : ''}
    </span>
  );
}

function ModalTitulo({ dados, fornecedores, categorias, onFechar, onSalvo, showToast, onFornecedorCriado }) {
  const existente = dados?.titulo || null;
  const bloqueado = Boolean(
    existente && (existente.status === 'Cancelado' || existente.tem_baixas || Number(existente.saldo) <= 0),
  );
  const [form, setForm] = useState(() => ({
    fornecedor_id: existente?.fornecedor_id ? String(existente.fornecedor_id) : '',
    fornecedor_nome: existente?.fornecedor_nome || '',
    fornecedor_busca: existente?.fornecedor_nome || '',
    cnpj: existente?.cnpj || '',
    numero_nf: existente?.numero_nf || '',
    data_emissao: existente?.data_emissao ? String(existente.data_emissao).slice(0, 10) : '',
    descricao: existente?.descricao || '',
    categoria: existente?.categoria || '',
    valor_total: existente?.valor_total ?? '',
    desconto: existente?.desconto ?? 0,
    data_vencimento: existente?.data_vencimento ? String(existente.data_vencimento).slice(0, 10) : hojeISO(),
  }));
  const [parcelas, setParcelas] = useState(() => {
    const iniciais = existente?.parcelas?.length
      ? existente.parcelas.map((p) => ({
          numero: p.numero,
          data_vencimento: String(p.data_vencimento).slice(0, 10),
          valor: p.valor,
        }))
      : [
          {
            numero: 1,
            data_vencimento: String(existente?.data_vencimento || hojeISO()).slice(0, 10),
            valor: existente?.valor_total ?? '',
          },
        ];
    return iniciais.length === 1
      ? [{ ...iniciais[0], valor: valorLiquidoTitulo(existente?.valor_total ?? '', existente?.desconto ?? 0) }]
      : iniciais;
  });
  const parcelaUnica = parcelas.length === 1;
  const [quantidadeParcelas, setQuantidadeParcelas] = useState(1);
  const [historico, setHistorico] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [novoFornecedor, setNovoFornecedor] = useState(null);

  useEffect(() => {
    if (!existente?.id) return;
    let ativo = true;
    (async () => {
      try {
        const res = await apiFetch(`${API_URL}/contas-pagar/${existente.id}/historico`);
        if (res.ok && ativo) setHistorico(await res.json());
      } catch {
        if (ativo) setHistorico([]);
      }
    })();
    return () => {
      ativo = false;
    };
  }, [existente?.id]);

  const alterar = (campo, valor) => {
    setForm((atual) => ({ ...atual, [campo]: valor }));
    if ((campo === 'valor_total' || campo === 'desconto') && parcelas.length === 1) {
      const total = campo === 'valor_total' ? valor : form.valor_total;
      const desconto = campo === 'desconto' ? valor : form.desconto;
      setParcelas((atuais) =>
        atuais.length === 1
          ? [{ ...atuais[0], valor: valorLiquidoTitulo(total, desconto) }]
          : atuais,
      );
    }
  };

  const gerarParcelas = () => {
    const valorTotal = Number(form.valor_total) || 0;
    const desconto = Number(form.desconto) || 0;
    if (!(valorTotal > 0)) {
      showToast('Informe o valor total antes de gerar as parcelas.', 'error');
      return;
    }
    if (!form.data_vencimento) {
      showToast('Informe a data de vencimento.', 'error');
      return;
    }
    const qtd = Math.max(1, Math.min(120, Math.trunc(Number(quantidadeParcelas) || 1)));
    setParcelas(dividirParcelas(valorTotal, desconto, qtd, form.data_vencimento));
  };

  const editarParcela = (indice, campo, valor) => {
    if (parcelaUnica && campo === 'valor') return;
    setParcelas((atuais) => atuais.map((p, i) => (i === indice ? { ...p, [campo]: valor } : p)));
  };

  const adicionarParcela = () => {
    setParcelas((atuais) => {
      const ultima = atuais[atuais.length - 1];
      const proximaData = ultima?.data_vencimento
        ? dividirParcelas(1, 0, 2, ultima.data_vencimento)[1].data_vencimento
        : hojeISO();
      return [...atuais, { numero: atuais.length + 1, data_vencimento: proximaData, valor: '' }];
    });
  };

  const removerParcela = (indice) => {
    setParcelas((atuais) => {
      const restantes = atuais.filter((_, i) => i !== indice).map((p, i) => ({ ...p, numero: i + 1 }));
      if (restantes.length === 1) {
        return [
          {
            ...restantes[0],
            valor: valorLiquidoTitulo(form.valor_total, form.desconto),
          },
        ];
      }
      return restantes;
    });
  };

  const aplicarFornecedor = (fornecedor, texto = '') => {
    setForm((atual) => ({
      ...atual,
      fornecedor_id: fornecedor ? String(fornecedor.id) : '',
      fornecedor_nome: fornecedor ? fornecedor.nome : '',
      cnpj: fornecedor ? fornecedor.cpf_cnpj || '' : '',
      fornecedor_busca: fornecedor ? fornecedor.nome : texto || '',
    }));
  };

  const salvarNovoFornecedor = async () => {
    if (!novoFornecedor?.nome?.trim()) {
      showToast('Informe o nome do fornecedor.', 'error');
      return;
    }
    try {
      const res = await apiFetch(`${API_URL}/contas-pagar/fornecedores/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          nome: novoFornecedor.nome.trim(),
          cpf_cnpj: novoFornecedor.cpf_cnpj?.trim() || null,
        }),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao criar fornecedor.'), 'error');
        return;
      }
      aplicarFornecedor(corpo, corpo.nome);
      setNovoFornecedor(null);
      onFornecedorCriado?.();
      showToast('Fornecedor cadastrado e selecionado.');
    } catch {
      showToast('Erro de conexão ao criar fornecedor.', 'error');
    }
  };

  const salvar = async (e) => {
    e.preventDefault();
    if (bloqueado) return;
    if (!form.fornecedor_id) {
      showToast('Selecione um fornecedor da lista ou cadastre com + Novo fornecedor.', 'error');
      return;
    }
    const valorTotal = Number(form.valor_total) || 0;
    const desconto = Number(form.desconto) || 0;
    const parcelasEfetivas = parcelaUnica
      ? parcelas.map((p) => ({ ...p, valor: valorLiquidoTitulo(valorTotal, desconto) }))
      : parcelas;
    const erroParcelas = validarParcelas(parcelasEfetivas, valorTotal, desconto);
    if (erroParcelas) {
      showToast(erroParcelas, 'error');
      return;
    }
    const payload = {
      fornecedor_id: Number(form.fornecedor_id),
      fornecedor_nome: null,
      cnpj: null,
      numero_nf: form.numero_nf.trim() || null,
      data_emissao: form.data_emissao || null,
      descricao: form.descricao.trim() || null,
      categoria: form.categoria.trim() || null,
      valor_total: valorTotal,
      desconto,
      data_vencimento: parcelasEfetivas[0]?.data_vencimento || form.data_vencimento,
      parcelas: parcelasEfetivas.map((p, i) => ({
        numero: i + 1,
        data_vencimento: p.data_vencimento,
        valor: Number(p.valor) || 0,
      })),
    };
    try {
      setSubmitting(true);
      const url = existente?.id ? `${API_URL}/contas-pagar/${existente.id}` : `${API_URL}/contas-pagar/`;
      const res = await apiFetch(url, {
        method: existente?.id ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao salvar título.'), 'error');
        return;
      }
      const criado = !existente?.id;
      showToast(criado ? `Título ${corpo.codigo} criado com sucesso.` : 'Título atualizado com sucesso.');
      onSalvo?.(corpo, { criado });
      onFechar?.();
    } catch {
      showToast('Erro de conexão ao salvar título.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[70] p-3 overflow-y-auto">
      <div className="bg-white rounded-2xl shadow-2xl max-w-3xl w-full border border-slate-100 my-6">
        <div className="bg-slate-900 text-white p-4 px-5 flex items-center justify-between rounded-t-2xl">
          <div>
            <h3 className="font-bold text-base flex items-center gap-2">
              <FileText size={18} className="text-primary-300" />
              {existente ? `Título ${existente.codigo}` : 'Novo título a pagar'}
            </h3>
            {existente && (
              <p className="text-[11px] text-slate-300 mt-1">
                {existente.fornecedor_nome || 'Sem fornecedor'} · {formatarMoeda(existente.saldo)} em aberto
              </p>
            )}
          </div>
          <button type="button" onClick={onFechar} className="p-1 text-slate-400 hover:text-white cursor-pointer">
            <X size={20} />
          </button>
        </div>

        <form onSubmit={salvar} className="p-5 space-y-5 max-h-[82vh] overflow-y-auto">
          {bloqueado && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs font-semibold text-amber-800">
              {existente?.status === 'Cancelado'
                ? 'Título cancelado: somente visualização e histórico.'
                : 'Título com baixa ou já quitado: edição e cancelamento bloqueados. Estorne as baixas para alterar.'}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Fornecedor *</label>
              <div className="flex gap-2">
                <div className="flex-1 min-w-0">
                  <FornecedorAutocomplete
                    fornecedores={fornecedores}
                    value={form.fornecedor_id}
                    disabled={bloqueado}
                    onChange={aplicarFornecedor}
                  />
                </div>
                {!bloqueado && (
                  <button
                    type="button"
                    onClick={() =>
                      setNovoFornecedor({ nome: form.fornecedor_busca?.trim() || '', cpf_cnpj: '' })
                    }
                    className="shrink-0 px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-bold text-slate-700 cursor-pointer"
                    title="Cadastrar novo fornecedor"
                  >
                    + Novo
                  </button>
                )}
              </div>
            </div>
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Número da NF / documento</label>
              <input
                type="text"
                value={form.numero_nf}
                onChange={(e) => alterar('numero_nf', e.target.value)}
                disabled={bloqueado}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm disabled:bg-slate-100"
              />
            </div>
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Data de emissão</label>
              <input
                type="date"
                value={form.data_emissao}
                onChange={(e) => alterar('data_emissao', e.target.value)}
                disabled={bloqueado}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm disabled:bg-slate-100"
              />
            </div>
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Categoria</label>
              <select
                value={form.categoria}
                onChange={(e) => alterar('categoria', e.target.value)}
                disabled={bloqueado}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white disabled:bg-slate-100"
              >
                <option value="">Sem categoria</option>
                {form.categoria && !categorias.includes(form.categoria) && (
                  <option value={form.categoria}>{form.categoria} (legado)</option>
                )}
                {categorias.map((categoria) => (
                  <option key={categoria} value={categoria}>
                    {categoria}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Valor total *</label>
              <CampoMoeda
                name="valor_total"
                valor={form.valor_total}
                onChange={(valor) => alterar('valor_total', valor)}
                disabled={bloqueado}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-bold disabled:bg-slate-100"
              />
            </div>
            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-600">Desconto</label>
              <CampoMoeda
                name="desconto"
                valor={form.desconto}
                onChange={(valor) => alterar('desconto', valor)}
                disabled={bloqueado}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm disabled:bg-slate-100"
              />
            </div>
          </div>

          {novoFornecedor && (
            <div className="p-4 rounded-xl border border-primary-100 bg-primary-50/40 space-y-3">
              <p className="text-xs font-bold text-primary-800">Cadastro rápido de fornecedor</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <input
                  type="text"
                  placeholder="Nome do fornecedor *"
                  value={novoFornecedor.nome}
                  onChange={(e) => setNovoFornecedor((atual) => ({ ...atual, nome: e.target.value }))}
                  className="px-3 py-2.5 border border-slate-200 rounded-xl text-sm bg-white"
                />
                <input
                  type="text"
                  placeholder="CNPJ/CPF"
                  value={novoFornecedor.cpf_cnpj}
                  onChange={(e) => setNovoFornecedor((atual) => ({ ...atual, cpf_cnpj: e.target.value }))}
                  className="px-3 py-2.5 border border-slate-200 rounded-xl text-sm bg-white"
                />
              </div>
              <div className="flex gap-2 justify-end">
                <button
                  type="button"
                  onClick={() => setNovoFornecedor(null)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 bg-white cursor-pointer"
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  onClick={salvarNovoFornecedor}
                  className="px-3 py-2 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-xs font-bold cursor-pointer"
                >
                  Salvar fornecedor
                </button>
              </div>
            </div>
          )}

          <div className="border-t border-slate-100 pt-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <p className="text-sm font-bold text-slate-800">Parcelas</p>
              {!bloqueado && (
                <div className="flex flex-wrap items-center gap-2">
                  <label className="text-xs font-semibold text-slate-500">Vencimento inicial</label>
                  <input
                    type="date"
                    value={form.data_vencimento}
                    onChange={(e) => {
                      alterar('data_vencimento', e.target.value);
                      setParcelas((atuais) => atuais.map((p, i) => (i === 0 ? { ...p, data_vencimento: e.target.value } : p)));
                    }}
                    className="px-2.5 py-2 border border-slate-200 rounded-xl text-xs"
                  />
                  <input
                    type="number"
                    min="1"
                    max="120"
                    name="quantidade_parcelas"
                    value={quantidadeParcelas}
                    onChange={(e) => setQuantidadeParcelas(e.target.value)}
                    className="w-20 px-2.5 py-2 border border-slate-200 rounded-xl text-xs"
                  />
                  <button
                    type="button"
                    onClick={gerarParcelas}
                    className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-200 text-xs font-bold text-slate-700 cursor-pointer"
                  >
                    Gerar parcelas
                  </button>
                  <button
                    type="button"
                    onClick={adicionarParcela}
                    className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-200 text-xs font-bold text-slate-700 cursor-pointer"
                  >
                    + Parcela
                  </button>
                </div>
              )}
            </div>

            <div className="space-y-2">
              {parcelas.map((parcela, indice) => (
                <div key={indice} className="grid grid-cols-12 gap-2 items-center bg-slate-50 border border-slate-100 rounded-xl p-2.5">
                  <span className="col-span-2 sm:col-span-1 text-xs font-bold text-slate-500 text-center">
                    {indice + 1}
                  </span>
                  <input
                    type="date"
                    value={parcela.data_vencimento}
                    onChange={(e) => editarParcela(indice, 'data_vencimento', e.target.value)}
                    disabled={bloqueado}
                    className="col-span-6 sm:col-span-4 px-2.5 py-2 border border-slate-200 rounded-lg text-xs bg-white disabled:bg-slate-100"
                  />
                  <CampoMoeda
                    valor={parcelaUnica ? valorLiquidoTitulo(form.valor_total, form.desconto) : parcela.valor}
                    onChange={(valor) => editarParcela(indice, 'valor', valor)}
                    disabled={bloqueado || parcelaUnica}
                    readOnly={parcelaUnica}
                    title={
                      parcelaUnica
                        ? 'Valor calculado automaticamente: valor total menos desconto'
                        : 'Valor da parcela'
                    }
                    className={`col-span-3 sm:col-span-3 min-w-0 px-2.5 py-2 border border-slate-200 rounded-lg text-xs font-bold disabled:bg-slate-100 ${
                      parcelaUnica ? 'bg-slate-100 text-slate-500 cursor-not-allowed' : 'bg-white'
                    }`}
                  />
                  {!bloqueado && (
                    <button
                      type="button"
                      onClick={() => removerParcela(indice)}
                      disabled={parcelas.length <= 1}
                      className="col-span-1 justify-self-center p-2 text-slate-400 hover:text-rose-600 disabled:opacity-30 cursor-pointer"
                      title="Remover parcela"
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              ))}
            </div>
            {parcelaUnica && !bloqueado && (
              <p className="text-[11px] text-slate-400">
                Com uma única parcela, o valor é calculado automaticamente pelo valor total menos o desconto.
              </p>
            )}
          </div>

          {existente?.id && (
            <div className="border-t border-slate-100 pt-4 space-y-2">
              <p className="text-xs font-bold text-slate-500 uppercase tracking-wider">Histórico do título</p>
              {historico.length === 0 ? (
                <p className="text-xs text-slate-400">Nenhum registro de histórico.</p>
              ) : (
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {historico.map((item) => (
                    <div key={item.id} className="text-xs border-l-2 border-slate-200 pl-3 py-1">
                      <p className="font-bold text-slate-700">
                        {item.acao} <span className="font-normal text-slate-400">· {formatarDataHora(item.created_at)}</span>
                      </p>
                      <p className="text-slate-500">{item.detalhes || '-'}</p>
                      <p className="text-[10px] text-slate-400">{item.usuario || '-'}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
            <button
              type="button"
              onClick={onFechar}
              className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
            >
              {bloqueado ? 'Fechar' : 'Cancelar'}
            </button>
            {!bloqueado && (
              <button
                type="submit"
                disabled={submitting}
                className="px-5 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold shadow-md shadow-primary-900/10 cursor-pointer disabled:opacity-50 flex items-center gap-2"
              >
                {submitting ? 'Salvando...' : existente ? 'Salvar alterações' : 'Criar título'}
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}

function ModalBaixa({ dados, onFechar, onSalvo, showToast }) {
  const { titulo, parcela, baixa } = dados;
  const editando = Boolean(baixa);
  const saldoDisponivel = useMemo(() => {
    const saldoAtual = Number(parcela.saldo) || 0;
    if (!editando) return saldoAtual;
    return Math.max(0, Math.round((saldoAtual + (Number(baixa.valor_pago) || 0) + (Number(baixa.desconto) || 0)) * 100) / 100);
  }, [baixa, editando, parcela.saldo]);
  const [form, setForm] = useState(() => ({
    data_pagamento: baixa?.data_pagamento ? String(baixa.data_pagamento).slice(0, 10) : hojeISO(),
    valor_pago: baixa?.valor_pago ?? saldoDisponivel,
    juros: baixa?.juros ?? 0,
    multa: baixa?.multa ?? 0,
    desconto: baixa?.desconto ?? 0,
    forma_pagamento: baixa?.forma_pagamento || 'pix',
    tipo_documento: baixa ? baixa.tipo_documento || titulo?.tipo_documento || '' : '',
    observacao: baixa?.observacao || '',
  }));
  const [chave] = useState(() => novoIdempotencyKey());
  const [submitting, setSubmitting] = useState(false);
  const previsao = useMemo(
    () =>
      calcularPrevisaoBaixa({
        saldo: saldoDisponivel,
        valorPago: form.valor_pago,
        juros: form.juros,
        multa: form.multa,
        desconto: form.desconto,
      }),
    [form, saldoDisponivel],
  );

  const alterar = (campo, valor) => setForm((atual) => ({ ...atual, [campo]: valor }));

  const salvar = async (e) => {
    e.preventDefault();
    if (previsao.erro) {
      showToast(previsao.erro, 'error');
      return;
    }
    if (!form.tipo_documento) {
      showToast('Selecione o tipo de documento.', 'error');
      return;
    }
    try {
      setSubmitting(true);
      const payload = {
        data_pagamento: form.data_pagamento,
        valor_pago: Number(form.valor_pago) || 0,
        juros: Number(form.juros) || 0,
        multa: Number(form.multa) || 0,
        desconto: Number(form.desconto) || 0,
        forma_pagamento: form.forma_pagamento || null,
        tipo_documento: form.tipo_documento,
        observacao: form.observacao.trim() || null,
      };
      const url = editando ? `${API_URL}/contas-pagar/baixas/${baixa.id}` : `${API_URL}/contas-pagar/${titulo.id}/baixas`;
      const body = editando ? payload : { ...payload, parcela_id: parcela.id, idempotency_key: chave };
      const res = await apiFetch(url, {
        method: editando ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao salvar baixa.'), 'error');
        return;
      }
      showToast(editando ? 'Baixa atualizada com sucesso.' : 'Baixa registrada e comprovante gerado.');
      onSalvo?.();
      onFechar?.();
    } catch {
      showToast('Erro de conexão ao salvar baixa.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-lg w-full border border-slate-100">
        <div className="bg-slate-900 text-white p-4 px-5 rounded-t-2xl flex items-center justify-between">
          <h3 className="font-bold text-base flex items-center gap-2">
            <Banknote size={18} className="text-emerald-300" />
            {editando ? 'Editar baixa' : 'Baixar parcela'}
          </h3>
          <button type="button" onClick={onFechar} className="p-1 text-slate-400 hover:text-white cursor-pointer">
            <X size={20} />
          </button>
        </div>
        <form onSubmit={salvar} className="p-5 space-y-4">
          <p className="text-xs text-slate-500">
            {titulo.codigo} · parcela {parcela.numero}/{titulo.quantidade_parcelas || titulo.parcelas?.length} · saldo{' '}
            <span className="font-bold text-slate-700">{formatarMoeda(saldoDisponivel)}</span>
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Data do pagamento *
              <input
                type="date"
                value={form.data_pagamento}
                onChange={(e) => alterar('data_pagamento', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Valor pago (principal) *
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.valor_pago}
                onChange={(e) => alterar('valor_pago', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-bold"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Juros
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.juros}
                onChange={(e) => alterar('juros', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Multa
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.multa}
                onChange={(e) => alterar('multa', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Desconto
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.desconto}
                onChange={(e) => alterar('desconto', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Forma de pagamento
              <select
                value={form.forma_pagamento}
                onChange={(e) => alterar('forma_pagamento', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white"
              >
                {FORMAS_PAGAMENTO.map((forma) => (
                  <option key={forma.value} value={forma.value}>
                    {forma.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Tipo do documento *
              <select
                value={form.tipo_documento}
                onChange={(e) => alterar('tipo_documento', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white"
              >
                <option value="">Selecione...</option>
                {TIPOS_DOCUMENTO.map((tipo) => (
                  <option key={tipo} value={tipo}>
                    {tipo}
                  </option>
                ))}
              </select>
              <span className="block text-[10px] font-medium text-slate-400">
                Define o tipo do comprovante gerado.
              </span>
            </label>
          </div>
          <label className="space-y-1.5 text-xs font-bold text-slate-600 block">
            Observação
            <textarea
              rows={2}
              value={form.observacao}
              onChange={(e) => alterar('observacao', e.target.value)}
              className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm resize-none"
            />
          </label>
          <div className={`p-3 rounded-xl border text-xs font-semibold ${previsao.erro ? 'bg-rose-50 border-rose-200 text-rose-700' : 'bg-emerald-50 border-emerald-200 text-emerald-800'}`}>
            {previsao.erro ? (
              previsao.erro
            ) : (
              <div className="flex flex-wrap gap-x-5 gap-y-1">
                <span>Saldo restante: <b>{formatarMoeda(previsao.saldoRestante)}</b></span>
                <span>Desembolso total: <b>{formatarMoeda(previsao.desembolso)}</b></span>
              </div>
            )}
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onFechar} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">
              Cancelar
            </button>
            <button
              type="submit"
              disabled={submitting || Boolean(previsao.erro)}
              className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold shadow-md cursor-pointer disabled:opacity-50"
            >
              {submitting ? 'Salvando...' : editando ? 'Salvar baixa' : 'Confirmar baixa'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function ModalBaixaMassa({ itens, onFechar, onSalvo, showToast }) {
  const [form, setForm] = useState({
    data_pagamento: hojeISO(),
    forma_pagamento: 'pix',
    tipo_documento: '',
    observacao: '',
  });
  const [linhas, setLinhas] = useState(() =>
    itens.map(({ titulo, parcela }) => ({
      parcela_id: parcela.id,
      titulo,
      parcela,
      valor_pago: parcela.saldo,
      juros: 0,
      multa: 0,
      desconto: 0,
    })),
  );
  const [chave] = useState(() => novoIdempotencyKey());
  const [submitting, setSubmitting] = useState(false);
  const previsoes = useMemo(
    () =>
      linhas.map((linha) =>
        calcularPrevisaoBaixa({
          saldo: linha.parcela.saldo,
          valorPago: linha.valor_pago,
          juros: linha.juros,
          multa: linha.multa,
          desconto: linha.desconto,
        }),
      ),
    [linhas],
  );
  const erro = previsoes.find((p) => p.erro)?.erro || null;
  const totalPago = linhas.reduce(
    (total, linha, indice) => total + (previsoes[indice]?.erro ? 0 : Number(linha.valor_pago) || 0),
    0,
  );
  const totalDesembolso = previsoes.reduce((total, p) => total + (Number(p.desembolso) || 0), 0);

  const alterarLinha = (indice, campo, valor) => {
    setLinhas((atuais) => atuais.map((linha, i) => (i === indice ? { ...linha, [campo]: valor } : linha)));
  };

  const salvar = async (e) => {
    e.preventDefault();
    if (erro) {
      showToast(erro, 'error');
      return;
    }
    if (!form.tipo_documento) {
      showToast('Selecione o tipo de documento.', 'error');
      return;
    }
    try {
      setSubmitting(true);
      const payload = {
        idempotency_key: chave,
        data_pagamento: form.data_pagamento,
        forma_pagamento: form.forma_pagamento || null,
        tipo_documento: form.tipo_documento,
        observacao: form.observacao.trim() || null,
        itens: linhas.map((linha) => ({
          parcela_id: linha.parcela_id,
          valor_pago: Number(linha.valor_pago) || 0,
          juros: Number(linha.juros) || 0,
          multa: Number(linha.multa) || 0,
          desconto: Number(linha.desconto) || 0,
        })),
      };
      const res = await apiFetch(`${API_URL}/contas-pagar/baixas/lote`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao baixar lote.'), 'error');
        return;
      }
      showToast(`${corpo.quantidade} baixa(s) e comprovante(s) gerados.`);
      onSalvo?.(corpo);
      onFechar?.();
    } catch {
      showToast('Erro de conexão ao baixar lote.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-3 overflow-y-auto">
      <div className="bg-white rounded-2xl shadow-2xl max-w-4xl w-full border border-slate-100 my-6">
        <div className="bg-slate-900 text-white p-4 px-5 rounded-t-2xl flex items-center justify-between">
          <h3 className="font-bold text-base flex items-center gap-2">
            <Banknote size={18} className="text-emerald-300" />
            Baixa em lote ({linhas.length})
          </h3>
          <button type="button" onClick={onFechar} className="p-1 text-slate-400 hover:text-white cursor-pointer">
            <X size={20} />
          </button>
        </div>
        <form onSubmit={salvar} className="p-5 space-y-4 max-h-[82vh] overflow-y-auto">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Data do pagamento *
              <input
                type="date"
                value={form.data_pagamento}
                onChange={(e) => setForm((atual) => ({ ...atual, data_pagamento: e.target.value }))}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Forma de pagamento
              <select
                value={form.forma_pagamento}
                onChange={(e) => setForm((atual) => ({ ...atual, forma_pagamento: e.target.value }))}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white"
              >
                {FORMAS_PAGAMENTO.map((forma) => (
                  <option key={forma.value} value={forma.value}>
                    {forma.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Tipo do documento *
              <select
                value={form.tipo_documento}
                onChange={(e) => setForm((atual) => ({ ...atual, tipo_documento: e.target.value }))}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white"
              >
                <option value="">Selecione...</option>
                {TIPOS_DOCUMENTO.map((tipo) => (
                  <option key={tipo} value={tipo}>
                    {tipo}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5 text-xs font-bold text-slate-600">
              Observação
              <input
                type="text"
                value={form.observacao}
                onChange={(e) => setForm((atual) => ({ ...atual, observacao: e.target.value }))}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
          </div>

          <div className="overflow-x-auto border border-slate-100 rounded-xl">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-400 font-bold uppercase text-[10px]">
                <tr>
                  <th className="p-2.5">Título / parcela</th>
                  <th className="p-2.5">Saldo</th>
                  <th className="p-2.5">Valor pago</th>
                  <th className="p-2.5">Juros</th>
                  <th className="p-2.5">Multa</th>
                  <th className="p-2.5">Desconto</th>
                  <th className="p-2.5">Descrição</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {linhas.map((linha, indice) => (
                  <tr key={linha.parcela_id}>
                    <td className="p-2.5">
                      <p className="font-bold text-slate-800">{linha.titulo.codigo}</p>
                      <p className="text-slate-500">
                        {linha.titulo.fornecedor_nome} · {linha.parcela.numero}/{linha.titulo.quantidade_parcelas || linha.titulo.parcelas?.length}
                      </p>
                    </td>
                    <td className="p-2.5 font-semibold text-slate-700">{formatarMoeda(linha.parcela.saldo)}</td>
                    {['valor_pago', 'juros', 'multa', 'desconto'].map((campo) => (
                      <td key={campo} className="p-2.5">
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={linha[campo]}
                          onChange={(e) => alterarLinha(indice, campo, e.target.value)}
                          className="w-24 px-2 py-1.5 border border-slate-200 rounded-lg text-xs font-semibold"
                        />
                      </td>
                    ))}
                    <td className="p-2.5 text-slate-500">
                      {previsoes[indice]?.erro ? (
                        <span className="text-rose-600 font-semibold">{previsoes[indice].erro}</span>
                      ) : (
                        `Restante: ${formatarMoeda(previsoes[indice].saldoRestante)}`
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className={`p-3 rounded-xl border text-xs font-semibold flex flex-wrap gap-x-5 gap-y-1 ${erro ? 'bg-rose-50 border-rose-200 text-rose-700' : 'bg-emerald-50 border-emerald-200 text-emerald-800'}`}>
            {erro ? (
              erro
            ) : (
              <>
                <span>Total principal: <b>{formatarMoeda(totalPago)}</b></span>
                <span>Desembolso total: <b>{formatarMoeda(totalDesembolso)}</b></span>
              </>
            )}
          </div>

          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onFechar} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">
              Cancelar
            </button>
            <button
              type="submit"
              disabled={submitting || Boolean(erro)}
              className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold shadow-md cursor-pointer disabled:opacity-50"
            >
              {submitting ? 'Salvando...' : `Confirmar baixa de ${linhas.length}`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function ModalCancelamento({ dados, podeManutencao = false, onFechar, onConfirmado, showToast }) {
  const [motivo, setMotivo] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [vinculadas, setVinculadas] = useState([]);
  const [carregandoVinculadas, setCarregandoVinculadas] = useState(false);
  const [erroVinculadas, setErroVinculadas] = useState('');
  const [excluirManutencoes, setExcluirManutencoes] = useState(true);

  useEffect(() => {
    const id = dados?.titulo?.id;
    if (!podeManutencao || !id) {
      setVinculadas([]);
      setCarregandoVinculadas(false);
      setErroVinculadas('');
      return undefined;
    }
    let ativo = true;
    setCarregandoVinculadas(true);
    setErroVinculadas('');
    apiFetch(`${API_URL}/manutencao/manutencoes?conta_pagar_id=${id}`)
      .then(async (res) => {
        if (!res.ok) throw new Error('falha');
        const lista = await res.json();
        if (ativo) setVinculadas(Array.isArray(lista) ? lista : []);
      })
      .catch(() => {
        if (ativo) {
          setVinculadas([]);
          setErroVinculadas('Não foi possível verificar as manutenções vinculadas.');
        }
      })
      .finally(() => {
        if (ativo) setCarregandoVinculadas(false);
      });
    return () => { ativo = false; };
  }, [dados?.titulo?.id, podeManutencao]);

  const confirmar = async () => {
    if (!motivo.trim()) {
      showToast('Informe o motivo do cancelamento.', 'error');
      return;
    }
    try {
      setSubmitting(true);
      const payload = { motivo: motivo.trim(), excluir_manutencoes: podeManutencao && excluirManutencoes };
      const res = await apiFetch(`${API_URL}/contas-pagar/${dados.titulo.id}`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao cancelar título.'), 'error');
        return;
      }
      const excluidas = Number(corpo?.manutencoes_excluidas) || 0;
      showToast(
        excluidas > 0
          ? `Título cancelado e ${excluidas} manutenção(ões) vinculada(s) excluída(s).`
          : 'Título cancelado. O histórico foi preservado.',
      );
      onConfirmado?.();
      onFechar?.();
    } catch {
      showToast('Erro de conexão ao cancelar título.', 'error');
    } finally {
      setSubmitting(false);
    }
  };
  const mostrarOpcaoExcluir = podeManutencao && (vinculadas.length > 0 || Boolean(erroVinculadas));
  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-md w-full border border-slate-100 p-5 space-y-4">
        <h3 className="font-bold text-slate-800">Cancelar título {dados.titulo.codigo}?</h3>
        <p className="text-xs text-slate-500">O título sai dos totais, mas permanece no histórico.</p>
        {podeManutencao && carregandoVinculadas && (
          <p className="text-xs font-semibold text-slate-400">Verificando manutenções vinculadas...</p>
        )}
        {mostrarOpcaoExcluir && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 space-y-2 text-xs text-amber-900">
            {vinculadas.length > 0 ? (
              <>
                <p className="font-bold">
                  Este título gerou {vinculadas.length} manutenção(ões) na frota:
                </p>
                <div className="max-h-28 overflow-y-auto space-y-1 text-[11px]">
                  {vinculadas.map((v) => (
                    <p key={v.id}>
                      • {v.tipo} — {v.veiculo_modelo || `Veículo #${v.veiculo_id}`}
                      {v.veiculo_placa ? ` (${v.veiculo_placa})` : ''} — {formatarData(v.data_servico)}
                    </p>
                  ))}
                </div>
              </>
            ) : (
              <p className="font-semibold">{erroVinculadas}</p>
            )}
            <label className="flex items-start gap-2 font-semibold cursor-pointer">
              <input
                type="checkbox"
                checked={excluirManutencoes}
                onChange={(e) => setExcluirManutencoes(e.target.checked)}
                className="mt-0.5 w-4 h-4 accent-amber-600"
              />
              <span>
                {vinculadas.length > 0
                  ? 'Excluir também a(s) manutenção(ões) vinculada(s)'
                  : 'Excluir também eventuais manutenções vinculadas'}
              </span>
            </label>
          </div>
        )}
        <textarea
          rows={3}
          value={motivo}
          onChange={(e) => setMotivo(e.target.value)}
          placeholder="Motivo do cancelamento *"
          className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm resize-none"
        />
        <div className="flex justify-end gap-3">
          <button type="button" onClick={onFechar} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">
            Voltar
          </button>
          <button
            type="button"
            onClick={confirmar}
            disabled={submitting || carregandoVinculadas}
            className="px-5 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-sm font-bold cursor-pointer disabled:opacity-50"
          >
            {submitting ? 'Cancelando...' : 'Confirmar cancelamento'}
          </button>
        </div>
      </div>
    </div>
  );
}

function AbaFornecedores({ fornecedores, onRecarregar, showToast }) {
  const [busca, setBusca] = useState('');
  const [modal, setModal] = useState(null);
  const [excluindo, setExcluindo] = useState(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);
  const filtrados = fornecedores.filter((f) => {
    const termo = busca.trim().toLowerCase();
    if (!termo) return true;
    return String(f.nome || '').toLowerCase().includes(termo) || String(f.cpf_cnpj || '').includes(termo);
  });
  const excluir = async () => {
    if (!excluindo) return;
    try {
      setExcluindoLoading(true);
      const res = await apiFetch(`${API_URL}/contas-pagar/fornecedores/${excluindo.id}`, { method: 'DELETE' });
      if (!res.ok) {
        showToast(erroDaResposta(await res.json().catch(() => null), 'Erro ao excluir fornecedor.'), 'error');
        return;
      }
      showToast('Fornecedor excluído.');
      setExcluindo(null);
      onRecarregar?.();
    } catch {
      showToast('Erro de conexão ao excluir fornecedor.', 'error');
    } finally {
      setExcluindoLoading(false);
    }
  };
  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row gap-3 justify-between bg-white p-4 rounded-2xl border border-slate-100 shadow-sm">
        <div className="relative w-full sm:w-96">
          <Search size={17} className="absolute left-3 top-3 text-slate-400" />
          <input
            type="text"
            placeholder="Buscar por nome ou CNPJ..."
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm"
          />
        </div>
        <button type="button" onClick={() => setModal({ fornecedor: null })} className="flex items-center justify-center gap-2 px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white rounded-xl text-sm font-bold cursor-pointer">
          <Plus size={17} /> Novo fornecedor
        </button>
      </div>
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        {filtrados.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-400">Nenhum fornecedor encontrado.</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {filtrados.map((fornecedor) => (
              <div key={fornecedor.id} className="p-4 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-bold text-slate-800 text-sm">{fornecedor.nome}</p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {fornecedor.cpf_cnpj || 'Sem CNPJ/CPF'} · {fornecedor.telefone || 'Sem telefone'} · {fornecedor.email || 'Sem e-mail'}
                  </p>
                  {fornecedor.observacao && <p className="text-xs text-slate-400 mt-1">{fornecedor.observacao}</p>}
                </div>
                <div className="flex gap-2 shrink-0">
                  <button type="button" onClick={() => setModal({ fornecedor })} className="w-10 h-10 flex items-center justify-center rounded-lg bg-slate-50 hover:bg-amber-50 text-slate-500 hover:text-amber-700 border border-slate-100 cursor-pointer" title="Editar">
                    <Edit2 size={15} />
                  </button>
                  <button type="button" onClick={() => setExcluindo(fornecedor)} className="w-10 h-10 flex items-center justify-center rounded-lg bg-slate-50 hover:bg-rose-50 text-slate-500 hover:text-rose-700 border border-slate-100 cursor-pointer" title="Excluir">
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      {modal && (
        <ModalFornecedor
          fornecedor={modal.fornecedor}
          onFechar={() => setModal(null)}
          onSalvo={() => { setModal(null); onRecarregar?.(); }}
          showToast={showToast}
        />
      )}
      <ModalConfirmacao
        aberto={Boolean(excluindo)}
        titulo="Excluir fornecedor"
        mensagem={`Excluir ${excluindo?.nome || ''}? Os títulos já lançados mantêm o histórico do fornecedor.`}
        loading={excluindoLoading}
        onConfirmar={excluir}
        onCancelar={() => setExcluindo(null)}
      />
    </div>
  );
}

function ModalFornecedor({ fornecedor, onFechar, onSalvo, showToast }) {
  const [form, setForm] = useState({
    nome: fornecedor?.nome || '',
    cpf_cnpj: fornecedor?.cpf_cnpj || '',
    telefone: fornecedor?.telefone || '',
    email: fornecedor?.email || '',
    observacao: fornecedor?.observacao || '',
  });
  const [submitting, setSubmitting] = useState(false);
  const alterar = (campo, valor) => setForm((atual) => ({ ...atual, [campo]: valor }));
  const salvar = async (e) => {
    e.preventDefault();
    if (!form.nome.trim()) {
      showToast('Informe o nome do fornecedor.', 'error');
      return;
    }
    try {
      setSubmitting(true);
      const url = fornecedor?.id ? `${API_URL}/contas-pagar/fornecedores/${fornecedor.id}` : `${API_URL}/contas-pagar/fornecedores/`;
      const res = await apiFetch(url, {
        method: fornecedor?.id ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          nome: form.nome.trim(),
          cpf_cnpj: form.cpf_cnpj.trim() || null,
          telefone: form.telefone.trim() || null,
          email: form.email.trim() || null,
          observacao: form.observacao.trim() || null,
        }),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao salvar fornecedor.'), 'error');
        return;
      }
      showToast(fornecedor?.id ? 'Fornecedor atualizado.' : 'Fornecedor cadastrado.');
      onSalvo?.();
    } catch {
      showToast('Erro de conexão ao salvar fornecedor.', 'error');
    } finally {
      setSubmitting(false);
    }
  };
  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-4">
      <form onSubmit={salvar} className="bg-white rounded-2xl shadow-2xl max-w-lg w-full border border-slate-100 overflow-hidden">
        <div className="bg-slate-900 text-white p-4 px-5 flex items-center justify-between">
          <h3 className="font-bold text-base">{fornecedor?.id ? 'Editar fornecedor' : 'Novo fornecedor'}</h3>
          <button type="button" onClick={onFechar} className="p-1 text-slate-400 hover:text-white cursor-pointer"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4">
          {[
            ['nome', 'Nome *', 'text'],
            ['cpf_cnpj', 'CNPJ/CPF', 'text'],
            ['telefone', 'Telefone', 'text'],
            ['email', 'E-mail', 'email'],
          ].map(([campo, rotulo, tipo]) => (
            <label key={campo} className="block space-y-1.5 text-xs font-bold text-slate-600">
              {rotulo}
              <input
                type={tipo}
                value={form[campo]}
                onChange={(e) => alterar(campo, e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
          ))}
          <label className="block space-y-1.5 text-xs font-bold text-slate-600">
            Observação
            <textarea
              rows={2}
              value={form.observacao}
              onChange={(e) => alterar('observacao', e.target.value)}
              className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm resize-none"
            />
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onFechar} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">Cancelar</button>
            <button type="submit" disabled={submitting} className="px-5 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold cursor-pointer disabled:opacity-50">
              {submitting ? 'Salvando...' : 'Salvar'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}

function AbaRecorrencias({ fornecedores, categorias = [], showToast, onTitulosGerados }) {
  const [templates, setTemplates] = useState([]);
  const [pendentes, setPendentes] = useState([]);
  const [mes, setMes] = useState(() => hojeISO().slice(0, 7));
  const [loading, setLoading] = useState(true);
  const [modal, setModal] = useState(null);
  const [excluindo, setExcluindo] = useState(null);
  const [excluindoLoading, setExcluindoLoading] = useState(false);
  const [gerando, setGerando] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setLoading(true);
      const [resLista, resPendentes] = await Promise.all([
        apiFetch(`${API_URL}/contas-pagar/recorrencias/`),
        apiFetch(`${API_URL}/contas-pagar/recorrencias/pendentes?mes=${encodeURIComponent(mes)}`),
      ]);
      if (resLista.ok) setTemplates(await resLista.json());
      if (resPendentes.ok) setPendentes(await resPendentes.json());
    } catch {
      showToast('Erro de conexão ao carregar recorrências.', 'error');
    } finally {
      setLoading(false);
    }
  }, [mes, showToast]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  const gerar = async () => {
    try {
      setGerando(true);
      const res = await apiFetch(`${API_URL}/contas-pagar/recorrencias/gerar?mes=${encodeURIComponent(mes)}`, { method: 'POST' });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao gerar títulos do mês.'), 'error');
        return;
      }
      showToast(`${corpo.criados} título(s) gerado(s); ${corpo.ignorados} já existente(s).`);
      await carregar();
      onTitulosGerados?.();
    } catch {
      showToast('Erro de conexão ao gerar títulos.', 'error');
    } finally {
      setGerando(false);
    }
  };

  const excluir = async () => {
    if (!excluindo) return;
    try {
      setExcluindoLoading(true);
      const res = await apiFetch(`${API_URL}/contas-pagar/recorrencias/${excluindo.id}`, { method: 'DELETE' });
      if (!res.ok) {
        showToast(erroDaResposta(await res.json().catch(() => null), 'Erro ao excluir recorrência.'), 'error');
        return;
      }
      showToast('Recorrência excluída.');
      setExcluindo(null);
      await carregar();
    } catch {
      showToast('Erro de conexão ao excluir recorrência.', 'error');
    } finally {
      setExcluindoLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 flex flex-col sm:flex-row gap-3 items-center justify-between">
        <div className="flex items-center gap-3">
          <label className="text-xs font-bold text-slate-500">Mês de referência</label>
          <input type="month" value={mes} onChange={(e) => setMes(e.target.value)} className="px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold" />
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => setModal({ template: null })} className="flex items-center justify-center gap-2 px-4 py-2.5 bg-slate-100 hover:bg-slate-200 border border-slate-200 rounded-xl text-sm font-bold text-slate-700 cursor-pointer">
            <Plus size={16} /> Nova recorrência
          </button>
          <button type="button" onClick={gerar} disabled={gerando} className="flex items-center justify-center gap-2 px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white rounded-xl text-sm font-bold cursor-pointer disabled:opacity-50">
            <Repeat size={16} /> {gerando ? 'Gerando...' : 'Gerar títulos do mês'}
          </button>
        </div>
      </div>

      {pendentes.length > 0 && (
        <div className="p-4 rounded-2xl border border-amber-200 bg-amber-50 text-amber-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="text-sm font-bold">{pendentes.length} recorrência(s) ainda não gerada(s) neste mês.</p>
          <button type="button" onClick={gerar} disabled={gerando} className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50">
            Gerar agora
          </button>
        </div>
      )}

      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        {loading ? (
          <p className="p-8 text-center text-sm text-slate-400">Carregando recorrências...</p>
        ) : templates.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-400">Nenhuma recorrência cadastrada.</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {templates.map((template) => (
              <div key={template.id} className="p-4 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-bold text-slate-800 text-sm">{template.descricao}</p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {template.fornecedor_nome || 'Sem fornecedor'} · {template.tipo_documento} · todo dia {template.dia_vencimento} · {formatarMoeda(template.valor)} · {template.categoria || 'Sem categoria'}
                  </p>
                </div>
                <div className="flex gap-2 shrink-0">
                  <button type="button" onClick={() => setModal({ template })} className="w-10 h-10 flex items-center justify-center rounded-lg bg-slate-50 hover:bg-amber-50 text-slate-500 hover:text-amber-700 border border-slate-100 cursor-pointer" title="Editar">
                    <Edit2 size={15} />
                  </button>
                  <button type="button" onClick={() => setExcluindo(template)} className="w-10 h-10 flex items-center justify-center rounded-lg bg-slate-50 hover:bg-rose-50 text-slate-500 hover:text-rose-700 border border-slate-100 cursor-pointer" title="Excluir">
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {modal && (
        <ModalRecorrencia
          template={modal.template}
          fornecedores={fornecedores}
          categorias={categorias}
          onFechar={() => setModal(null)}
          onSalvo={async () => { setModal(null); await carregar(); }}
          showToast={showToast}
        />
      )}
      <ModalConfirmacao
        aberto={Boolean(excluindo)}
        titulo="Excluir recorrência"
        mensagem={`Excluir a recorrência "${excluindo?.descricao || ''}"? Os títulos já gerados permanecem.`}
        loading={excluindoLoading}
        onConfirmar={excluir}
        onCancelar={() => setExcluindo(null)}
      />
    </div>
  );
}

function ModalRecorrencia({ template, fornecedores, categorias = [], onFechar, onSalvo, showToast }) {
  const [form, setForm] = useState({
    fornecedor_id: template?.fornecedor_id ? String(template.fornecedor_id) : '',
    tipo_documento: template?.tipo_documento || 'Aluguel',
    descricao: template?.descricao || '',
    categoria: template?.categoria || '',
    valor: template?.valor ?? '',
    dia_vencimento: template?.dia_vencimento ?? 1,
  });
  const [submitting, setSubmitting] = useState(false);
  const alterar = (campo, valor) => setForm((atual) => ({ ...atual, [campo]: valor }));
  const salvar = async (e) => {
    e.preventDefault();
    if (!form.descricao.trim()) {
      showToast('Informe a descrição.', 'error');
      return;
    }
    const dia = Number(form.dia_vencimento);
    if (!Number.isInteger(dia) || dia < 1 || dia > 31) {
      showToast('O dia de vencimento deve estar entre 1 e 31.', 'error');
      return;
    }
    try {
      setSubmitting(true);
      const url = template?.id ? `${API_URL}/contas-pagar/recorrencias/${template.id}` : `${API_URL}/contas-pagar/recorrencias/`;
      const res = await apiFetch(url, {
        method: template?.id ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fornecedor_id: form.fornecedor_id ? Number(form.fornecedor_id) : null,
          tipo_documento: form.tipo_documento,
          descricao: form.descricao.trim(),
          categoria: form.categoria.trim() || null,
          valor: Number(form.valor) || 0,
          dia_vencimento: dia,
        }),
      });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao salvar recorrência.'), 'error');
        return;
      }
      showToast(template?.id ? 'Recorrência atualizada.' : 'Recorrência cadastrada.');
      onSalvo?.();
    } catch {
      showToast('Erro de conexão ao salvar recorrência.', 'error');
    } finally {
      setSubmitting(false);
    }
  };
  return (
    <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-4">
      <form onSubmit={salvar} className="bg-white rounded-2xl shadow-2xl max-w-lg w-full border border-slate-100 overflow-hidden">
        <div className="bg-slate-900 text-white p-4 px-5 flex items-center justify-between">
          <h3 className="font-bold text-base">{template?.id ? 'Editar recorrência' : 'Nova recorrência'}</h3>
          <button type="button" onClick={onFechar} className="p-1 text-slate-400 hover:text-white cursor-pointer"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4">
          <label className="block space-y-1.5 text-xs font-bold text-slate-600">
            Fornecedor
            <select value={form.fornecedor_id} onChange={(e) => alterar('fornecedor_id', e.target.value)} className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white">
              <option value="">Sem fornecedor</option>
              {fornecedores.map((f) => <option key={f.id} value={f.id}>{f.nome}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block space-y-1.5 text-xs font-bold text-slate-600">
              Tipo do documento
              <select value={form.tipo_documento} onChange={(e) => alterar('tipo_documento', e.target.value)} className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white">
                {TIPOS_DOCUMENTO.map((tipo) => <option key={tipo} value={tipo}>{tipo}</option>)}
              </select>
            </label>
            <label className="block space-y-1.5 text-xs font-bold text-slate-600">
              Categoria
              <select
                value={form.categoria}
                onChange={(e) => alterar('categoria', e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-semibold bg-white"
              >
                <option value="">Sem categoria</option>
                {form.categoria && !categorias.includes(form.categoria) && (
                  <option value={form.categoria}>{form.categoria} (legado)</option>
                )}
                {categorias.map((categoria) => (
                  <option key={categoria} value={categoria}>
                    {categoria}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="block space-y-1.5 text-xs font-bold text-slate-600">
            Descrição *
            <input type="text" value={form.descricao} onChange={(e) => alterar('descricao', e.target.value)} className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm" />
          </label>
          <div className="grid grid-cols-2 gap-4">
            <label className="block space-y-1.5 text-xs font-bold text-slate-600">
              Valor mensal
              <input type="number" step="0.01" min="0" value={form.valor} onChange={(e) => alterar('valor', e.target.value)} className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-bold" />
            </label>
            <label className="block space-y-1.5 text-xs font-bold text-slate-600">
              Dia de vencimento *
              <input type="number" min="1" max="31" value={form.dia_vencimento} onChange={(e) => alterar('dia_vencimento', e.target.value)} className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm font-bold" />
            </label>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={onFechar} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">Cancelar</button>
            <button type="submit" disabled={submitting} className="px-5 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold cursor-pointer disabled:opacity-50">
              {submitting ? 'Salvando...' : 'Salvar'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}

function ContasPagar({ contaInicialId, onContaInicialTratada, usuarioAtual }) {
  const podeManutencao = (usuarioAtual?.permissoes || []).includes('manutencao');
  const [aba, setAba] = useState('titulos');
  const [toast, setToast] = useState(null);
  const [fornecedores, setFornecedores] = useState([]);
  const [categorias, setCategorias] = useState([]);
  const [resumo, setResumo] = useState(CONTAS_VAZIAS);
  const [titulos, setTitulos] = useState([]);
  const [totalTitulos, setTotalTitulos] = useState(0);
  const [pagina, setPagina] = useState(1);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState('');
  const [filtros, setFiltros] = useState(FILTROS_INICIAIS);
  const [expandidos, setExpandidos] = useState(() => new Set());
  const [selecionadas, setSelecionadas] = useState(() => new Map());
  const [modalTitulo, setModalTitulo] = useState(null);
  const [modalBaixa, setModalBaixa] = useState(null);
  const [modalMassa, setModalMassa] = useState(null);
  const [cancelando, setCancelando] = useState(null);
  const [confirmarManutencao, setConfirmarManutencao] = useState(null);
  const [manutencaoTitulo, setManutencaoTitulo] = useState(null);
  const [veiculosManutencao, setVeiculosManutencao] = useState([]);
  const [carregandoVeiculosManutencao, setCarregandoVeiculosManutencao] = useState(false);
  const [erroVeiculosManutencao, setErroVeiculosManutencao] = useState('');
  const [estornando, setEstornando] = useState(null);
  const [estornandoLoading, setEstornandoLoading] = useState(false);
  const [importPreview, setImportPreview] = useState(null);
  const [importando, setImportando] = useState(false);
  const [ignorarDuplicados, setIgnorarDuplicados] = useState(false);
  const [exportando, setExportando] = useState(false);
  const importInputRef = useRef(null);
  const contaTratadaRef = useRef(null);

  const showToast = useCallback((message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  }, []);

  const fetchFornecedores = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_URL}/contas-pagar/fornecedores/`);
      if (res.ok) setFornecedores(await res.json());
    } catch {
      return;
    }
  }, []);

  const fetchCategorias = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_URL}/contas-pagar/categorias`);
      if (res.ok) setCategorias(await res.json());
    } catch {
      return;
    }
  }, []);

  const fetchResumo = useCallback(async () => {
    try {
      const query = paramsDeFiltros(filtros).toString();
      const res = await apiFetch(`${API_URL}/contas-pagar/resumo${query ? `?${query}` : ''}`);
      if (res.ok) setResumo({ ...CONTAS_VAZIAS, ...(await res.json()) });
    } catch {
      return;
    }
  }, [filtros]);

  const fetchTitulos = useCallback(async () => {
    try {
      setCarregando(true);
      setErro('');
      const query = paramsDeFiltros(filtros, { limit: LIMITE_PAGINA, offset: (pagina - 1) * LIMITE_PAGINA });
      const res = await apiFetch(`${API_URL}/contas-pagar/?${query.toString()}`);
      if (!res.ok) {
        setErro(erroDaResposta(await res.json().catch(() => null), 'Erro ao buscar títulos.'));
        setTitulos([]);
        setTotalTitulos(0);
        return;
      }
      const dados = await res.json();
      const total = Number(res.headers?.get?.('X-Total-Count') || 0);
      setTitulos(dados);
      setTotalTitulos(total);
    } catch {
      setErro('Erro de conexão ao buscar títulos.');
    } finally {
      setCarregando(false);
    }
  }, [filtros, pagina]);

  useEffect(() => {
    fetchTitulos();
  }, [fetchTitulos]);

  useEffect(() => {
    fetchResumo();
  }, [fetchResumo]);

  useEffect(() => {
    fetchFornecedores();
    fetchCategorias();
  }, [fetchFornecedores, fetchCategorias]);

  const recarregarTudo = useCallback(async () => {
    await Promise.all([fetchTitulos(), fetchResumo(), fetchCategorias()]);
  }, [fetchTitulos, fetchResumo, fetchCategorias]);

  const abrirManutencaoDoTitulo = useCallback(async (titulo) => {
    if (!titulo?.id) return;
    const dataEmissao = titulo.data_emissao ? String(titulo.data_emissao).slice(0, 10) : '';
    const referencia = [
      titulo.numero_nf ? `NF ${titulo.numero_nf}` : null,
      titulo.codigo ? `Título ${titulo.codigo}` : null,
    ].filter(Boolean).join(' · ');
    setManutencaoTitulo({
      titulo,
      tipoPadrao: tipoManutencaoDaCategoria(titulo.categoria),
      valoresIniciais: {
        oficina: titulo.fornecedor_nome || '',
        data_servico: dataEmissao || hojeISO(),
        valor: valorLiquidoTitulo(titulo.valor_total, titulo.desconto),
        descricao: titulo.descricao || '',
        observacao: referencia,
      },
    });
    setVeiculosManutencao([]);
    setErroVeiculosManutencao('');
    setCarregandoVeiculosManutencao(true);
    try {
      const res = await apiFetch(`${API_URL}/manutencao/veiculos`, { retry: 1 });
      if (res.ok) {
        setVeiculosManutencao(await res.json());
      } else {
        setErroVeiculosManutencao(
          erroDaResposta(await res.json().catch(() => null), 'Erro ao carregar os veículos.'),
        );
      }
    } catch {
      setErroVeiculosManutencao('Erro de conexão ao carregar os veículos.');
    } finally {
      setCarregandoVeiculosManutencao(false);
    }
  }, []);

  const handleTituloSalvo = useCallback((corpo, info = {}) => {
    recarregarTudo();
    if (!info?.criado || !corpo?.id || !podeManutencao) return;
    if (!CATEGORIAS_MANUTENCAO.has(corpo.categoria)) return;
    setConfirmarManutencao(corpo);
  }, [recarregarTudo, podeManutencao]);

  useEffect(() => {
    if (!contaInicialId || contaTratadaRef.current === contaInicialId) return;
    contaTratadaRef.current = contaInicialId;
    (async () => {
      try {
        const res = await apiFetch(`${API_URL}/contas-pagar/${contaInicialId}`);
        if (res.ok) {
          const titulo = await res.json();
          setAba('titulos');
          setModalTitulo({ key: `origem-${titulo.id}-${Date.now()}`, titulo });
        } else {
          showToast('Título não encontrado ou sem permissão.', 'error');
        }
      } catch {
        showToast('Erro de conexão ao abrir título.', 'error');
      } finally {
        onContaInicialTratada?.();
      }
    })();
  }, [contaInicialId, onContaInicialTratada, showToast]);

  const atualizarFiltro = (campo, valor) => {
    setFiltros((atuais) => ({ ...atuais, [campo]: valor }));
    setPagina(1);
    setSelecionadas(new Map());
  };

  const limparFiltros = () => {
    setFiltros(FILTROS_INICIAIS);
    setPagina(1);
    setSelecionadas(new Map());
  };

  const alternarExpandido = (id) => {
    setExpandidos((atuais) => {
      const proximo = new Set(atuais);
      if (proximo.has(id)) proximo.delete(id);
      else proximo.add(id);
      return proximo;
    });
  };

  const alternarSelecao = (titulo, parcela) => {
    setSelecionadas((atuais) => {
      const proximo = new Map(atuais);
      if (proximo.has(parcela.id)) proximo.delete(parcela.id);
      else proximo.set(parcela.id, { titulo, parcela });
      return proximo;
    });
  };

  const selecionarVencidas = () => {
    const proximo = new Map(selecionadas);
    let adicionadas = 0;
    titulos.forEach((titulo) => {
      (titulo.parcelas || []).forEach((parcela) => {
        if (Number(parcela.saldo) > 0 && Number(parcela.dias_atraso) > 0 && !proximo.has(parcela.id)) {
          proximo.set(parcela.id, { titulo, parcela });
          adicionadas += 1;
        }
      });
    });
    setSelecionadas(proximo);
    if (adicionadas === 0) showToast('Nenhuma parcela vencida em aberto na página atual.', 'info');
  };

  const abrirBaixaMassa = () => {
    if (selecionadas.size === 0) return;
    setModalMassa({ key: Date.now(), itens: [...selecionadas.values()] });
  };

  const confirmarEstorno = async () => {
    if (!estornando) return;
    try {
      setEstornandoLoading(true);
      const res = await apiFetch(`${API_URL}/contas-pagar/baixas/${estornando.baixa.id}`, { method: 'DELETE' });
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao estornar baixa.'), 'error');
        return;
      }
      showToast('Baixa estornada e comprovante removido.');
      setEstornando(null);
      await recarregarTudo();
    } catch {
      showToast('Erro de conexão ao estornar baixa.', 'error');
    } finally {
      setEstornandoLoading(false);
    }
  };

  const exportarPosicao = async () => {
    try {
      setExportando(true);
      const params = paramsDeFiltros({
        fornecedor_id: filtros.fornecedor_id,
        categoria: filtros.categoria,
        tipo_documento: filtros.tipo_documento,
      });
      params.set('formato', 'xlsx');
      await baixarArquivoAutenticado(
        `/contas-pagar/relatorios/posicao_aberta?${params.toString()}`,
        nomeArquivoRelatorio('posicao_aberta', 'xlsx'),
        showToast,
      );
    } finally {
      setExportando(false);
    }
  };

  const enviarImportacao = async (file, simular, ignorar) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('simular', simular ? 'true' : 'false');
    formData.append('ignorar_duplicados', ignorar ? 'true' : 'false');
    return apiFetch(`${API_URL}/contas-pagar/importar`, { method: 'POST', body: formData });
  };

  const selecionarArquivoImportacao = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.xlsx')) {
      showToast('Apenas arquivos .xlsx são permitidos.', 'error');
      return;
    }
    try {
      setImportando(true);
      const res = await enviarImportacao(file, true, false);
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao simular importação.'), 'error');
        return;
      }
      setIgnorarDuplicados(false);
      setImportPreview({ file, dados: corpo });
    } catch {
      showToast('Erro de conexão ao simular importação.', 'error');
    } finally {
      setImportando(false);
    }
  };

  const confirmarImportacao = async () => {
    if (!importPreview) return;
    try {
      setImportando(true);
      const res = await enviarImportacao(importPreview.file, false, ignorarDuplicados);
      const corpo = await res.json().catch(() => null);
      if (!res.ok) {
        showToast(erroDaResposta(corpo, 'Erro ao importar planilha.'), 'error');
        return;
      }
      showToast(`${corpo.importados} título(s) importado(s).`);
      setImportPreview(null);
      setAba('titulos');
      await recarregarTudo();
    } catch {
      showToast('Erro de conexão ao importar planilha.', 'error');
    } finally {
      setImportando(false);
    }
  };

  const totalPaginas = Math.max(1, Math.ceil(totalTitulos / LIMITE_PAGINA));
  const paginaAtualSegura = Math.min(pagina, totalPaginas);
  const selecionadasLista = useMemo(() => [...selecionadas.values()], [selecionadas]);
  const totalSelecionado = selecionadasLista.reduce((total, item) => total + (Number(item.parcela.saldo) || 0), 0);

  return (
    <div className="space-y-5 relative">
      {toast && (
        <div className={`fixed top-4 right-4 z-[100] p-4 rounded-xl shadow-xl flex items-center gap-3 border text-sm max-w-sm ${
          toast.type === 'error'
            ? 'bg-rose-50 border-rose-200 text-rose-800'
            : toast.type === 'info'
              ? 'bg-sky-50 border-sky-200 text-sky-800'
              : 'bg-emerald-50 border-emerald-200 text-emerald-800'
        }`}>
          <div className={`p-1 rounded-full ${
            toast.type === 'error' ? 'bg-rose-100 text-rose-600' : toast.type === 'info' ? 'bg-sky-100 text-sky-600' : 'bg-emerald-100 text-emerald-600'
          }`}>
            {toast.type === 'error' ? <AlertTriangle size={16} /> : <Check size={16} />}
          </div>
          <p className="font-semibold">{toast.message}</p>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 bg-white p-2 rounded-2xl border border-slate-100 shadow-sm">
        {[
          ['titulos', 'Títulos', Wallet],
          ['fornecedores', 'Fornecedores', Users],
          ['recorrencias', 'Recorrências', Repeat],
          ['relatorios', 'Relatórios', FileSpreadsheet],
        ].map(([id, rotulo, Icone]) => (
          <button
            key={id}
            type="button"
            onClick={() => setAba(id)}
            className={`flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-bold transition-all cursor-pointer ${
              aba === id ? 'bg-primary-600 text-white shadow-md shadow-primary-900/10' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Icone size={16} /> {rotulo}
          </button>
        ))}
      </div>

      {aba === 'titulos' && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            {[
              ['Vence hoje', resumo.vence_hoje, 'amber'],
              ['Próximos 7 dias', resumo.proximos_7_dias, 'sky'],
              ['Atrasados', resumo.atrasados, 'rose'],
              ['Pago no mês', resumo.pago_no_mes, 'emerald'],
              ['Total em aberto', resumo.total_aberto, 'slate'],
            ].map(([rotulo, card, cor]) => (
              <div key={rotulo} className={`bg-white rounded-2xl border border-slate-100 shadow-sm p-4 ${
                cor === 'rose' ? 'border-l-4 border-l-rose-500' : cor === 'amber' ? 'border-l-4 border-l-amber-500' : cor === 'emerald' ? 'border-l-4 border-l-emerald-500' : cor === 'sky' ? 'border-l-4 border-l-sky-500' : ''
              }`}>
                <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">{rotulo}</p>
                <p className="text-lg font-black text-slate-800 mt-1">{formatarMoeda(card?.valor || 0)}</p>
                <p className="text-[10px] text-slate-500 mt-0.5">{card?.quantidade || 0} registro(s)</p>
              </div>
            ))}
          </div>

          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 space-y-4">
            <div className="flex flex-col xl:flex-row gap-3 justify-between">
              <div className="relative flex-1 max-w-md">
                <Search size={17} className="absolute left-3 top-3 text-slate-400" />
                <input
                  type="text"
                  placeholder="Buscar por código, descrição, NF ou fornecedor..."
                  value={filtros.busca}
                  onChange={(e) => atualizarFiltro('busca', e.target.value)}
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 bg-slate-50 text-sm"
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => setAba('relatorios')} className="flex items-center gap-2 px-3.5 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-200 text-xs font-bold text-slate-700 cursor-pointer">
                  <FileText size={15} /> Relatórios
                </button>
                <button type="button" onClick={exportarPosicao} disabled={exportando} className="flex items-center gap-2 px-3.5 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-200 text-xs font-bold text-slate-700 cursor-pointer disabled:opacity-50">
                  <FileSpreadsheet size={15} /> {exportando ? 'Exportando...' : 'Exportar posição'}
                </button>
                <button type="button" onClick={() => importInputRef.current?.click()} disabled={importando} className="flex items-center gap-2 px-3.5 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 border border-slate-200 text-xs font-bold text-slate-700 cursor-pointer disabled:opacity-50">
                  <Upload size={15} /> Importar
                </button>
                <input ref={importInputRef} type="file" accept=".xlsx" className="hidden" onChange={selecionarArquivoImportacao} />
                <button type="button" onClick={() => setModalTitulo({ key: `novo-${Date.now()}`, titulo: null })} className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-xs font-bold shadow-md shadow-primary-900/10 cursor-pointer">
                  <Plus size={16} /> Novo título
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-end gap-3 pt-3 border-t border-slate-100">
              <label className="space-y-1 text-[10px] font-bold text-slate-400 uppercase">
                Status
                <select value={filtros.status} onChange={(e) => atualizarFiltro('status', e.target.value)} className="block min-w-32 px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 bg-white">
                  <option value="Em aberto">Em aberto</option>
                  <option value="Todos">Todos (ativos)</option>
                  <option value="Aberto">Aberto</option>
                  <option value="Parcial">Parcial</option>
                  <option value="Vencido">Vencido</option>
                  <option value="Pago">Pago</option>
                  <option value="Cancelado">Cancelado</option>
                </select>
              </label>
              <label className="space-y-1 text-[10px] font-bold text-slate-400 uppercase">
                Vencimento de
                <input type="date" value={filtros.vencimento_de} onChange={(e) => atualizarFiltro('vencimento_de', e.target.value)} className="block px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700" />
              </label>
              <label className="space-y-1 text-[10px] font-bold text-slate-400 uppercase">
                Vencimento até
                <input type="date" value={filtros.vencimento_ate} onChange={(e) => atualizarFiltro('vencimento_ate', e.target.value)} className="block px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700" />
              </label>
              <div className="space-y-1">
                <span className="block text-[10px] font-bold text-slate-400 uppercase">Fornecedor</span>
                <FornecedorAutocomplete
                  fornecedores={fornecedores}
                  value={filtros.fornecedor_id}
                  onChange={(fornecedor) => atualizarFiltro('fornecedor_id', fornecedor ? String(fornecedor.id) : '')}
                  name="filtro_fornecedor"
                  placeholder="Todos"
                  className="min-w-48"
                  inputClassName="block w-full px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 bg-white outline-none focus:border-primary-500 focus:ring-2 focus:ring-primary-500/20 disabled:bg-slate-100"
                  abrirAoFocar
                  mostrarOpcaoTodos
                  mostrarLimpar
                  reverterSemSelecao
                />
              </div>
              <label className="space-y-1 text-[10px] font-bold text-slate-400 uppercase">
                Categoria
                <select value={filtros.categoria} onChange={(e) => atualizarFiltro('categoria', e.target.value)} className="block max-w-48 px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 bg-white">
                  <option value="">Todas</option>
                  {filtros.categoria && !categorias.includes(filtros.categoria) && (
                    <option value={filtros.categoria}>{filtros.categoria}</option>
                  )}
                  {categorias.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              <label className="space-y-1 text-[10px] font-bold text-slate-400 uppercase">
                Tipo
                <select value={filtros.tipo_documento} onChange={(e) => atualizarFiltro('tipo_documento', e.target.value)} className="block px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 bg-white">
                  <option value="">Todos</option>
                  {TIPOS_DOCUMENTO.map((tipo) => <option key={tipo} value={tipo}>{tipo}</option>)}
                </select>
              </label>
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 pb-2">
                <input type="checkbox" checked={filtros.em_atraso === 'true'} onChange={(e) => atualizarFiltro('em_atraso', e.target.checked ? 'true' : '')} className="w-4 h-4 accent-primary-600" />
                Somente atrasados
              </label>
              <button type="button" onClick={limparFiltros} className="ml-auto px-3 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-500 hover:bg-slate-50 cursor-pointer">
                Limpar filtros
              </button>
            </div>
          </div>

          {selecionadas.size > 0 && (
            <div className="sticky top-2 z-30 bg-slate-900 text-white rounded-2xl p-3 px-4 shadow-xl flex flex-col sm:flex-row items-center justify-between gap-3">
              <div className="text-xs font-semibold">
                <b>{selecionadas.size}</b> parcela(s) selecionada(s) · saldo total <b>{formatarMoeda(totalSelecionado)}</b>
              </div>
              <div className="flex flex-wrap gap-2 justify-center">
                <button type="button" onClick={selecionarVencidas} className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-bold cursor-pointer">Selecionar vencidas</button>
                <button type="button" onClick={() => setSelecionadas(new Map())} className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-bold cursor-pointer">Limpar seleção</button>
                <button type="button" onClick={abrirBaixaMassa} className="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-600 text-xs font-bold cursor-pointer">Baixar selecionados ({selecionadas.size})</button>
              </div>
            </div>
          )}

          {carregando ? (
            <div className="bg-white rounded-2xl border border-slate-100 p-10 flex justify-center">
              <div className="w-8 h-8 border-4 border-primary-500 border-t-transparent rounded-full animate-spin" />
            </div>
          ) : erro ? (
            <div className="bg-white rounded-2xl border border-slate-100">
              <ErroCarregamento mensagem={erro} onTentarNovamente={() => fetchTitulos()} />
            </div>
          ) : titulos.length === 0 ? (
            <div className="bg-white rounded-2xl border border-slate-100 p-10 text-center text-slate-400">
              <Wallet className="mx-auto mb-3 text-slate-300" size={40} />
              <p className="font-semibold">Nenhum título encontrado para os filtros selecionados.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {titulos.map((titulo) => {
                const aberto = expandidos.has(titulo.id);
                const totalParcelas = titulo.quantidade_parcelas || titulo.parcelas?.length || 0;
                return (
                  <div key={titulo.id} className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
                    <div className="p-4 flex flex-col lg:flex-row gap-3 justify-between">
                      <div className="min-w-0 space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2 py-0.5 rounded-lg bg-slate-900 text-white text-[10px] font-bold font-mono">{titulo.codigo}</span>
                          <BadgeStatusConta status={titulo.status} emAtraso={titulo.em_atraso} />
                          {titulo.tipo_documento && (
                            <span className="text-[10px] font-bold text-slate-400 uppercase">{titulo.tipo_documento}</span>
                          )}
                          {titulo.numero_nf && <span className="text-[10px] text-slate-500 font-mono">NF {titulo.numero_nf}</span>}
                        </div>
                        <p className="font-bold text-slate-800 text-sm">
                          {titulo.fornecedor_nome || 'Sem fornecedor'}
                          {titulo.descricao ? <span className="font-normal text-slate-500"> · {titulo.descricao}</span> : null}
                        </p>
                        <p className="text-xs text-slate-500">
                          {titulo.categoria || 'Sem categoria'} · {totalParcelas} parcela(s) · vencimento {formatarData(titulo.data_vencimento)}
                          {titulo.cancelado_em ? ` · cancelado em ${formatarData(titulo.cancelado_em)}` : ''}
                        </p>
                      </div>
                      <div className="flex flex-col items-start lg:items-end gap-2 shrink-0">
                        <div className="flex flex-wrap items-center gap-3 lg:justify-end">
                          <div className="text-right">
                            <p className="text-[10px] font-bold text-slate-400 uppercase">Saldo em aberto</p>
                            <p className="font-black text-lg text-slate-800">{formatarMoeda(titulo.saldo)}</p>
                            <p className="text-[10px] text-slate-400">Total {formatarMoeda(titulo.valor_total)}</p>
                          </div>
                          <div className="flex gap-2">
                            <button type="button" onClick={() => alternarExpandido(titulo.id)} className="px-3 py-2 rounded-xl bg-slate-50 hover:bg-slate-100 border border-slate-200 text-xs font-bold text-slate-600 flex items-center gap-1 cursor-pointer">
                              {aberto ? <ChevronUp size={14} /> : <ChevronDown size={14} />} Parcelas
                            </button>
                            <button type="button" onClick={() => setModalTitulo({ key: `editar-${titulo.id}-${Date.now()}`, titulo })} className="w-10 h-10 flex items-center justify-center rounded-xl bg-slate-50 hover:bg-amber-50 border border-slate-200 text-slate-500 hover:text-amber-700 cursor-pointer" title="Editar / ver título">
                              <Edit2 size={15} />
                            </button>
                            {titulo.ativo !== false && !titulo.tem_baixas && Number(titulo.saldo) > 0 && (
                              <button type="button" onClick={() => setCancelando({ titulo })} className="w-10 h-10 flex items-center justify-center rounded-xl bg-slate-50 hover:bg-rose-50 border border-slate-200 text-slate-500 hover:text-rose-700 cursor-pointer" title="Cancelar título">
                                <Trash2 size={15} />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>

                    {aberto && (
                      <div className="border-t border-slate-100 bg-slate-50/60 p-4 space-y-3">
                        {(titulo.parcelas || []).map((parcela) => {
                          const baixas = parcela.baixas || [];
                          const selecionada = selecionadas.has(parcela.id);
                          return (
                            <div key={parcela.id} className="bg-white rounded-xl border border-slate-100 p-3 space-y-2">
                              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                                <div className="flex items-start gap-3">
                                  {Number(parcela.saldo) > 0 && titulo.ativo !== false && (
                                    <input
                                      type="checkbox"
                                      checked={selecionada}
                                      onChange={() => alternarSelecao(titulo, parcela)}
                                      className="mt-1 w-4 h-4 accent-primary-600"
                                      title="Selecionar parcela para baixa em lote"
                                    />
                                  )}
                                  <div>
                                    <p className="text-xs font-bold text-slate-700">
                                      Parcela {parcela.numero}/{totalParcelas} · vencimento {formatarData(parcela.data_vencimento)}
                                      <span className={`ml-2 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                        parcela.situacao === 'Paga'
                                          ? 'bg-emerald-50 text-emerald-700'
                                          : parcela.situacao === 'Vencida'
                                            ? 'bg-rose-50 text-rose-700'
                                            : 'bg-amber-50 text-amber-700'
                                      }`}>
                                        {parcela.situacao}
                                      </span>
                                    </p>
                                    <p className="text-[11px] text-slate-500 mt-1">
                                      Valor {formatarMoeda(parcela.valor)} · pago {formatarMoeda(parcela.valor_pago)} · desconto {formatarMoeda(parcela.desconto_baixas)} · saldo <b>{formatarMoeda(parcela.saldo)}</b>
                                      {parcela.dias_atraso > 0 ? ` · ${parcela.dias_atraso} dia(s) em atraso` : ''}
                                    </p>
                                  </div>
                                </div>
                                {Number(parcela.saldo) > 0 && titulo.ativo !== false && (
                                  <button type="button" onClick={() => setModalBaixa({ key: `baixa-${parcela.id}-${Date.now()}`, dados: { titulo, parcela } })} className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer shrink-0">
                                    <Banknote size={14} /> Baixar
                                  </button>
                                )}
                              </div>
                              {baixas.length > 0 && (
                                <div className="pl-0 sm:pl-7 space-y-1.5">
                                  {baixas.map((baixa) => (
                                    <div key={baixa.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-2 rounded-lg bg-slate-50 border border-slate-100 text-[11px]">
                                      <span className="text-slate-600">
                                        <b>{formatarData(baixa.data_pagamento)}</b> · principal {formatarMoeda(baixa.valor_pago)}
                                        {Number(baixa.juros) > 0 ? ` · juros ${formatarMoeda(baixa.juros)}` : ''}
                                        {Number(baixa.multa) > 0 ? ` · multa ${formatarMoeda(baixa.multa)}` : ''}
                                        {Number(baixa.desconto) > 0 ? ` · desconto ${formatarMoeda(baixa.desconto)}` : ''}
                                        {' '}· {rotuloFormaPagamento(baixa.forma_pagamento)}
                                        {baixa.comprovante_id ? ` · comprovante #${baixa.comprovante_id}` : ''}
                                        {baixa.observacao ? ` · ${baixa.observacao}` : ''}
                                      </span>
                                      <span className="flex gap-1.5 shrink-0">
                                        <button type="button" onClick={() => setModalBaixa({ key: `editar-baixa-${baixa.id}-${Date.now()}`, dados: { titulo, parcela, baixa } })} className="px-2.5 py-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-700 font-bold cursor-pointer flex items-center gap-1">
                                          <Edit2 size={12} /> Editar
                                        </button>
                                        <button type="button" onClick={() => setEstornando({ titulo, baixa })} className="px-2.5 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 font-bold cursor-pointer flex items-center gap-1">
                                          <Undo2 size={12} /> Estornar
                                        </button>
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {totalPaginas > 1 && (
            <div className="flex items-center justify-between bg-white p-4 rounded-2xl border border-slate-100 shadow-sm">
              <p className="text-xs text-slate-500 font-semibold">
                Página {paginaAtualSegura} de {totalPaginas} · {totalTitulos} título(s)
              </p>
              <div className="flex gap-2">
                <button type="button" disabled={pagina <= 1} onClick={() => setPagina((p) => Math.max(1, p - 1))} className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 disabled:opacity-40 cursor-pointer">Anterior</button>
                <button type="button" disabled={pagina >= totalPaginas} onClick={() => setPagina((p) => Math.min(totalPaginas, p + 1))} className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 disabled:opacity-40 cursor-pointer">Próxima</button>
              </div>
            </div>
          )}
        </>
      )}

      {aba === 'fornecedores' && (
        <AbaFornecedores fornecedores={fornecedores} onRecarregar={fetchFornecedores} showToast={showToast} />
      )}

      {aba === 'recorrencias' && (
        <AbaRecorrencias fornecedores={fornecedores} categorias={categorias} showToast={showToast} onTitulosGerados={recarregarTudo} />
      )}

      {aba === 'relatorios' && (
        <ContasPagarRelatorios fornecedores={fornecedores} categorias={categorias} mostrarToast={showToast} />
      )}

      {modalTitulo && (
        <ModalTitulo
          key={modalTitulo.key}
          dados={modalTitulo}
          fornecedores={fornecedores}
          categorias={categorias}
          onFechar={() => setModalTitulo(null)}
          onSalvo={handleTituloSalvo}
          showToast={showToast}
          onFornecedorCriado={fetchFornecedores}
        />
      )}

      {modalBaixa && (
        <ModalBaixa
          key={modalBaixa.key}
          dados={modalBaixa.dados}
          onFechar={() => setModalBaixa(null)}
          onSalvo={recarregarTudo}
          showToast={showToast}
        />
      )}

      {modalMassa && (
        <ModalBaixaMassa
          key={modalMassa.key}
          itens={modalMassa.itens}
          onFechar={() => setModalMassa(null)}
          onSalvo={async () => { setSelecionadas(new Map()); await recarregarTudo(); }}
          showToast={showToast}
        />
      )}

      {cancelando && (
        <ModalCancelamento
          dados={cancelando}
          podeManutencao={podeManutencao}
          onFechar={() => setCancelando(null)}
          onConfirmado={recarregarTudo}
          showToast={showToast}
        />
      )}

      <ModalConfirmacao
        aberto={Boolean(confirmarManutencao)}
        titulo="Lançar em Manutenções?"
        mensagem={confirmarManutencao
          ? `O título ${confirmarManutencao.codigo || ''} foi salvo. Deseja lançar também uma manutenção de frota para esta despesa?`
          : ''}
        confirmarTexto="Sim, lançar manutenção"
        cancelarTexto="Agora não"
        perigo={false}
        onConfirmar={() => {
          const titulo = confirmarManutencao;
          setConfirmarManutencao(null);
          abrirManutencaoDoTitulo(titulo);
        }}
        onCancelar={() => setConfirmarManutencao(null)}
      />

      {manutencaoTitulo && (
        <ModalManutencao
          key={`manut-${manutencaoTitulo.titulo.id}`}
          veiculos={veiculosManutencao}
          veiculosCarregando={carregandoVeiculosManutencao}
          veiculosErro={erroVeiculosManutencao}
          valoresIniciais={manutencaoTitulo.valoresIniciais}
          tipoPadrao={manutencaoTitulo.tipoPadrao}
          contaPagarId={manutencaoTitulo.titulo.id}
          onFechar={() => setManutencaoTitulo(null)}
          onSalvo={() => setManutencaoTitulo(null)}
          showToast={showToast}
        />
      )}

      <ModalConfirmacao
        aberto={Boolean(estornando)}
        titulo="Estornar baixa"
        mensagem={`Estornar a baixa de ${formatarMoeda(estornando?.baixa?.valor_pago || 0)}? O comprovante gerado também será removido.`}
        confirmarTexto="Estornar baixa"
        loading={estornandoLoading}
        onConfirmar={confirmarEstorno}
        onCancelar={() => setEstornando(null)}
      />

      {importPreview && (
        <div className="fixed inset-0 bg-slate-900/45 backdrop-blur-sm flex items-center justify-center z-[75] p-4">
          <div className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full border border-slate-100 overflow-hidden">
            <div className="bg-slate-900 text-white p-4 px-5 flex items-center justify-between">
              <h3 className="font-bold text-base">Prévia da importação XLSX</h3>
              <button type="button" onClick={() => setImportPreview(null)} className="p-1 text-slate-400 hover:text-white cursor-pointer"><X size={20} /></button>
            </div>
            <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
                {[
                  ['Linhas com dados', importPreview.dados.total],
                  ['Importáveis', importPreview.dados.importados],
                  ['Ignoradas (vazias)', importPreview.dados.ignoradas],
                  ['Duplicadas', (importPreview.dados.duplicados || []).length],
                ].map(([rotulo, valor]) => (
                  <div key={rotulo} className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                    <p className="text-lg font-black text-slate-800">{valor}</p>
                    <p className="text-[10px] uppercase font-bold text-slate-400">{rotulo}</p>
                  </div>
                ))}
              </div>

              {importPreview.dados.duplicados?.length > 0 && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-2">
                  <p className="text-xs font-bold text-amber-800">Avisos de duplicidade ({importPreview.dados.duplicados.length})</p>
                  <div className="max-h-28 overflow-y-auto space-y-1 text-[11px] text-amber-800">
                    {importPreview.dados.duplicados.map((dup) => (
                      <p key={`dup-${dup.linha}`}>Linha {dup.linha}: {dup.fornecedor} · NF {dup.numero_nf || '-'} · {formatarMoeda(dup.valor_total)}</p>
                    ))}
                  </div>
                  <label className="flex items-center gap-2 text-xs font-semibold text-amber-900">
                    <input type="checkbox" checked={ignorarDuplicados} onChange={(e) => setIgnorarDuplicados(e.target.checked)} className="w-4 h-4 accent-amber-600" />
                    Ignorar duplicados ao importar
                  </label>
                </div>
              )}

              {importPreview.dados.erros?.length > 0 && (
                <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 space-y-1">
                  <p className="text-xs font-bold text-rose-800">Erros encontrados ({importPreview.dados.erros.length})</p>
                  <div className="max-h-32 overflow-y-auto space-y-1 text-[11px] text-rose-700">
                    {importPreview.dados.erros.map((erro) => (
                      <p key={`err-${erro.linha}`}>Linha {erro.linha}: {erro.mensagem}</p>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex flex-col sm:flex-row justify-between gap-3 pt-3 border-t border-slate-100">
                <button type="button" onClick={() => baixarArquivoAutenticado('/contas-pagar/modelo', 'modelo_contas_pagar.xlsx', showToast)} className="flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-50 cursor-pointer">
                  <Download size={15} /> Baixar modelo
                </button>
                <div className="flex gap-2 justify-end">
                  <button type="button" onClick={() => setImportPreview(null)} className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-600 cursor-pointer">Cancelar</button>
                  <button type="button" onClick={confirmarImportacao} disabled={importando || importPreview.dados.importados === 0} className="px-5 py-2.5 rounded-xl bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold cursor-pointer disabled:opacity-50">
                    {importando ? 'Importando...' : 'Confirmar e Importar'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default ContasPagar;
