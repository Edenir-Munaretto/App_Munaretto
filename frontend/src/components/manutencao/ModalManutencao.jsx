import React, { useState } from 'react';
import { API_URL, apiFetch, erroDaResposta } from '../../api';
import CampoMoeda from '../CampoMoeda';
import { parseDecimalBR } from '../../utils/numeros';
import { valorInicialMoeda } from '../../utils/moeda';

export const MANUTENCAO_INICIAL = {
  tipo: '',
  descricao: '',
  data_servico: '',
  oficina: '',
  valor: '',
  km_odometro: '',
  observacao: '',
};

// Quando a manutenção nasce de um título de Contas a Pagar, o "tipo" exibido
// no histórico é a própria categoria do título (não há campo redundante no card).
export const TIPO_MANUTENCAO_POR_CATEGORIA = {
  MECANICA: 'Mecânica',
  COMBUSTIVEL: 'Combustível',
  BORRACHARIA: 'Borracharia',
};

export function tipoManutencaoDaCategoria(categoria) {
  return TIPO_MANUTENCAO_POR_CATEGORIA[categoria] || 'Manutenção';
}

const inputCls = 'w-full min-w-0 px-3 py-2.5 min-h-11 rounded-xl border border-slate-200 text-sm focus:ring-2 focus:ring-primary-500/20';

function montarFormInicial(manutencao, valoresIniciais, tipoPadrao) {
  if (manutencao?.id) {
    return {
      tipo: manutencao.tipo || tipoPadrao || 'Manutenção',
      descricao: manutencao.descricao || '',
      data_servico: manutencao.data_servico || '',
      oficina: manutencao.oficina || '',
      valor: valorInicialMoeda(manutencao.valor),
      km_odometro: manutencao.km_odometro != null ? manutencao.km_odometro : '',
      observacao: manutencao.observacao || '',
    };
  }
  const iniciais = valoresIniciais || {};
  return {
    ...MANUTENCAO_INICIAL,
    tipo: tipoPadrao || 'Manutenção',
    ...iniciais,
    ...(iniciais.valor !== undefined
      ? { valor: valorInicialMoeda(iniciais.valor) }
      : {}),
  };
}

export default function ModalManutencao({
  aberto = true,
  manutencao = null,
  veiculoFixo = null,
  veiculos = [],
  veiculosCarregando = false,
  veiculosErro = '',
  valoresIniciais = null,
  tipoPadrao = 'Manutenção',
  contaPagarId = null,
  onFechar,
  onSalvo,
  showToast,
}) {
  const editando = Boolean(manutencao?.id);
  const [form, setForm] = useState(() => montarFormInicial(manutencao, valoresIniciais, tipoPadrao));
  const [veiculoId, setVeiculoId] = useState(() => (veiculoFixo?.id != null ? String(veiculoFixo.id) : ''));
  const [submitting, setSubmitting] = useState(false);

  if (!aberto) return null;

  const alterar = (campo, valor) => setForm((atual) => ({ ...atual, [campo]: valor }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    const idVeiculo = veiculoFixo?.id ?? veiculoId;
    if (!idVeiculo) {
      showToast?.('Selecione o veículo.', 'error');
      return;
    }
    if (!form.data_servico) {
      showToast?.('Informe a data do serviço.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        veiculo_id: Number(idVeiculo),
        tipo: (form.tipo || tipoPadrao || 'Manutenção').trim() || 'Manutenção',
        descricao: form.descricao || null,
        data_servico: form.data_servico,
        oficina: form.oficina || null,
        valor: parseDecimalBR(form.valor),
        km_odometro: form.km_odometro === '' ? null : Number(form.km_odometro),
        observacao: form.observacao || null,
      };
      if (!editando && contaPagarId != null) payload.conta_pagar_id = Number(contaPagarId);
      const method = editando ? 'PUT' : 'POST';
      const url = editando
        ? `${API_URL}/manutencao/manutencoes/${manutencao.id}`
        : `${API_URL}/manutencao/manutencoes`;
      const res = await apiFetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const salvo = await res.json().catch(() => null);
        showToast?.(editando ? 'Manutenção atualizada!' : 'Manutenção registrada!');
        onSalvo?.(salvo);
      } else {
        showToast?.(
          erroDaResposta(await res.json().catch(() => null), 'Erro ao salvar manutenção.'),
          'error',
        );
      }
    } catch {
      showToast?.('Erro de conexão ao salvar manutenção.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/50 backdrop-blur-sm flex items-center justify-center z-[80] p-3 sm:p-4">
      <div className="bg-white rounded-2xl shadow-2xl max-w-3xl w-full max-h-[92dvh] flex flex-col overflow-hidden animate-in fade-in zoom-in duration-200">
        <div className="bg-slate-900 text-white px-4 py-3 md:px-6 md:py-4 flex items-center justify-between shrink-0">
          <h3 className="font-bold text-lg">
            {editando ? 'Editar Manutenção' : 'Nova Manutenção'}
          </h3>
          <button
            type="button"
            onClick={onFechar}
            className="text-slate-400 hover:text-white text-xl font-bold cursor-pointer"
            title="Fechar"
          >
            &times;
          </button>
        </div>
        <form onSubmit={handleSubmit} className="p-4 sm:p-5 space-y-4 overflow-y-auto">
          <div className="space-y-3">
            {contaPagarId != null && (
              <p className="rounded-xl border border-sky-100 bg-sky-50 px-3 py-2 text-[11px] font-semibold text-sky-800">
                Registro informativo para controle da frota. O pagamento é controlado em Contas a Pagar.
              </p>
            )}
            <div className="grid grid-cols-2 gap-3">
              {veiculoFixo ? (
                <h4 className="col-span-2 text-xs font-bold text-slate-400 uppercase tracking-wider">
                  {veiculoFixo.modelo} — {veiculoFixo.placa}
                </h4>
              ) : (
                <div className="col-span-2 space-y-1.5">
                  <label className="block text-xs font-bold text-slate-700">Veículo *</label>
                  <select
                    name="veiculo_id"
                    value={veiculoId}
                    onChange={(e) => setVeiculoId(e.target.value)}
                    disabled={veiculosCarregando}
                    className={inputCls}
                  >
                    <option value="">
                      {veiculosCarregando ? 'Carregando veículos...' : 'Selecione o veículo...'}
                    </option>
                    {(veiculos || []).map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.modelo} — {v.placa}
                      </option>
                    ))}
                  </select>
                  {veiculosErro && (
                    <p className="text-[11px] font-semibold text-rose-600">{veiculosErro}</p>
                  )}
                  {!veiculosCarregando && !veiculosErro && (veiculos || []).length === 0 && (
                    <p className="text-[11px] text-slate-400">
                      Nenhum veículo ativo cadastrado no módulo Manutenção.
                    </p>
                  )}
                </div>
              )}
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">Data do serviço *</label>
                <input
                  type="date"
                  name="data_servico"
                  value={form.data_servico}
                  onChange={(e) => alterar('data_servico', e.target.value)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">Valor (R$)</label>
                <CampoMoeda
                  name="valor"
                  valor={form.valor}
                  onChange={(valor) => alterar('valor', valor)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">Fornecedor</label>
                <input
                  type="text"
                  name="fornecedor"
                  value={form.oficina}
                  onChange={(e) => alterar('oficina', e.target.value)}
                  placeholder="Nome do fornecedor"
                  className={inputCls}
                />
              </div>
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">Km do odômetro</label>
                <input
                  type="number"
                  min="0"
                  name="km_odometro"
                  value={form.km_odometro}
                  onChange={(e) => alterar('km_odometro', e.target.value)}
                  placeholder="Ex.: 45000"
                  className={inputCls}
                />
              </div>
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">O que foi feito</label>
                <textarea
                  name="descricao"
                  value={form.descricao}
                  onChange={(e) => alterar('descricao', e.target.value)}
                  placeholder="Descrição do serviço"
                  rows={2}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1.5 min-w-0">
                <label className="block text-xs font-bold text-slate-700">Observação</label>
                <textarea
                  name="observacao"
                  value={form.observacao}
                  onChange={(e) => alterar('observacao', e.target.value)}
                  placeholder="Informações adicionais..."
                  rows={2}
                  className={inputCls}
                />
              </div>
            </div>
          </div>
          <div className="flex gap-3 justify-end pt-1">
            <button
              type="button"
              onClick={onFechar}
              className="px-4 py-2 min-h-11 border border-slate-200 rounded-xl text-sm font-semibold text-slate-600 hover:bg-slate-50 transition-all cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={submitting || (!veiculoFixo && veiculosCarregando)}
              className="px-4 py-2 min-h-11 flex items-center gap-2 bg-primary-600 hover:bg-primary-700 text-white rounded-xl text-sm font-semibold transition-all cursor-pointer disabled:opacity-50"
            >
              {submitting ? (
                <>
                  <span className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  Salvando...
                </>
              ) : (
                editando ? 'Salvar Alterações' : 'Registrar Manutenção'
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
