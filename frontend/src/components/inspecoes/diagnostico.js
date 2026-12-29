// Diagnóstico leve do módulo Inspeções (não interfere nos demais módulos).
// Guarda um histórico curto em localStorage para investigar fechamentos
// inesperados do editor (recarga/recriação da página, segundo plano etc.).

import { gravarLocal, lerLocal } from '../../utils/storage';

const CHAVE = 'munaretto_diag_inspecoes';
const LIMITE_EVENTOS = 60;

// Muda a cada carga da página: permite detectar que houve recarga completa.
export const BOOT_ID = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

function lerEventos() {
  try {
    const dados = JSON.parse(lerLocal(CHAVE) || '[]');
    return Array.isArray(dados) ? dados : [];
  } catch {
    return [];
  }
}

export function registrarEventoInspecao(evento, detalhe = null) {
  try {
    const eventos = lerEventos();
    const registro = { em: new Date().toISOString(), boot: BOOT_ID, evento };
    if (detalhe && typeof detalhe === 'object') {
      for (const [chave, valor] of Object.entries(detalhe)) {
        if (['string', 'number', 'boolean'].includes(typeof valor)) registro[chave] = valor;
      }
    }
    eventos.push(registro);
    gravarLocal(CHAVE, JSON.stringify(eventos.slice(-LIMITE_EVENTOS)));
  } catch {
    /* diagnóstico é best-effort e nunca derruba a tela */
  }
}

export function lerEventosInspecao() {
  return lerEventos();
}
