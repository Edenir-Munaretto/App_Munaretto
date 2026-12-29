// Formatação e normalização de valores monetários no padrão brasileiro (R$).
import { parseDecimalBR } from './numeros';

export function formatarMoeda(valor) {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(Number(valor) || 0);
}

// Número no padrão brasileiro sem o símbolo "R$" (ex.: "1.234,56").
export function formatarNumeroBR(valor) {
  if (valor === null || valor === undefined || valor === '') return '';
  const numero = parseDecimalBR(valor);
  return numero.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// Converte um valor vindo da API/banco (número ou texto legado) para o estado
// numérico do campo de moeda; vazio continua vazio.
export function valorInicialMoeda(valor) {
  if (valor === null || valor === undefined || valor === '') return '';
  if (typeof valor === 'number') return Number.isFinite(valor) ? valor : '';
  return parseDecimalBR(valor);
}
