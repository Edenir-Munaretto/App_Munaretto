import { describe, expect, it } from 'vitest';

import { formatarMoeda, formatarNumeroBR, valorInicialMoeda } from './moeda';

describe('moeda', () => {
  it('formata no padrão R$ brasileiro', () => {
    expect(formatarMoeda(1234.5)).toMatch(/^R\$\s?1\.234,50$/);
    expect(formatarMoeda(-50)).toMatch(/^-R\$\s?50,00$/);
    expect(formatarMoeda(null)).toMatch(/^R\$\s?0,00$/);
  });

  it('formata número BR sem símbolo para armazenamento', () => {
    expect(formatarNumeroBR(40000)).toBe('40.000,00');
    expect(formatarNumeroBR('25000')).toBe('25.000,00');
    expect(formatarNumeroBR('')).toBe('');
  });

  it('converte valores legados para o estado numérico do campo', () => {
    expect(valorInicialMoeda(1200)).toBe(1200);
    expect(valorInicialMoeda('40.000,00')).toBe(40000);
    expect(valorInicialMoeda('R$ 1.234,56')).toBe(1234.56);
    expect(valorInicialMoeda('25000')).toBe(25000);
    expect(valorInicialMoeda('')).toBe('');
    expect(valorInicialMoeda(null)).toBe('');
  });
});
