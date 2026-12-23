import React, { useState, useEffect } from 'react';
import { Users, Palmtree, Stethoscope, GraduationCap, Wallet } from 'lucide-react';
import { API_URL, apiFetch } from '../api';
import { formatarMoeda } from '../utils/contasPagar';

function Dashboard({ usuarioAtual }) {
  const [stats, setStats] = useState({
    funcionarios: 0,
    ferias: 0,
    asoVencidos: 0,
    asoProximos: 0,
    cursosVigentes: 0,
    cursosProximos: 0,
    cursosVencidos: 0
  });
  const [loading, setLoading] = useState(true);
  const [contasResumo, setContasResumo] = useState(null);
  const [contasLoading, setContasLoading] = useState(false);
  const podeContasPagar = Boolean(usuarioAtual?.permissoes?.includes('contas_pagar'));

  useEffect(() => {
    fetchStats();
  }, []);

  useEffect(() => {
    if (!podeContasPagar) {
      setContasResumo(null);
      return;
    }
    let ativo = true;
    (async () => {
      try {
        setContasLoading(true);
        const res = await apiFetch(`${API_URL}/contas-pagar/resumo`, { retry: 1 });
        if (res.ok && ativo) setContasResumo(await res.json());
      } catch (err) {
        console.error('Erro ao buscar resumo de contas a pagar:', err);
      } finally {
        if (ativo) setContasLoading(false);
      }
    })();
    return () => {
      ativo = false;
    };
  }, [podeContasPagar]);

  const fetchStats = async () => {
    try {
      setLoading(true);
      const res = await apiFetch(`${API_URL}/dashboard/resumo`, { retry: 2 });
      if (!res.ok) {
        setLoading(false);
        return;
      }
      const data = await res.json();

      const asos = data.asos || {};
      const cursos = data.cursos || {};

      setStats({
        funcionarios: data.funcionarios?.ativos ?? data.funcionarios?.total ?? 0,
        ferias: data.ferias?.ativas ?? 0,
        asoVencidos: asos['Vencido'] || 0,
        asoProximos: asos['Próximo ao Vencimento'] || 0,
        cursosVigentes: cursos['Vigente'] || 0,
        cursosProximos: cursos['Próximo ao Vencimento'] || 0,
        cursosVencidos: cursos['Vencido'] || 0
      });
    } catch (err) {
      console.error('Erro ao buscar estatísticas do dashboard:', err);
    } finally {
      setLoading(false);
    }
  };

  const statCards = [
    {
      title: 'Colaboradores Ativos',
      value: stats.funcionarios,
      desc: 'Funcionários ativos no sistema',
      icon: Users,
      color: 'from-blue-500 to-primary-600',
      iconColor: 'text-blue-500'
    },
    {
      title: 'Férias Programadas',
      value: stats.ferias,
      desc: 'Colaboradores agendados/gozando',
      icon: Palmtree,
      color: 'from-amber-500 to-orange-600',
      iconColor: 'text-amber-500'
    },
    {
      title: 'ASO Vencidos e Próximos',
      value: stats.asoVencidos + stats.asoProximos,
      desc: `${stats.asoVencidos} vencido(s) • ${stats.asoProximos} próximo(s)`,
      icon: Stethoscope,
      color: 'from-rose-500 to-red-600',
      iconColor: 'text-rose-500'
    }
  ];

  return (
    <div className="space-y-6">

      {/* Welcome Card */}
      <div className="bg-gradient-to-r from-slate-900 via-slate-800 to-primary-950 text-white rounded-2xl p-6 shadow-xl relative overflow-hidden">
        <div className="absolute right-0 bottom-0 top-0 w-1/3 bg-[radial-gradient(circle_at_right,rgba(14,144,233,0.15),transparent)] pointer-events-none" />
        <div className="relative z-10 max-w-2xl">
          <span className="bg-primary-500/20 text-primary-300 text-xs px-3 py-1 rounded-full font-bold uppercase tracking-wider">
            Painel Geral
          </span>
          <h2 className="text-3xl font-extrabold mt-3 tracking-tight">
            Olá, Bem-vindo ao App Munaretto!
          </h2>
          <p className="text-slate-300 mt-2 leading-relaxed text-sm md:text-base">
            Gerencie contratos de clientes, calcule lançamentos mensais das usinas solares com divisões societárias automáticas e acompanhe as datas limites de férias de sua equipe em uma única plataforma web centralizada.
          </p>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {statCards.map((card, idx) => {
          const Icon = card.icon;
          return (
            <div key={idx} className="bg-white rounded-2xl p-6 border border-slate-100 shadow-sm flex items-center justify-between hover:shadow-md transition-all duration-200">
              <div className="space-y-2">
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{card.title}</p>
                {loading ? (
                  <div className="h-8 w-16 bg-slate-100 animate-pulse rounded" />
                ) : (
                  <h3 className="text-2xl font-black text-slate-800">{card.value}</h3>
                )}
                <p className="text-xs text-slate-500">{card.desc}</p>
              </div>
              <div className={`p-4 rounded-xl bg-slate-50 ${card.iconColor}`}>
                <Icon size={24} />
              </div>
            </div>
          );
        })}
      </div>

      {podeContasPagar && (
        <div className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm space-y-4">
          <div className="flex items-center justify-between gap-3 pb-2 border-b border-slate-100">
            <h4 className="font-bold text-slate-800 flex items-center gap-2">
              <Wallet className="text-primary-500" size={20} />
              Contas a Pagar
            </h4>
            <span className="text-[10px] font-bold text-slate-400 uppercase">Resumo do módulo</span>
          </div>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {[
              ['Vence hoje', contasResumo?.vence_hoje, 'border-l-amber-500'],
              ['Próximos 7 dias', contasResumo?.proximos_7_dias, 'border-l-sky-500'],
              ['Atrasados', contasResumo?.atrasados, 'border-l-rose-500'],
              ['Pago no mês', contasResumo?.pago_no_mes, 'border-l-emerald-500'],
            ].map(([rotulo, card, borda]) => (
              <div key={rotulo} className={`rounded-xl bg-slate-50 border border-slate-100 border-l-4 ${borda} p-3`}>
                <p className="text-[10px] font-bold text-slate-400 uppercase">{rotulo}</p>
                {contasLoading ? (
                  <div className="h-6 w-24 bg-slate-200 animate-pulse rounded mt-1" />
                ) : (
                  <p className="font-black text-slate-800 mt-1">{formatarMoeda(card?.valor || 0)}</p>
                )}
                <p className="text-[10px] text-slate-500">{card?.quantidade || 0} registro(s)</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Main Sections */}
      <div className="grid grid-cols-1 gap-6">

        {/* Cursos / Treinamentos */}
        <div className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm space-y-4">
          <h4 className="font-bold text-slate-800 flex items-center gap-2 pb-2 border-b border-slate-100">
            <GraduationCap className="text-primary-500" />
            Cursos e Treinamentos
          </h4>

          <div className="space-y-3">
            {loading ? (
              <div className="space-y-2">
                {[0, 1, 2].map(i => <div key={i} className="h-8 bg-slate-100 animate-pulse rounded" />)}
              </div>
            ) : (
              <div className="divide-y divide-slate-100 text-xs">
                {[
                  { label: 'Vigentes', value: stats.cursosVigentes, colorDot: 'border-emerald-500', colorBadge: 'bg-emerald-50 text-emerald-700' },
                  { label: 'Próximos ao Vencimento', value: stats.cursosProximos, colorDot: 'border-amber-500', colorBadge: 'bg-amber-50 text-amber-700' },
                  { label: 'Vencidos', value: stats.cursosVencidos, colorDot: 'border-rose-500', colorBadge: 'bg-rose-50 text-rose-700' }
                ].map((item, idx) => (
                  <div key={idx} className="flex justify-between items-center py-2.5">
                    <div className="flex items-center gap-2">
                      <div className={`w-2 h-2 rounded-full bg-slate-900 border-l-4 ${item.colorDot}`} />
                      <span className="font-bold text-slate-700">{item.label}</span>
                    </div>
                    <span className={`${item.colorBadge} font-extrabold px-2 py-0.5 rounded text-[10px]`}>
                      {item.value}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

      </div>

    </div>
  );
}

export default Dashboard;
