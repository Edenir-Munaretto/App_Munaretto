import { describe, expect, it } from 'vitest';
import {
  calcularPrevisaoBaixa,
  dividirParcelas,
  formatarData,
  formatarMoeda,
  formaPagamentoParaTipoDocumento,
  rotuloFormaPagamento,
  somarMesesISO,
  somarParcelas,
  validarParcelas,
  valorLiquidoTitulo,
} from './contasPagar';

describe('contasPagar utils', () => {
  it('soma meses ajustando ao último dia do mês', () => {
    expect(somarMesesISO('2024-01-31', 1)).toBe('2024-02-29');
    expect(somarMesesISO('2025-01-31', 1)).toBe('2025-02-28');
    expect(somarMesesISO('2026-12-15', 2)).toBe('2027-02-15');
  });

  it('divide parcelas mensais ajustando centavos na última parcela', () => {
    const parcelas = dividirParcelas(100, 0, 3, '2026-01-31');
    expect(parcelas.map((p) => p.data_vencimento)).toEqual(['2026-01-31', '2026-02-28', '2026-03-31']);
    expect(parcelas.map((p) => p.valor)).toEqual([33.33, 33.33, 33.34]);
    expect(somarParcelas(parcelas)).toBe(100);
  });

  it('calcula o valor líquido do título para parcela única', () => {
    expect(valorLiquidoTitulo(1000, 100)).toBe(900);
    expect(valorLiquidoTitulo(100.555, 0)).toBe(100.56);
    expect(valorLiquidoTitulo('', 0)).toBe(0);
    expect(valorLiquidoTitulo(50, 80)).toBe(0);
  });

  it('divide valor líquido com desconto', () => {
    const parcelas = dividirParcelas(100, 10, 4, '2026-05-10');
    expect(parcelas.map((p) => p.valor)).toEqual([22.5, 22.5, 22.5, 22.5]);
    expect(validarParcelas(parcelas, 100, 10)).toBeNull();
    expect(validarParcelas(parcelas, 100, 0)).toContain('soma das parcelas');
    expect(validarParcelas([], 100, 0)).toContain('ao menos uma parcela');
    expect(validarParcelas([{ data_vencimento: '2026-01-01', valor: 0 }], 0, 0)).toContain('maior que zero');
  });

  it('calcula previsão de baixa com juros, multa e desconto', () => {
    const previsao = calcularPrevisaoBaixa({ saldo: 100, valorPago: 40, juros: 5, multa: 2, desconto: 10 });
    expect(previsao).toEqual({ erro: null, saldoRestante: 50, desembolso: 47 });
    expect(calcularPrevisaoBaixa({ saldo: 100, valorPago: 95, desconto: 10 }).erro).toContain('excede');
    expect(calcularPrevisaoBaixa({ saldo: 100, valorPago: 0 }).erro).toContain('maior que zero');
    expect(calcularPrevisaoBaixa({ saldo: 100, valorPago: 50, juros: -1 }).erro).toContain('negativos');
  });

  it('formata moeda, data e forma de pagamento', () => {
    expect(formatarMoeda(1234.5)).toMatch(/R\$\s?1\.234,50/);
    expect(formatarData('2026-10-05')).toBe('05/10/2026');
    expect(formatarData(null)).toBe('-');
    expect(rotuloFormaPagamento('pix')).toBe('Pix');
    expect(rotuloFormaPagamento('cartao')).toBe('Cartão');
    expect(rotuloFormaPagamento('')).toBe('-');
  });

  it('sugere forma de pagamento apenas para Pix e Boleto', () => {
    expect(formaPagamentoParaTipoDocumento('Pix')).toBe('pix');
    expect(formaPagamentoParaTipoDocumento('Boleto')).toBe('boleto');
    expect(formaPagamentoParaTipoDocumento('Nota Fiscal')).toBeNull();
    expect(formaPagamentoParaTipoDocumento('Diversas')).toBeNull();
    expect(formaPagamentoParaTipoDocumento('')).toBeNull();
  });
});
