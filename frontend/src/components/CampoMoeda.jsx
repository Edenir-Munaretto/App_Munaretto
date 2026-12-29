import React from 'react';
import { formatarMoeda, valorInicialMoeda } from '../utils/moeda';

// Campo de moeda no padrão R$ brasileiro (máscara estilo caixa):
// só os dígitos importam; os dois últimos são os centavos.
// Ex.: digitar 150000 -> R$ 1.500,00. Campo vazio continua vazio.
export default function CampoMoeda({ valor, onChange, className, placeholder = 'R$ 0,00', ...props }) {
  const numero = valorInicialMoeda(valor);
  const texto = numero === '' ? '' : formatarMoeda(numero);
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
