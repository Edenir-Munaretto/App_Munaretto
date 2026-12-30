# Módulo Inspeções

> **Status:** implementado (nov/2026).
>
> Checklists configuráveis, inspeções de campo offline, fotos, PDF com
> assinaturas e vínculo com obras.

## Decisões

- **Atividade** é um cadastro configurável (seed: “Segurança”) e o **Tipo de
  Inspeção** é um modelo de checklist vinculado à atividade.
- **Formato de resposta configurável por modelo:** Conforme/Não Conforme/N/A
  (padrão) ou Sim/Não/N/A. Este último é usado no checklist do caminhão
  guindauto, onde “Não” não significa, por si só, não conformidade.
- **Tipo de serviço** é um campo separado no modelo, copiado para a inspeção e
  exibido no PDF (ex.: “Guindauto”).
- **Orientações de segurança** são um texto opcional por modelo, copiado como
  snapshot para a inspeção e exibido como última página do PDF. O modelo também
  pode apontar para uma **página pronta** (`orientacoes_pdf`), que é anexada
  exatamente como no modelo em papel (inclusive imagens); sem ela, vale o texto.
- **Funcionário** e **Equipe inspecionada** são opcionais e mutuamente
  exclusivos: preencher um limpa e desabilita o outro (o encarregado permanece).
  Exceção de compatibilidade: a sincronização aceita registros legados criados
  antes da regra com os dois vínculos preenchidos, preservando ambos para não
  perder inspeções em andamento. **Veículo** e **Setor** são texto livre.
  **Obra** é opcional (quando vinculada, entra na contagem do Painel da Obra).
- **Inspetor** é pré-preenchido com o usuário logado; o gestor pode alterar.
- **Assinaturas** são automáticas para todos os modelos, sem filtro por cargo:
  funcionário selecionado assina sozinho; equipe selecionada assina com todos os
  membros ativos; sem seleção, vale a lista explícita (compatibilidade) ou o
  inspetor como fallback. Nos registros legados sincronizados com funcionário e
  equipe juntos, a lista explícita salva no aparelho é preservada (se vazia,
  aplica-se a regra padrão). A coluna `assinatura_cargo` permanece no banco
  apenas por compatibilidade e não é mais usada.
- **PDF gerado no servidor** (`fpdf2`), com capa, tabela do checklist,
  observações gerais, fotos, assinaturas (Técnico de Segurança do Trabalho,
  Responsável Empresa e pessoas presentes) e, quando o modelo tiver,
  a página de orientações de segurança no final.
- **Permissões:** `inspecoes` (gestor) e `inspecoes_campo` (técnico, vê apenas
  as próprias inspeções).
- **Offline:** rascunho criado no IndexedDB com snapshot do checklist; fotos em
  Blob; sincronização automática em Wi-Fi (e botão manual).

## Banco (schema.sql)

- `inspecao_atividades`, `inspecao_modelos` (`tipo_resposta`, `tipo_servico`,
  `instrucoes`, `orientacoes_pdf`; `assinatura_cargo` legado),
  `inspecao_modelo_grupos`, `inspecao_modelo_itens`;
- `inspecoes` (snapshot de `tipo_resposta`/`tipo_servico`/`instrucoes`/
  `orientacoes_pdf`; `assinatura_cargo` legado), `inspecao_itens`, `inspecao_respostas`
  (aceita C/NC/NA e Sim/Não/N/A), `inspecao_fotos`, `inspecao_assinantes`;
- `inspecao_sync_ops` (idempotência por `dispositivo + id_local`).

Rode o `backend/schema.sql` no Supabase antes do deploy do backend novo. A
atividade “Segurança” é criada de forma idempotente. O schema também cria, se
ainda não existir, o modelo **“Inspeção de Segurança do Caminhão Guindauto”**
com 6 grupos e 32 itens (formato Sim/Não/N/A, tipo de serviço Guindauto), o
modelo **“Inspeção de Segurança - Disco de Tacógrafo”** com 7 itens e a página
de orientações, o modelo **“Inspeção de Segurança do Sistema de Escalada em
Altura”** com 16 itens e a página exata de orientações, e o modelo
**“Inspeção de Segurança do Trabalho - Construção e Manutenção”** com 7 grupos
e 43 itens (sem página de orientações — a última página do modelo em papel é em
branco). Para aplicar apenas os modelos, use os scripts em `backend/scripts/`.

## API (`/api/inspecoes`)

- `GET /opcoes` — atividades, modelos, obras, funcionários e equipes;
- CRUD de atividades e modelos (escrita restrita ao gestor);
- `GET /` e `GET /{id}` — lista/detalhe (campo vê apenas as próprias);
- `POST /` e `POST /{id}/finalizar` — criação e conclusão;
- `POST /{id}/fotos` — evidências por item (idempotentes no sync);
- `POST /{id}/cancelar`, `DELETE /{id}` — gestão;
- `GET /{id}/pdf` — relatório para impressão/assinatura;
- `POST /sincronizar` — criação/atualização/finalização offline em lote.

Regras de conclusão: todos os itens respondidos; no formato
Conforme/Não Conforme/N/A, “Não Conforme” exige observação; no formato
Sim/Não/N/A, a observação é geral da inspeção. Itens que exigem foto precisam
de pelo menos uma evidência (exceto N/A).

## Frontend

- **Nova Inspeção:** Data, Inspetor, Obra (autocomplete por nome/Nota PS e
  cliente), Local, Atividade, Tipo de Inspeção, Tipo de serviço, Funcionário,
  Equipe inspecionada, Encarregado, Veículo, Setor, assinantes e “Iniciar”.
- **Editor:** checklist por grupos, respostas dinâmicas (C/NC/N/A ou
  Sim/Não/N/A), observações gerais, câmera/galeria, progresso e finalização.
- **Lista:** filtros (obra, atividade, status, busca), status de sincronização,
  PDF, exclusão de rascunhos.
- **Modelos e atividades:** cadastro de grupos, perguntas, classificação,
  formato de resposta, tipo de serviço, instruções da última página do PDF,
  página pronta de orientações (Tacógrafo, Escalada em Altura) e item que exige
  foto.
- **Offline:** stores `insp_*` no IndexedDB (`munaretto-campo`, v5), pacote de
  consulta, cache de fotos e modal de pendências.
- **Painel da Obra:** card com inspeções concluídas/total da obra.

## Como testar

1. Rodar o schema novo no Supabase e subir backend/frontend.
2. Liberar as permissões `inspecoes` e/ou `inspecoes_campo` em **Configurações**
   e cadastrar uma atividade/modelo em **Inspeções → Modelos e atividades**.
3. Criar uma inspeção, preencher o checklist e anexar as fotos.
4. Com o DevTools → Network → Offline: criar/editar uma inspeção e tirar fotos.
5. Voltar ao Wi-Fi: sincronização automática (ou botão “Sincronizar”), conferir
   no servidor e gerar o PDF.
6. Abrir uma obra no Controle de O.S e conferir o card de inspeções.

## Verificação

- Backend: `pytest backend/tests` (501 testes) e `ruff check`.
- Frontend: `npm run lint`, `npm test` (107 testes) e `npm run build`.
