import React, { useEffect, useMemo, useRef, useState } from 'react';

const CLASSE_INPUT =
  'w-full min-h-11 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-semibold text-slate-800 outline-none focus:border-primary-500 focus:ring-2 focus:ring-primary-500/20 disabled:bg-slate-100 disabled:text-slate-500';

function normalizar(valor) {
  return String(valor ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function somenteDigitos(valor) {
  return String(valor ?? '').replace(/\D/g, '');
}

function textoBusca(fornecedor) {
  return [
    normalizar(fornecedor?.nome),
    normalizar(fornecedor?.cpf_cnpj),
    somenteDigitos(fornecedor?.cpf_cnpj),
  ]
    .filter(Boolean)
    .join(' ');
}

export default function FornecedorAutocomplete({
  fornecedores = [],
  value,
  disabled = false,
  onChange,
  placeholder = 'Digite o nome ou CNPJ do fornecedor...',
  name = 'fornecedor_busca',
  className = '',
  inputClassName = CLASSE_INPUT,
  abrirAoFocar = false,
  mostrarOpcaoTodos = false,
  mostrarLimpar = false,
  reverterSemSelecao = false,
}) {
  const selecionado = useMemo(
    () => fornecedores.find((fornecedor) => String(fornecedor.id) === String(value)) || null,
    [fornecedores, value],
  );
  const [termo, setTermo] = useState(() => selecionado?.nome || '');
  const [aberto, setAberto] = useState(false);
  const [indiceAtivo, setIndiceAtivo] = useState(-1);
  const editando = useRef(false);
  const itemRefs = useRef({});
  const timerBlur = useRef(null);

  useEffect(() => {
    if (editando.current && !selecionado) return;
    setTermo(selecionado?.nome || '');
  }, [selecionado]);

  useEffect(
    () => () => {
      if (timerBlur.current) clearTimeout(timerBlur.current);
    },
    [],
  );

  const sugestoes = useMemo(() => {
    const busca = normalizar(termo);
    if (!busca) return abrirAoFocar ? fornecedores.slice(0, 8) : [];
    return fornecedores.filter((fornecedor) => textoBusca(fornecedor).includes(busca)).slice(0, 8);
  }, [fornecedores, termo, abrirAoFocar]);

  useEffect(() => {
    setIndiceAtivo(-1);
  }, [sugestoes]);

  useEffect(() => {
    if (indiceAtivo < 0) return;
    const item = itemRefs.current[sugestoes[indiceAtivo]?.id];
    if (typeof item?.scrollIntoView === 'function') {
      item.scrollIntoView({ block: 'nearest' });
    }
  }, [indiceAtivo, sugestoes]);

  const escolher = (fornecedor) => {
    editando.current = false;
    setTermo(fornecedor.nome || '');
    setAberto(false);
    setIndiceAtivo(-1);
    onChange?.(fornecedor, fornecedor.nome || '');
  };

  const limparSelecao = () => {
    if (timerBlur.current) clearTimeout(timerBlur.current);
    editando.current = false;
    setTermo('');
    setAberto(false);
    setIndiceAtivo(-1);
    onChange?.(null, '');
  };

  const aoDigitar = (texto) => {
    editando.current = true;
    setTermo(texto);
    setAberto(true);
    setIndiceAtivo(-1);
    if (!selecionado || texto.trim() !== String(selecionado.nome || '').trim()) {
      onChange?.(null, texto);
    }
  };

  const aoTeclar = (evento) => {
    if (disabled) return;
    const tecla = evento.key || evento.code;
    const desce = tecla === 'ArrowDown' || tecla === 'Down';
    const sobe = tecla === 'ArrowUp' || tecla === 'Up';

    if (desce || sobe) {
      evento.preventDefault();
      if (!sugestoes.length) return;
      setAberto(true);
      setIndiceAtivo((anterior) => {
        if (desce) return (anterior + 1) % sugestoes.length;
        return anterior <= 0 ? sugestoes.length - 1 : anterior - 1;
      });
    } else if (tecla === 'Enter') {
      if (aberto && sugestoes.length > 0) {
        evento.preventDefault();
        const alvo = sugestoes[indiceAtivo >= 0 ? indiceAtivo : 0];
        if (alvo) escolher(alvo);
      }
    } else if (tecla === 'Escape' || tecla === 'Esc') {
      setAberto(false);
      setIndiceAtivo(-1);
      if (reverterSemSelecao) {
        editando.current = false;
        setTermo(selecionado?.nome || '');
      }
    }
  };

  const fecharComAtraso = () => {
    if (timerBlur.current) clearTimeout(timerBlur.current);
    timerBlur.current = setTimeout(() => {
      setAberto(false);
      setIndiceAtivo(-1);
      if (reverterSemSelecao) {
        editando.current = false;
        setTermo(selecionado?.nome || '');
      }
    }, 150);
  };

  const mostrarLista = aberto && !disabled && (termo.trim() || abrirAoFocar);
  const temLimpar = mostrarLimpar && !disabled && termo;
  const estiloInput = temLimpar ? { paddingRight: '2.1rem' } : undefined;

  return (
    <div className={`relative ${className}`}>
      <input
        type="text"
        name={name}
        value={termo}
        disabled={disabled}
        onChange={(e) => aoDigitar(e.target.value)}
        onKeyDown={aoTeclar}
        onFocus={() => {
          if (termo.trim() || abrirAoFocar) setAberto(true);
        }}
        onBlur={fecharComAtraso}
        autoComplete="off"
        placeholder={placeholder}
        className={inputClassName}
        style={estiloInput}
        aria-autocomplete="list"
        aria-expanded={aberto}
      />
      {temLimpar && (
        <button
          type="button"
          onMouseDown={(evento) => evento.preventDefault()}
          onClick={limparSelecao}
          aria-label="Limpar fornecedor"
          title="Limpar fornecedor"
          className="absolute right-2 top-1/2 -translate-y-1/2 w-6 h-6 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-100 flex items-center justify-center text-base font-bold leading-none cursor-pointer"
        >
          &times;
        </button>
      )}

      {mostrarLista && (
        <div className="absolute z-40 left-0 right-0 mt-1 bg-white border border-slate-200 rounded-xl shadow-lg overflow-hidden">
          {mostrarOpcaoTodos && (
            <button
              type="button"
              onMouseDown={(evento) => evento.preventDefault()}
              onClick={limparSelecao}
              className="w-full text-left px-3.5 py-2.5 border-b border-slate-100 text-xs font-bold text-primary-700 hover:bg-primary-50 transition-colors cursor-pointer"
            >
              Todos os fornecedores
            </button>
          )}
          {sugestoes.length > 0 ? (
            <ul className="max-h-64 overflow-y-auto">
              {sugestoes.map((fornecedor, indice) => (
                <li key={fornecedor.id} className="border-b border-slate-50 last:border-0">
                  <button
                    type="button"
                    ref={(elemento) => {
                      itemRefs.current[fornecedor.id] = elemento;
                    }}
                    onMouseDown={(evento) => {
                      evento.preventDefault();
                      escolher(fornecedor);
                    }}
                    onMouseEnter={() => setIndiceAtivo(indice)}
                    className={`w-full text-left px-3.5 py-2.5 transition-colors cursor-pointer ${
                      indice === indiceAtivo
                        ? 'bg-primary-100 ring-2 ring-inset ring-primary-200'
                        : 'hover:bg-primary-50'
                    }`}
                  >
                    <span
                      className={`block text-sm font-bold truncate ${
                        indice === indiceAtivo ? 'text-primary-900' : 'text-slate-800'
                      }`}
                    >
                      {fornecedor.nome}
                    </span>
                    <span className="block text-xs text-slate-400 truncate">
                      {fornecedor.cpf_cnpj || 'Sem CNPJ/CPF'}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-3.5 py-2.5 text-xs font-semibold text-slate-400">
              {termo.trim()
                ? `Nenhum fornecedor encontrado para “${termo.trim()}”.`
                : 'Nenhum fornecedor cadastrado.'}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
