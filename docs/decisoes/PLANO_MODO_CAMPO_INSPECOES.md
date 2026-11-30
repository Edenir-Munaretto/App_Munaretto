# Modo Campo — Inspeções abertas até a finalização

> **Status:** implementado em 30/11/2026.
> **Criado em:** 27/11/2026.

## Objetivo

No modo campo (usuário com permissão `inspecoes_campo`):

- a inspeção criada deve permanecer **editável até ser finalizada**, podendo ser
  executada durante o dia ou durante a execução do serviço;
- depois de **finalizada e sincronizada**, ela deixa de aparecer na lista do
  campo; permanecem apenas as abertas (e as que ainda dependem de envio);
- o gestor (permissão `inspecoes`) continua vendo todas as inspeções.

## Comportamento atual (diagnóstico)

- Modo campo é identificado por `gestor === false` em
  `frontend/src/pages/Inspecoes.jsx:49`.
- A edição já é liberada até a finalização:
  - `podeEditar` exige `status === 'rascunho'` (`Inspecoes.jsx:415`);
  - o editor bloqueia respostas/fotos/observações quando
    `status !== 'rascunho'` (`EditorInspecao.jsx:267`);
  - o rascunho fica salvo no IndexedDB e pode ser continuado em outro dia.
- O problema está na listagem: `todos` (`Inspecoes.jsx:369-393`) mistura
  inspeções do servidor e locais **sem filtrar status**. O pacote offline
  também importa as concluídas (`frontend/src/offline/inspecoes.js:285-338`).
  Por isso, após finalizar e sincronizar, a inspeção continua visível no campo.
- `frontend/src/offline/syncInspecoes.js:247-278` só marca
  `pendente_sync: false` depois de enviar respostas/fotos e finalizar no
  servidor — esse é o sinal correto para esconder a inspeção.

## Regra de visibilidade proposta

Em `frontend/src/pages/Inspecoes.jsx`, derivar a lista visível de `todos`:

```js
const inspecoesVisiveis = gestor
  ? todos
  : todos.filter((item) =>
      item.status === 'rascunho' || item.pendente_sync || item.sync_erro,
    );
```

Consequências:

| Situação | Modo campo | Gestor |
| --- | --- | --- |
| Rascunho (sync ou offline) | visível e editável | visível |
| Concluída aguardando sync | visível (com badge de pendência) | visível |
| Concluída com erro de sync | visível (para correção) | visível |
| Concluída finalizada e sincronizada | oculta | visível |
| Cancelada | oculta | visível |

## Mudanças implementadas

1. `frontend/src/pages/Inspecoes.jsx`
   - Criado `inspecoesVisiveis` conforme a regra acima.
   - `inspecoesVisiveis` usado em `filtrados`, na paginação e nos contadores
     `total`, `rascunhos` e `concluidas`.
   - Filtro de status no modo campo: opção padrão “Abertas e pendentes”,
     “Concluídas (pendentes de envio)” e sem “Canceladas”.
   - Lógica de edição/finalização existente não foi alterada.

2. `frontend/src/offline/syncInspecoes.js`
   - Após finalizar e sincronizar sem edição concorrente, remove a cópia local
     (registro, fotos e cache) via `removerInspecaoLocalPorServidor`.

3. `frontend/src/offline/inspecoes.js`
   - O pacote offline baixa apenas `status=rascunho`.
   - A poda remove cópias importadas que deixaram de ser rascunho (ou saíram do
     servidor), junto de fotos locais e cache. Cópias com pendência são
     preservadas.

4. Nenhuma alteração de backend foi necessária.
   - A rota `GET /inspecoes/` já filtra as inspeções do técnico por
     `usuario_id`; a ocultação é de apresentação.
   - O fluxo de finalização/sincronização já marca corretamente
     `pendente_sync`/`sync_erro`.

5. Testes
   - `frontend/src/pages/Inspecoes.test.jsx`: visibilidade no campo, filtro
     reduzido, pendências de envio, abertura de rascunho sincronizado e visão
     do gestor.
   - `frontend/src/offline/inspecoes.test.js`: remoção da cópia após sync,
     retenção quando uma foto falha, pacote apenas de rascunhos e teste de
     isolamento das stores do Modo Campo de O.S.

## Decisões resolvidas

- **Cache local:** apagar a cópia/fotos/cache do aparelho após a
  sincronização; resíduos importados de concluídas são podados no pacote.
- **Filtro de status no campo:** manter “Concluídas (pendentes de envio)” para
  localizar itens aguardando envio; “Canceladas” fica oculta.
- **Pacote offline:** baixar apenas `status=rascunho`.

## Critérios de aceite

- [x] Inspeção criada no campo continua editável enquanto estiver em rascunho,
      inclusive após sincronizar.
- [x] Após finalizar e sincronizar, a inspeção desaparece da lista do campo
      (e a cópia local é removida do aparelho).
- [x] Inspeções pendentes de envio ou com erro de sincronização continuam
      visíveis no campo.
- [x] O gestor continua visualizando todas as inspeções.
- [x] As stores e o fluxo do Modo Campo de O.S. permanecem inalterados
      (teste de isolamento).
- [x] `npm test` e `npm run lint` passam no `frontend`.

## Validação

```powershell
cd frontend
npm test
npm run lint
```

## Referências

- `frontend/src/pages/Inspecoes.jsx`
- `frontend/src/components/inspecoes/EditorInspecao.jsx`
- `frontend/src/offline/inspecoes.js`
- `frontend/src/offline/syncInspecoes.js`
- `frontend/src/pages/Inspecoes.test.jsx`
