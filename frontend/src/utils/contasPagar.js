import { formatarMoeda } from './moeda';

export { formatarMoeda };

export const TIPOS_DOCUMENTO = [
  'Nota Fiscal',
  'Boleto',
  'Pix',
  'Diversas',
  'Aluguel',
  'Imposto',
  'Folha Pag.',
];

export const FORMAS_PAGAMENTO = [
  { value: 'boleto', label: 'Boleto' },
  { value: 'dda', label: 'DDA' },
  { value: 'pix', label: 'Pix' },
  { value: 'ted', label: 'TED' },
  { value: 'dinheiro', label: 'Dinheiro' },
  { value: 'cartao', label: 'Cartão' },
];

// Tipos de documento que sugerem automaticamente a forma de pagamento.
// Os demais tipos mantêm a forma escolhida pelo usuário.
export const FORMA_PAGAMENTO_POR_TIPO_DOCUMENTO = {
  Pix: 'pix',
  Boleto: 'boleto',
};

export function formaPagamentoParaTipoDocumento(tipoDocumento) {
  return FORMA_PAGAMENTO_POR_TIPO_DOCUMENTO[String(tipoDocumento || '').trim()] || null;
}

export const STATUS_CONTAS = ['Em aberto', 'Aberto', 'Parcial', 'Vencido', 'Pago', 'Cancelado'];

export function formatarData(valor) {
  if (!valor) return '-';
  const texto = String(valor).slice(0, 10);
  const partes = texto.split('-');
  if (partes.length === 3) return `${partes[2]}/${partes[1]}/${partes[0]}`;
  return texto;
}

export function formatarDataHora(valor) {
  if (!valor) return '-';
  const data = new Date(valor);
  if (Number.isNaN(data.getTime())) return String(valor);
  return data.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

export function hojeISO() {
  const agora = new Date();
  const ano = agora.getFullYear();
  const mes = String(agora.getMonth() + 1).padStart(2, '0');
  const dia = String(agora.getDate()).padStart(2, '0');
  return `${ano}-${mes}-${dia}`;
}

export function somarMesesISO(dataISO, meses) {
  const [ano, mes, dia] = String(dataISO).slice(0, 10).split('-').map(Number);
  const indice = (mes - 1) + meses;
  const anoFinal = ano + Math.floor(indice / 12);
  const mesFinal = ((indice % 12) + 12) % 12 + 1;
  const ultimoDia = new Date(Date.UTC(anoFinal, mesFinal, 0)).getUTCDate();
  const diaFinal = Math.min(dia, ultimoDia);
  return `${anoFinal}-${String(mesFinal).padStart(2, '0')}-${String(diaFinal).padStart(2, '0')}`;
}

export function valorLiquidoTitulo(valorTotal, desconto = 0) {
  return Math.max(
    0,
    Math.round(((Number(valorTotal) || 0) - (Number(desconto) || 0)) * 100) / 100,
  );
}

export function dividirParcelas(valorTotal, desconto, quantidade, dataVencimento) {
  const qtd = Math.max(1, Math.trunc(Number(quantidade) || 1));
  const liquidoCentavos = Math.max(
    0,
    Math.round(((Number(valorTotal) || 0) - (Number(desconto) || 0)) * 100),
  );
  const base = Math.floor(liquidoCentavos / qtd);
  const resto = liquidoCentavos - base * qtd;
  const parcelas = [];
  for (let i = 0; i < qtd; i += 1) {
    const centavos = base + (i === qtd - 1 ? resto : 0);
    parcelas.push({
      numero: i + 1,
      data_vencimento: somarMesesISO(dataVencimento || hojeISO(), i),
      valor: centavos / 100,
    });
  }
  return parcelas;
}

export function somarParcelas(parcelas) {
  return (parcelas || []).reduce((total, parcela) => total + Math.round((Number(parcela?.valor) || 0) * 100), 0) / 100;
}

export function validarParcelas(parcelas, valorTotal, desconto = 0) {
  if (!parcelas || parcelas.length === 0) return 'Informe ao menos uma parcela.';
  const liquido = valorLiquidoTitulo(valorTotal, desconto);
  if (liquido <= 0) return 'O valor total menos o desconto deve ser maior que zero.';
  for (let i = 0; i < parcelas.length; i += 1) {
    const parcela = parcelas[i];
    if (!parcela?.data_vencimento) return `Informe o vencimento da parcela ${i + 1}.`;
    if (!(Number(parcela?.valor) > 0)) return `O valor da parcela ${i + 1} deve ser maior que zero.`;
  }
  const soma = somarParcelas(parcelas);
  if (Math.abs(soma - liquido) > 0.01) {
    return `A soma das parcelas (${formatarMoeda(soma)}) deve fechar com ${formatarMoeda(liquido)}.`;
  }
  return null;
}

export function calcularPrevisaoBaixa({ saldo, valorPago, juros = 0, multa = 0, desconto = 0 }) {
  const saldoDisponivel = Number(saldo) || 0;
  const principal = Number(valorPago) || 0;
  const jurosNum = Number(juros) || 0;
  const multaNum = Number(multa) || 0;
  const descontoNum = Number(desconto) || 0;
  if (principal <= 0) return { erro: 'O valor pago deve ser maior que zero.', saldoRestante: saldoDisponivel, desembolso: 0 };
  if (jurosNum < 0 || multaNum < 0 || descontoNum < 0) {
    return { erro: 'Juros, multa e desconto não podem ser negativos.', saldoRestante: saldoDisponivel, desembolso: 0 };
  }
  const abatimento = Math.round((principal + descontoNum) * 100) / 100;
  if (abatimento > Math.round((saldoDisponivel + 0.01) * 100) / 100) {
    return { erro: 'A baixa excede o saldo em aberto da parcela.', saldoRestante: saldoDisponivel, desembolso: 0 };
  }
  const saldoRestante = Math.max(0, Math.round((saldoDisponivel - abatimento) * 100) / 100);
  const desembolso = Math.round((principal + jurosNum + multaNum) * 100) / 100;
  return { erro: null, saldoRestante, desembolso };
}

export function novoIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `cp-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function rotuloFormaPagamento(valor) {
  const encontrado = FORMAS_PAGAMENTO.find((forma) => forma.value === String(valor || '').toLowerCase());
  return encontrado?.label || valor || '-';
}

export function percentualPago(parcela) {
  const valor = Number(parcela?.valor) || 0;
  const pago = Number(parcela?.valor_pago) || 0;
  const desconto = Number(parcela?.desconto_baixas) || 0;
  if (valor <= 0) return 100;
  return Math.min(100, Math.round(((pago + desconto) / valor) * 100));
}
