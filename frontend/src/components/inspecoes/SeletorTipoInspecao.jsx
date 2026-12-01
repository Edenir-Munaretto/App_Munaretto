import React, { useEffect, useRef } from 'react';
import { Check, ChevronRight, ClipboardList, X } from 'lucide-react';
import { ROTULOS_TIPO_RESPOSTA_CURTO, TIPO_RESPOSTA_PADRAO } from './comum';

export default function SeletorTipoInspecao({
  aberto,
  modelos = [],
  modeloSelecionadoId,
  onSelecionar,
  onFechar,
}) {
  const fecharRef = useRef(null);

  useEffect(() => {
    if (!aberto) return undefined;
    const aoTeclar = (evento) => {
      if (evento.key === 'Escape') onFechar?.();
    };
    window.addEventListener('keydown', aoTeclar);
    return () => window.removeEventListener('keydown', aoTeclar);
  }, [aberto, onFechar]);

  useEffect(() => {
    if (aberto) fecharRef.current?.focus();
  }, [aberto]);

  if (!aberto) return null;

  const fecharNoFundo = (evento) => {
    if (evento.target === evento.currentTarget) onFechar?.();
  };

  return (
    <div
      className="fixed inset-0 z-[90] bg-slate-900/40 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4"
      role="presentation"
      onClick={fecharNoFundo}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="seletor-tipo-inspecao-titulo"
        className="w-full sm:max-w-lg max-h-[85dvh] sm:max-h-[80dvh] bg-white rounded-t-3xl sm:rounded-2xl shadow-2xl border border-slate-200 flex flex-col overflow-hidden"
        onClick={(evento) => evento.stopPropagation()}
      >
        <div className="sm:hidden flex justify-center pt-2 pb-1">
          <span className="h-1.5 w-10 rounded-full bg-slate-200" />
        </div>

        <div className="px-4 sm:px-5 py-3.5 border-b border-slate-100 flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-10 h-10 rounded-xl bg-primary-50 text-primary-700 flex items-center justify-center shrink-0">
              <ClipboardList size={18} />
            </span>
            <div className="min-w-0">
              <h3 id="seletor-tipo-inspecao-titulo" className="text-sm font-extrabold text-slate-800">
                Tipo de inspeção
              </h3>
              <p className="text-[11px] text-slate-400">Escolha o checklist desta inspeção.</p>
            </div>
          </div>
          <button
            ref={fecharRef}
            type="button"
            onClick={onFechar}
            className="w-10 h-10 rounded-xl text-slate-400 hover:bg-slate-100 flex items-center justify-center shrink-0"
            aria-label="Fechar seleção de tipo de inspeção"
          >
            <X size={18} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto overscroll-contain p-3 sm:p-4 space-y-2">
          {modelos.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center">
              <ClipboardList size={26} className="mx-auto text-slate-300" />
              <p className="mt-2 text-sm font-bold text-slate-600">Nenhum tipo de inspeção disponível</p>
              <p className="mt-1 text-[11px] text-slate-400">Cadastre um modelo para a atividade selecionada.</p>
            </div>
          ) : modelos.map((modelo) => {
            const selecionado = String(modelo.id) === String(modeloSelecionadoId);
            const quantidade = (modelo.itens || []).length;
            const formato = ROTULOS_TIPO_RESPOSTA_CURTO[modelo.tipo_resposta]
              || ROTULOS_TIPO_RESPOSTA_CURTO[TIPO_RESPOSTA_PADRAO];

            return (
              <button
                key={modelo.id}
                type="button"
                onClick={() => onSelecionar?.(modelo)}
                aria-pressed={selecionado}
                className={`w-full text-left rounded-2xl border p-3.5 transition-colors ${
                  selecionado
                    ? 'border-primary-500 bg-primary-50 ring-1 ring-primary-200'
                    : 'border-slate-200 bg-white hover:border-primary-300 hover:bg-slate-50'
                }`}
              >
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-extrabold text-slate-800 leading-tight">{modelo.nome}</p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-600">
                        {quantidade} item(ns)
                      </span>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-600">
                        {formato}
                      </span>
                      {modelo.tipo_servico && (
                        <span className="rounded-full bg-primary-50 px-2 py-0.5 text-[10px] font-bold text-primary-700">
                          {modelo.tipo_servico}
                        </span>
                      )}
                    </div>
                    {modelo.descricao && (
                      <p className="mt-1.5 text-[11px] text-slate-400 line-clamp-2">{modelo.descricao}</p>
                    )}
                  </div>
                  <span
                    className={`shrink-0 w-7 h-7 rounded-full border flex items-center justify-center ${
                      selecionado
                        ? 'bg-primary-600 border-primary-600 text-white'
                        : 'border-slate-200 text-slate-300'
                    }`}
                  >
                    {selecionado ? <Check size={15} /> : <ChevronRight size={15} />}
                  </span>
                </div>
              </button>
            );
          })}
        </div>

        <div className="px-4 sm:px-5 py-3 border-t border-slate-100 bg-slate-50/70">
          <p className="text-center text-[10px] text-slate-400">
            Os tipos de inspeção são definidos em Modelos e atividades.
          </p>
        </div>
      </div>
    </div>
  );
}
