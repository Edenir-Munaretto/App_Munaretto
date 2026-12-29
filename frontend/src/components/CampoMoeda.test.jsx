import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import CampoMoeda from './CampoMoeda';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function digitar(input, valor) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(input, valor);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

describe('CampoMoeda', () => {
  let container;
  let root;

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  it('exibe R$ e emite o valor numérico mascarado', async () => {
    const onChange = vi.fn();
    await act(async () => {
      root.render(<CampoMoeda name="valor" valor={1234.5} onChange={onChange} />);
    });
    const input = container.querySelector('input[name="valor"]');
    expect(input.value).toMatch(/^R\$\s?1\.234,50$/);

    await act(async () => digitar(input, '150000'));
    expect(onChange).toHaveBeenCalledWith(1500);

    await act(async () => digitar(input, ''));
    expect(onChange).toHaveBeenLastCalledWith('');
  });

  it('aceita texto legado no valor inicial', async () => {
    await act(async () => {
      root.render(<CampoMoeda valor="40.000,00" onChange={() => {}} />);
    });
    expect(container.querySelector('input').value).toMatch(/^R\$\s?40\.000,00$/);
  });
});
