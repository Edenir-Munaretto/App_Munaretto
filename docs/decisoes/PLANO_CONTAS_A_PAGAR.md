# Plano — Módulo Contas a Pagar

> **Objetivo:** controlar as obrigações financeiras (NFs, boletos, impostos,
> aluguéis etc.) desde o lançamento até a quitação, com parcelas individuais,
> baixas totais/parciais e integração automática com o módulo Contabilidade
> (Comprovantes), que continua sendo o extrato de pagamentos.
>
> **Status:** implementado no repositório (backend, frontend, relatórios e testes).
> Antes do deploy, aplicar `backend/scripts/criar_contas_pagar.sql` (ou o
> `schema.sql` completo) no Supabase.

## Decisões de produto (fechadas)

- Parcelas individuais mensais (30/60/90 = 1/2/3 meses), com baixa por parcela.
- Integração: **cada baixa gera automaticamente um lançamento em `comprovantes`**
  (vinculado ao título/parcela); o estorno da baixa remove o lançamento gerado.
  Título do tipo `Nota Fiscal` gera o comprovante de pagamento como `Diversas`
  (layout de pagamento), citando a NF na descrição; os demais tipos mantêm o
  próprio tipo. Multa é somada em `valor_juros` no comprovante.
- Cadastro dedicado de **fornecedores**, com sugestão automática na importação
  e **cadastro rápido no modal do título** (`+ Novo fornecedor`).
- **Numeração visível** do título: `CP-<ANO>-<NNNN>` (sequencial por ano, único).
- **Categorias** em texto livre com sugestões das já usadas.
- **Permissão própria** do módulo: `contas_pagar`.
- **Comprovantes antigos:** não há migração; permanecem intactos na Contabilidade.
- Escopo do módulo: **recorrência de despesas fixas** (com aviso de pendências do
  mês), **central de relatórios completa** (9 tipos, em PDF e XLSX, cobrindo
  fornecedor, período, vencimentos, pagamentos, atrasos, previsão, recorrências
  e auditoria), **importação XLSX** (modelo + prévia + relatório de erros),
  **baixa em lote** (várias parcelas na mesma data/forma, com valores editáveis
  item a item e um comprovante por baixa), **paginação server-side**,
  **idempotência das baixas**, **auditoria/histórico** e **alertas de vencimento**
  (resumo no Dashboard + sino).
- **Relatórios:** geração sob demanda (síncrona), sem persistir arquivos nem
  criar tabela; todos os tipos são emitidos em PDF e XLSX com os mesmos filtros
  e totais.
- **Bases de data explícitas:** posição/aging são snapshot de hoje; pagamentos
  usam `data_pagamento`; vencimentos usam a data de vencimento da parcela; não
  há saldo retroativo porque valores, parcelas e cancelamentos não são
  versionados.

---

## 1. Contexto atual (validado no código)

- **Contabilidade/Comprovantes** (`backend/routers/comprovantes.py`,
  `frontend/src/pages/Comprovantes.jsx`, tabela `comprovantes` — schema.sql:83-104):
  lançamento solto com `tipo_documento`, `numero_nf`, `data_emissao`,
  `data_vencimento`, `data_pagamento`, `valor_total`, `base_calculo`,
  `valor_inss`, `valor_iss`, `valor_liquido`, `valor_pago`, `valor_juros`,
  `forma_pagamento`. **Sem status, saldo, parcelas, fornecedor ou baixa**;
  o "pago" é apenas o preenchimento manual de `data_pagamento`/`valor_pago`.
  Já tem importação/exportação XLSX e impressão.
- **Controle Recebimentos** (`controle_recebimentos`): paralelo de contas a
  receber, também sem baixa/status.
- **Fluxo de Caixa/Gestão Usinas**: fechamento mensal agregado, sem vínculo com
  lançamentos individuais.
- **Não existe** nada de contas a pagar, parcelas, fornecedores, baixa ou
  relatórios financeiros por fornecedor/período/vencimento em nenhum lugar do
  repositório.
- Padrões reaproveitáveis: importação/exportação XLSX de Comprovantes, status
  derivado + PUT parcial de `devolucoes_celesc.py`, CRUD com soft delete de
  `clientes.py`, relatórios PDF de `utils/pdf_base.py` (ex.:
  `pdf_funcionarios.py`), migração idempotente de
  `scripts/criar_os_desligamentos.sql`.

---

## 2. Modelo de dados

Arquivos: `backend/schema.sql` + `backend/scripts/criar_contas_pagar.sql`
(idempotente, seguindo o padrão dos scripts existentes).

### 2.1 `fornecedores`

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| nome | VARCHAR(255) NOT NULL | |
| cpf_cnpj | VARCHAR(50) UNIQUE | comparado só pelos dígitos; único quando informado (NULL permite vários) |
| telefone | VARCHAR(50) | |
| email | VARCHAR(255) | |
| observacao | TEXT | |
| ativo | BOOLEAN DEFAULT TRUE | soft delete |
| created_at / updated_at | TIMESTAMPTZ | trigger `updated_at` |

### 2.2 `contas_pagar` (título)

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| codigo | VARCHAR(20) NOT NULL UNIQUE | gerado pelo backend: `CP-<ANO>-<NNNN>` (sequencial por ano) |
| fornecedor_id | INTEGER FK fornecedores ON DELETE SET NULL | |
| fornecedor_nome | VARCHAR(255) | snapshot (histórico) |
| cnpj | VARCHAR(50) | snapshot |
| tipo_documento | VARCHAR(100) NOT NULL | Nota Fiscal, Boleto, Pix, Diversas, Aluguel, Imposto, Folha Pag. |
| numero_nf | VARCHAR(100) | |
| data_emissao | DATE | |
| descricao | TEXT | |
| categoria | VARCHAR(100) | texto livre com sugestões das categorias já usadas (ex.: Material, Combustível, Imposto) |
| valor_total | NUMERIC(12,2) NOT NULL DEFAULT 0 | |
| desconto | NUMERIC(12,2) DEFAULT 0 | desconto comercial do título |
| data_vencimento | DATE | vencimento da 1ª parcela (ordenação/filtros) |
| recorrencia_id | INTEGER FK contas_pagar_recorrencias ON DELETE SET NULL | |
| mes_referencia | VARCHAR(7) | "YYYY-MM" quando gerado por recorrência |
| ativo | BOOLEAN DEFAULT TRUE | soft delete = **Cancelado** |
| criado_por | VARCHAR(255) | e-mail do usuário criador |
| atualizado_por | VARCHAR(255) | último usuário que editou |
| cancelado_por | VARCHAR(255) | usuário que cancelou |
| cancelado_em | TIMESTAMPTZ | data/hora do cancelamento |
| motivo_cancelamento | TEXT | motivo informado no cancelamento |
| created_at / updated_at | TIMESTAMPTZ | trigger `updated_at` |

Índice parcial único para recorrência: `(recorrencia_id, mes_referencia)`
quando `recorrencia_id IS NOT NULL` (evita gerar o mesmo mês duas vezes).

### 2.3 `contas_pagar_parcelas`

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| conta_id | INTEGER NOT NULL FK contas_pagar ON DELETE CASCADE | |
| numero | INTEGER NOT NULL | 1..N |
| data_vencimento | DATE NOT NULL | |
| valor | NUMERIC(12,2) NOT NULL | |

`UNIQUE (conta_id, numero)`.

### 2.4 `contas_pagar_baixas` (pagamentos)

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| conta_id | INTEGER NOT NULL FK contas_pagar ON DELETE CASCADE | |
| parcela_id | INTEGER NOT NULL FK contas_pagar_parcelas ON DELETE CASCADE | |
| data_pagamento | DATE NOT NULL | |
| valor_pago | NUMERIC(12,2) NOT NULL CHECK (> 0) | principal amortizado |
| juros | NUMERIC(12,2) DEFAULT 0 | não abate saldo |
| multa | NUMERIC(12,2) DEFAULT 0 | não abate saldo |
| desconto | NUMERIC(12,2) DEFAULT 0 | abate saldo |
| forma_pagamento | VARCHAR(50) | |
| observacao | TEXT | |
| comprovante_id | INTEGER FK comprovantes ON DELETE SET NULL | lançamento gerado |
| idempotency_key | VARCHAR(96) | chave única do envio (índice único parcial; NULL permite várias; repetição devolve a baixa existente) |
| usuario | VARCHAR(255) | e-mail de quem baixou |
| atualizado_por | VARCHAR(255) | e-mail de quem editou/estornou por último |
| created_at / updated_at | TIMESTAMPTZ | trigger `updated_at` |

### 2.5 `contas_pagar_recorrencias` (templates de despesas fixas)

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| fornecedor_id | INTEGER FK fornecedores ON DELETE SET NULL | |
| tipo_documento | VARCHAR(100) NOT NULL | |
| descricao | TEXT NOT NULL | |
| categoria | VARCHAR(100) | |
| valor | NUMERIC(12,2) NOT NULL DEFAULT 0 | |
| dia_vencimento | INTEGER NOT NULL | 1..31 (clampado ao último dia do mês) |
| ativo | BOOLEAN DEFAULT TRUE | |
| created_at / updated_at | TIMESTAMPTZ | trigger `updated_at` |

### 2.6 `contas_pagar_historico` (auditoria)

| Campo | Tipo | Observação |
|---|---|---|
| id | SERIAL PK | |
| conta_id | INTEGER NOT NULL FK contas_pagar ON DELETE CASCADE | |
| acao | VARCHAR(40) NOT NULL | `criacao`, `edicao`, `cancelamento`, `baixa`, `edicao_baixa`, `estorno_baixa`, `recorrencia` |
| detalhes | TEXT | resumo do que mudou (valores/status/usuário) |
| usuario | VARCHAR(255) | e-mail de quem executou |
| created_at | TIMESTAMPTZ | |

Registra o ciclo de vida do título e das baixas; o detalhe do título expõe a
linha do tempo em `GET /{id}/historico` (e no accordion do título).

### 2.7 Vínculo em `comprovantes`

```sql
ALTER TABLE comprovantes ADD COLUMN IF NOT EXISTS conta_pagar_id INTEGER
    REFERENCES contas_pagar(id) ON DELETE SET NULL;
ALTER TABLE comprovantes ADD COLUMN IF NOT EXISTS conta_pagar_baixa_id INTEGER
    REFERENCES contas_pagar_baixas(id) ON DELETE SET NULL;
```

Os comprovantes gerados pelo módulo ficam vinculados por essas colunas; enquanto
vinculados (`conta_pagar_id` preenchido), não podem ser editados/excluídos
manualmente na Contabilidade (409) — correções e estorno são feitos pela baixa.
No `schema.sql`, as colunas em `comprovantes` devem ser adicionadas depois da
criação das tabelas de Contas a Pagar (ordem das FKs).

### 2.8 Índices e RLS

- Índices: `contas_pagar(codigo)` (UNIQUE),
  `contas_pagar(ativo, data_vencimento)`, `contas_pagar(fornecedor_id)`,
  `contas_pagar(categoria)`, `parcelas(conta_id)`,
  `parcelas(data_vencimento)`, `baixas(conta_id)`, `baixas(parcela_id)`,
  `baixas(data_pagamento)`, `recorrencias(ativo)`,
  `contas_pagar_historico(conta_id, created_at)`, além dos índices únicos
  parciais `(recorrencia_id, mes_referencia)` e
  `baixas(idempotency_key) WHERE idempotency_key IS NOT NULL`.
- RLS habilitado + policy `service_role_full_*` em todas as tabelas novas
  (incluindo `contas_pagar_historico`), padrão do schema.
- Trigger `updated_at` nas tabelas que têm `updated_at` (título, baixas,
  fornecedores e recorrências).

---

## 3. Regras de negócio

### 3.1 Cálculos (feitos na leitura, como Devoluções Celesc)

- **Saldo da parcela** = `valor` − (Σ `valor_pago` + Σ `desconto`) das baixas da parcela.
- **Saldo do título** = Σ saldos das parcelas.
- **Desembolso da baixa** = `valor_pago` + `juros` + `multa`
  (juros/multa não abatem; desconto abate).
- **Limite da baixa**: `valor_pago + desconto <= saldo da parcela` (tolerância
  de R$ 0,01); `juros`, `multa` e `desconto` não podem ser negativos (400).
- **Parcelamento**: N parcelas mensais a partir da `data_vencimento` informada
  (mesmo dia do mês, ajustado ao último dia quando necessário). A divisão de
  `valor_total` − `desconto` ajusta os centavos na última parcela para a soma
  fechar exatamente.
- **Data de vencimento do título** = vencimento da 1ª parcela.

### 3.2 Status derivado (não persistido)

| Status | Regra |
|---|---|
| `Cancelado` | `ativo = FALSE` |
| `Pago` | saldo do título ≤ 0 |
| `Parcial` | existe ao menos uma baixa e saldo > 0 |
| `Vencido` | nenhuma baixa, saldo > 0 e menor vencimento em aberto < hoje |
| `Aberto` | nenhuma baixa, saldo > 0 e vencimentos futuros |

Precedência: `Cancelado` → `Pago` → `Parcial` → `Vencido` → `Aberto`.
Além do status, a API calcula `em_atraso` (existe parcela com saldo > 0 e
vencimento < hoje). Cards e filtro de atrasados usam `em_atraso`, então um
título `Parcial` com parcela vencida também aparece como atrasado.

### 3.3 Baixa → Comprovante (integração)

- Ao criar a baixa, o backend cria **um comprovante**:
  - `tipo_documento` = tipo do título; quando o título for `Nota Fiscal`, o
    comprovante de pagamento usa `Diversas` (para o layout genérico exibir
    data/valor pago/juros), citando a NF na descrição;
  - `nome`/`cnpj` = snapshot do fornecedor; `numero_nf`/`data_emissao` quando NF;
  - `data_pagamento` = data da baixa; `data_vencimento` = vencimento da parcela;
  - `valor_pago` = `valor_pago` da baixa;
  - `valor_juros` = `juros` + `multa` (não há campo separado em comprovantes;
    as baixas mantêm juros e multa separados para histórico);
  - `forma_pagamento` = forma da baixa, alinhada às opções de Comprovantes
    (`boleto`, `dda`, `pix`, `ted`, `dinheiro`, `cartao`);
  - `descricao` = `"Contas a Pagar — <tipo> <nº> · parcela N/M"`;
  - `conta_pagar_id` e `conta_pagar_baixa_id` preenchidos.
- **Editar baixa** → atualiza o comprovante vinculado.
- **Estornar baixa** (DELETE) → remove o comprovante gerado (se ainda existir).
- **Idempotência**: a requisição envia `idempotency_key` (UUID gerado pelo
  frontend). A unicidade na baixa garante que duplo clique/reenvio devolva a
  baixa e o comprovante existentes, sem duplicar. No lote, a chave do lote é
  combinada com o `parcela_id` (`<chave_lote>:<parcela_id>`).
- **Atomicidade forte**: criar uma função RPC transacional no Postgres
  (`criar_baixas_com_comprovantes`) para inserir baixas, comprovantes e vínculos
  em uma única transação (individual e lote); o backend valida tudo antes e
  mantém rollback compensatório como fallback para o banco fake/testes.
- Enquanto vinculado (`conta_pagar_id` preenchido), o comprovante não pode ser
  editado/excluído manualmente na Contabilidade (409); correções e estorno são
  feitos pela baixa.
- Lançamentos antigos feitos manualmente na Contabilidade **não** são migrados
  nem alterados.

### 3.4 Edição e cancelamento

- Título **sem baixa**: cabeçalho e parcelas totalmente editáveis
  (soma das parcelas deve fechar com `valor_total` − desconto).
- Título **com baixa**: cabeçalho e parcelas ficam bloqueados (409) e o
  cancelamento também é bloqueado (409); para alterar ou cancelar, estornar
  todas as baixas primeiro.
- Cancelar = soft delete (`ativo = FALSE`), exigindo motivo no modal e gravando
  `cancelado_por`, `cancelado_em`, `motivo_cancelamento` e a entrada
  `cancelamento` no histórico; sai dos totais, mantém histórico. Título de
  recorrência cancelado não impede os meses seguintes, mas o mesmo mês não é
  regerado automaticamente.
- Toda criação/edição/cancelamento e baixa/estorno registra entrada em
  `contas_pagar_historico` com usuário e resumo da ação.

### 3.5 Recorrência

- `POST /recorrencias/gerar?mes=YYYY-MM`:
  - para cada template ativo, cria o título do mês (1 parcela, dia clampado ao
    último dia do mês) com código `CP-<ANO>-<NNNN>`, snapshot do fornecedor,
    `recorrencia_id` + `mes_referencia`;
  - idempotente: não duplica mês já gerado; se o título do mês foi cancelado,
    o mês é considerado já gerado e não é recriado;
  - retorna contagem de criados/ignorados.
- `GET /recorrencias/pendentes?mes=YYYY-MM`: lista os templates ativos ainda sem
  título no mês; o frontend exibe o aviso "N recorrências não geradas neste mês"
  com botão para gerar.

### 3.6 Importação XLSX

- Colunas do modelo: fornecedor, cnpj, tipo_documento, numero_nf, data_emissao,
  descricao, categoria, valor_total, desconto, data_vencimento, parcelas.
- Tipos de documento alinhados aos de Comprovantes (`Nota Fiscal`, `Boleto`,
  `Pix`, `Diversas`, `Aluguel`, `Imposto`, `Folha Pag.`).
- `parcelas`: 1 = vencimento único; N > 1 = N parcelas mensais a partir da
  data de vencimento informada (mesmo dia, ajustado ao último dia do mês),
  com ajuste de centavos na última parcela.
- `categoria`: texto livre (normalizado com trim; vazio vira `NULL`).
- Fornecedor: compara CNPJ normalizado (somente dígitos) e nome (trim,
  case-insensitive); reutiliza o existente ou cria automaticamente.
- Código do título é gerado pelo backend (`CP-<ANO>-<NNNN>`), não vem da planilha.
- Simulação (prévia) + relatório de erros por linha, como em Comprovantes.
- **Duplicidades**: a simulação e a importação comparam títulos ativos por CNPJ
  normalizado (ou nome do fornecedor) + `numero_nf` + `valor_total` (quando não
  há NF, por fornecedor + `data_vencimento` + `valor_total`); a prévia mostra
  avisos `duplicados` por linha e a importação aceita `ignorar_duplicados=true`
  para pular esses registros.

### 3.7 Baixa em lote

- Endpoint dedicado `POST /baixas/lote` — várias parcelas na **mesma data e
  forma de pagamento**:

  ```json
  {
    "idempotency_key": "lote-uuid",
    "data_pagamento": "2026-10-05",
    "forma_pagamento": "pix",
    "observacao": "",
    "itens": [
      { "parcela_id": 12, "valor_pago": 1000, "juros": 0,   "multa": 0, "desconto": 0 },
      { "parcela_id": 27, "valor_pago": 450.50, "juros": 10, "multa": 0, "desconto": 0 }
    ]
  }
  ```

- **Valores por item**: data, forma de pagamento e observação são comuns ao
  lote; `valor_pago` (pré-preenchido com o saldo), `juros`, `multa` e
  `desconto` são editáveis linha a linha.
- **Idempotência do lote**: a chave única de cada baixa é derivada
  (`<idempotency_key>:<parcela_id>`); reenvio devolve os itens já criados sem
  duplicar baixas/comprovantes.
- **Valida primeiro, grava depois**: confere existência, título ativo, saldo de
  todas as parcelas (incluindo `valor_pago + desconto <= saldo`) e rejeita
  `parcela_id` repetido; se qualquer item for inválido → `400` e **nada é
  gravado**.
- Cada parcela gera **uma baixa** e **um comprovante** (1:1, igual à baixa
  individual); a resposta devolve os itens criados.
- **Gravação atômica**: usar a função RPC transacional (mesma da baixa
  individual) para inserir todas as baixas, comprovantes e vínculos; se o
  ambiente não suportar RPC (fake/testes), o fallback compensatório estorna
  baixas e comprovantes já criados e reporta o erro.
- Valem as mesmas regras: juros/multa não abatem saldo; desconto abate; não
  passa do saldo.

### 3.8 Resumo, alertas e fuso horário

- `GET /resumo` calcula os cards (vence hoje, próximos 7 dias, atrasados,
  pago no mês) sobre todos os títulos ativos/filtrados, independentemente da
  página carregada na listagem.
- O Dashboard mostra um card "Contas a Pagar" somente para usuários com a
  permissão `contas_pagar`, consumindo `/api/contas-pagar/resumo` (o cache
  compartilhado de `/dashboard/resumo` não é alterado).
- O gerador de notificações (`notificacoes.py`) inclui
  `_gerar_lembretes_contas_pagar`: uma notificação diária idempotente (tipo
  `contas_pagar`) para cada usuário com a permissão, resumindo vencimentos
  próximos (7 dias) e atrasados.
- "Hoje" e o ano do código usam o fuso de Brasília
  (`utils/date_helpers.agora_fuso_brasil()`), evitando status/atraso errados
  em horário UTC.

### 3.9 Relatórios

Central de relatórios do módulo, com emissão sob demanda em **PDF e XLSX**.
Nenhum arquivo é persistido e nenhuma tabela nova é criada; o documento
identifica a data/hora de geração (fuso de Brasília) e o usuário emissor.

#### Catálogo

| `tipo` | Relatório | Base de data | Conteúdo e parâmetros específicos |
|---|---|---|---|
| `posicao_aberta` | Contas a Pagar — Posição em Aberto | snapshot de hoje | Saldo de cada parcela em aberto, aging (1–30, 31–60, 61–90, 90+), totais por fornecedor; filtros de fornecedor, categoria e tipo. |
| `contas_a_vencer` | Contas a Vencer | vencimento | Parcelas em aberto com vencimento entre `vencimento_de` e `vencimento_ate` (padrão hoje → +30 dias; início não anterior a hoje), agrupadas por vencimento ou fornecedor (`agrupar_por=vencimento\|fornecedor`). |
| `contas_vencidas` | Contas Vencidas | snapshot de hoje | Parcelas em aberto com vencimento < hoje, dias em atraso, aging e totais por fornecedor/faixa (`agrupar_por=fornecedor\|faixa`). |
| `previsao_saidas` | Previsão de Saídas | vencimento | Saldo em aberto no horizonte `vencimento_de`..`vencimento_ate` (padrão hoje → +90 dias), agrupado por semana (janelas de 7 dias a partir de `vencimento_de`) ou mês (`agrupamento=semana\|mes`), com bloco separado de vencidas quando `incluir_vencidas=true`. |
| `contas_pagas` | Contas Pagas | pagamento | Uma linha por baixa com `data_pagamento` no período (padrão mês corrente): principal, juros, multa, desconto, desembolso, forma, comprovante; agrupável por fornecedor, forma ou dia (`agrupar_por=fornecedor\|forma_pagamento\|dia`). |
| `por_fornecedor` | Posição e Pagamentos por Fornecedor | snapshot de hoje + pagamento | Consolidado por fornecedor no período de pagamento (padrão mês corrente): saldo aberto, vencido, a vencer, principal pago, juros, multa, descontos e desembolso. Se `fornecedor_id` for informado, anexa o detalhe de parcelas em aberto e pagamentos do fornecedor. |
| `resumo_periodo` | Resumo do Período | multibase | Seções: vencimentos no período (vencimento), pagamentos no período (pagamento), títulos lançados no período (`created_at`; `data_emissao` no detalhe), cancelamentos no período (`cancelado_em`) e posição atual em aberto (snapshot). Período padrão: mês corrente. |
| `recorrencias` | Despesas Recorrentes | mês de referência | Templates ativos filtrados por `mes=YYYY-MM` (padrão mês corrente): valor mensal, fornecedor, categoria, situação gerado/pendente e código do título gerado. |
| `auditoria` | Auditoria de Alterações | `created_at` do histórico | Ações do período (padrão mês corrente), usuário, código do título, fornecedor e detalhes; filtros de ação e fornecedor. |

#### Regras comuns

- **Nível da parcela**: relatórios de saldo (posição, a vencer, vencidas,
  previsão, por fornecedor) operam sobre parcelas de títulos ativos com
  `saldo > 0`; títulos `Parcial` aparecem somente pelas parcelas ainda abertas.
  Títulos cancelados nunca entram em saldo, aging ou vencimentos; aparecem
  apenas na seção de cancelamentos de `resumo_periodo`, na situação de
  `recorrencias` e na `auditoria`.
- **Filtros comuns** (quando aplicáveis ao tipo): `formato=pdf|xlsx` (padrão
  `pdf`), `fornecedor_id`, `categoria`, `tipo_documento`; relatórios de
  pagamento aceitam ainda `forma_pagamento`. Parâmetros de data e agrupamento
  são os da tabela.
- **Datas**: entradas em `YYYY-MM-DD`; padrões e "hoje" calculados no fuso de
  Brasília (`agora_fuso_brasil()`). Filtros de período sobre timestamps
  (`created_at`, `cancelado_em` e histórico) consideram o dia civil de Brasília.
  `data_de > data_ate` e `vencimento_de` anterior a hoje em
  `contas_a_vencer`/`previsao_saidas` → 400. Tipo/formato desconhecido ou data
  inválida → 422.
- **Pagamentos**: `contas_pagas` é regime de caixa por `data_pagamento` e inclui
  baixas parciais (uma linha por baixa). `valor_pago` é principal; juros e multa
  não abatem saldo; desconto abate. `desembolso = valor_pago + juros + multa`.
  Estornos (baixas removidas) não aparecem; permanecem no histórico.
- **Fornecedor**: agrupar por `fornecedor_id` (quando houver), exibindo o nome
  atual do cadastro; sem vínculo, usar o snapshot `fornecedor_nome` normalizado.
- **Valores**: agregações e totais em `Decimal`/centavos (2 casas), garantindo
  que PDF, XLSX, listagem e `/resumo` fechem os mesmos números.
- **Sem retroatividade**: `posicao_aberta`, `contas_vencidas`, a parte de saldo
  de `por_fornecedor` e a posição atual de `resumo_periodo` são snapshot de hoje.
  O sistema não reconstrói saldo histórico de datas passadas porque edições de
  valor/parcelas e cancelamentos não são versionados; o PDF/XLSX de
  `resumo_periodo` traz essa observação e não se apresenta como balanço contábil.
- **Sem dados**: PDF exibe "Nenhum registro" e totais zerados; XLSX mantém
  cabeçalhos, aba `Resumo` e totais zerados.
- **Escopo**: apenas dados do módulo Contas a Pagar; comprovantes antigos ou
  lançados manualmente na Contabilidade não entram nos relatórios.

#### Saídas

- **PDF**: A4 (retrato para resumos, paisagem para relatórios analíticos),
  cabeçalho `pdf_base.RelatorioBase`, filtros/período/base de data, usuário
  emissor, blocos de resumo, tabelas agrupadas com totais, avisos e rodapé com
  data/hora de geração e página.
- **XLSX**: abas `Resumo` + abas de detalhe/grupo conforme o tipo (`Detalhe`,
  `Aging`, `Por Fornecedor`, `Por Forma`, etc.), valores numéricos e datas
  reais (não texto), formato BRL, filtro automático, painel congelado, larguras
  ajustadas e totais calculados no backend.

---

## 4. Backend

Arquivo novo: `backend/routers/contas_pagar.py`
(`APIRouter(dependencies=[Depends(require_permisao("contas_pagar"))])`),
registrado em `backend/main.py` com prefixo `/api/contas-pagar`.
Os prefixos/rotas estáticas (`/fornecedores`, `/baixas`, `/recorrencias`,
`/modelo`, `/importar`, `/categorias`, `/resumo`, `/relatorios`) devem ser
registrados antes das rotas dinâmicas `/{id}` (evita `/1` capturar nomes fixos).

### 4.1 Endpoints

| Método | Rota | Descrição |
|---|---|---|
| GET | `/fornecedores/` | lista com busca (nome/CNPJ normalizado) |
| POST/PUT/DELETE | `/fornecedores/` `/{id}` | CRUD com checagem de CNPJ duplicado (só dígitos) e soft delete |
| GET | `/resumo` | cards/alertas: vence hoje, próximos 7 dias, atrasados (`em_atraso`) e pago no mês; aceita os filtros da listagem |
| GET | `/` | títulos com filtros (`status`, `em_atraso`, `fornecedor_id`, `categoria`, `vencimento_de/ate`, `busca` por código/descrição/NF/fornecedor), paginados no servidor (`limit` padrão 50, máx 500, `offset`, header `X-Total-Count`); parcelas, baixas, saldo, status e atraso calculados |
| GET | `/categorias` | sugestões de categorias já usadas (texto livre, deduplicadas sem diferenciar caixa) |
| GET | `/{id}` | detalhe do título |
| GET | `/{id}/historico` | linha do tempo de auditoria do título/baixas |
| POST | `/` | cria título + parcelas (valida soma) e gera o código `CP-<ANO>-<NNNN>` |
| PUT | `/{id}` | edita cabeçalho/parcelas (bloqueia se houver baixa) |
| DELETE | `/{id}` | cancela (soft delete; recebe motivo, bloqueia se houver baixa, registra auditoria) |
| POST | `/{id}/baixas` | cria baixa idempotente (`idempotency_key`), valida saldo, gera comprovante via RPC transacional |
| POST | `/baixas/lote` | baixa várias parcelas na mesma data/forma com valores por item, idempotente (`idempotency_key` + parcela); valida tudo antes; grava via RPC ou rollback compensatório |
| PUT/DELETE | `/baixas/{baixa_id}` | edita/estorna baixa (sincroniza/remove comprovante; registra `atualizado_por` e auditoria) |
| GET/POST/PUT/DELETE | `/recorrencias/` `/{id}` | CRUD dos templates |
| GET | `/recorrencias/pendentes` | templates ativos sem título no mês (`mes=YYYY-MM`) para o aviso da tela |
| POST | `/recorrencias/gerar` | gera títulos do mês (idempotente, com código) |
| GET | `/modelo` | baixa o modelo XLSX de importação |
| POST | `/importar` | importa títulos (simulação + relatório de erros + avisos de duplicidade; `ignorar_duplicados`) |
| GET | `/relatorios/{tipo}` | emite relatório tipado em PDF ou XLSX (`formato=pdf\|xlsx`; filtros comuns e específicos da seção 3.9; `tipo` validado por `Literal`; `Content-Disposition` com `contas_pagar_<tipo>_<AAAAMMDD>.<ext>`) |

`/relatorio` e `/exportar` não são criados: a central usa
`/relatorios/{tipo}` e o atalho "Exportar posição" da toolbar chama
`/relatorios/posicao_aberta?formato=xlsx` com os filtros comuns da listagem.

### 4.2 Arquivos auxiliares

- `backend/utils/contas_pagar_dados.py` — consultas e cálculos compartilhados
  (filtros, carregamento em lote de títulos/parcelas/baixas, saldo, status,
  atraso, aging e arredondamento em `Decimal`); usado pela listagem, `/resumo` e
  relatórios, sem duplicar regras.
- `backend/utils/relatorios_contas_pagar.py` — catálogo/defaults/validação dos
  tipos, construção do payload normalizado de cada relatório (`resumo`,
  `grupos`, `detalhe`, `avisos`, filtros aplicados e base de data) e totais.
  PDF e XLSX consomem o mesmo payload, garantindo paridade.
- `backend/utils/pdf_contas_pagar.py` — renderiza o payload normalizado com
  `pdf_base.RelatorioBase`: orientação retrato/paisagem, cabeçalho, filtros,
  período/base de data, usuário emissor, blocos de resumo, seções agrupadas,
  totais, avisos e rodapé padrão (data/hora/página).
- `backend/utils/xlsx_contas_pagar.py` — renderiza o mesmo payload em XLSX:
  abas `Resumo` + abas de detalhe/grupo conforme o tipo (`Detalhe`, `Aging`,
  `Por Fornecedor`, `Por Forma`, etc.), células numéricas e datas reais (não
  texto), formato BRL, filtro automático, painel congelado, larguras ajustadas
  e totais calculados no backend.
- `backend/utils/documentos_financeiros.py` — constantes compartilhadas com
  Comprovantes (tipos de documento e formas de pagamento) e normalização de
  CNPJ/categoria.
- Geração do código `CP-<ANO>-<NNNN>` no padrão da O.S (`os.py`): ano pelo
  fuso do Brasil, maior código do ano + 1 e retry em colisão de unicidade.
- Cálculo de saldo/status/atraso/aging em Python no módulo compartilhado,
  após carregar baixas em lote (`in_("conta_id", ids)`), como em
  `desligamentos_os.py` e `os.py`.
- Listagem paginada no servidor (`limit/offset` + `X-Total-Count`, como em O.S);
  relatórios usam a consulta completa filtrada (paginação interna com
  `_ler_paginado`, sem truncar) e os mesmos filtros da listagem quando
  aplicáveis.
- `backend/routers/notificacoes.py`: novo gerador
  `_gerar_lembretes_contas_pagar` (idempotente, uma notificação diária por
  usuário com permissão `contas_pagar`, tipo `contas_pagar`).
- `backend/scripts/criar_contas_pagar.sql` / `schema.sql`: inclui a função RPC
  transacional `criar_baixas_com_comprovantes` (baixa individual e lote) e os
  índices/RLS do módulo.

---

## 5. Frontend

- `frontend/src/modules.js`: `{ id: 'contas_pagar', label: 'Contas a Pagar' }`.
- `frontend/src/App.jsx`: import da página + ícone (`Wallet`) em `ICONES` e
  `COMPONENTES` (permissão aparece automaticamente em Configurações).
- `frontend/src/pages/ContasPagar.jsx` (novo), com abas internas:

1. **Títulos** (principal)
   - Cards de `/resumo`: vence hoje, próximos 7 dias, atrasados (`em_atraso`) e
     pago no mês (independentes da página carregada).
   - Filtros: chips de status/atraso, período de vencimento, fornecedor,
     categoria e busca (inclui o código `CP-...`). Filtro inicial sugerido:
     títulos em aberto (`Aberto`/`Parcial`/`Vencido`); pagos e cancelados
     acessíveis pelos chips/período.
   - Listagem **paginada no servidor** (`limit/offset` + `X-Total-Count`,
     reaproveitando `PaginacaoControle`/“Carregar mais”); mudar filtro volta à
     1ª página. A exportação da posição e os relatórios usam os filtros comuns,
     sem paginação.
   - Tabela desktop + cards mobile, código e badge de status, accordion das
     parcelas (vencimento, valor, saldo, situação) e botão **Baixar** por
     parcela (mini-modal: data, valor pré-preenchido com o saldo, juros, multa,
     desconto, forma, observação) + atalho "baixar saldo total".
   - No mini-modal e no lote, previsão em tempo real de **saldo restante após a
     baixa** e **desembolso total** (`valor_pago + juros + multa`); cada envio
     gera `idempotency_key` e bloqueia duplo clique.
   - **Baixa em lote**: checkbox por parcela + barra de ação
     "Baixar selecionados (N)" mostrando o total do lote/desembolso e atalho
     "Selecionar vencidas". O modal tem data, forma e observação comuns no topo
     e a lista de itens com valor (pré-preenchido com o saldo), juros, multa e
     desconto editáveis linha a linha. Ao confirmar, mostra quantas
     baixas/comprovantes foram gerados.
2. **Fornecedores**: CRUD com busca (template `Clientes.jsx`); também acessível
   pelo cadastro rápido `+ Novo fornecedor` no modal do título.
3. **Recorrências**: CRUD + botão **"Gerar títulos do mês"**; aviso no topo
   "N recorrências não geradas neste mês" (via `/recorrencias/pendentes`) com
   botão "Gerar agora"; categoria em texto livre com sugestões.
4. **Relatórios**: central com cartões/descrições dos 9 tipos da seção 3.9,
   agrupados em Posição/Vencimentos, Pagamentos, Fornecedores/Período e
   Controle. Ao escolher um tipo, exibe o formulário de parâmetros com defaults
   (hoje, +30 dias, +90 dias, mês corrente), filtros comuns (fornecedor,
   categoria, tipo e forma quando aplicável), opções de agrupamento e avisos de
   base de data/snapshot. Botões **Gerar PDF** e **Gerar XLSX** chamam
   `/api/contas-pagar/relatorios/{tipo}` com `formato`, bloqueiam reenvio
   enquanto geram, mostram erro e abrem/baixam o arquivo (PDF via
   `abrirPdfAutenticado`; XLSX via helper de download autenticado). Layout
   responsivo (cartões empilhados no mobile), validação de datas e descrição
   clara da base de cada relatório.
5. **Toolbar**: Relatórios (abre a central), Exportar posição (atalho XLSX de
   `posicao_aberta` com os filtros comuns da listagem), Importar (modal de
   prévia/simulação exibindo avisos de duplicidade e opção "ignorar
   duplicados"), Novo título. O antigo "Imprimir posição" passa a ser emitido
   pela central.
6. **Modal de título**: código gerado/visível, cabeçalho (incluindo categoria
   com sugestões e fornecedor com `+ Novo fornecedor`) + editor de parcelas com
   botão "Gerar N parcelas" (mensais 30/60/90, ajuste de centavos) e linhas
   editáveis; detalhe mostra a linha do tempo (`/historico`) e o modal de
   cancelamento exige motivo.

Componentes/hooks reaproveitados: `ModalConfirmacao`, `ErroCarregamento`,
`useFetchState`, `abrirPdf.js`, `parseDecimalBR`, `PaginacaoControle`; novo
helper de download autenticado para XLSX (em `api.js`/`abrirPdf.js`).

- `frontend/src/utils/contasPagarRelatorios.js`: catálogo dos 9 relatórios
  (id, título, descrição, grupo, campos, defaults, opções de agrupamento e
  avisos de base de data) e montagem de query string/filename; testes Vitest em
  `frontend/src/utils/contasPagarRelatorios.test.js`.
- `frontend/src/components/ContasPagarRelatorios.jsx` (ou componente interno da
  página): central com cartões + formulário + ações PDF/XLSX; teste crítico com
  Vitest/jsdom.
- `frontend/src/utils/contasPagar.js` (ou `documentosFinanceiros.js`): helpers
  puros de divisão de parcelas/centavos, saldo, atraso, validação e constantes
  de tipos/formas compartilhadas com Comprovantes; testes Vitest em
  `frontend/src/utils/contasPagar.test.js`.
- `frontend/src/pages/Dashboard.jsx`: recebe `usuarioAtual` (já passado pelo
  App) e, somente se tiver `contas_pagar`, busca `/api/contas-pagar/resumo` e
  exibe card "Contas a Pagar" (vence hoje/7 dias/atrasados); o cache
  compartilhado de `/dashboard/resumo` não é alterado.
- Notificações tipo `contas_pagar` aparecem no sino pelo fluxo existente
  (`fetchNotifications`).

Na Contabilidade (Comprovantes), lançamentos com `conta_pagar_id` ficam
identificados como gerados por Contas a Pagar, sem edição/exclusão manual, com
atalho para abrir o título quando o usuário tiver permissão `contas_pagar`.

---

## 6. Funcionamento no dia a dia

### Fluxo principal: da nota fiscal ao pagamento

1. **Fornecedor (primeira vez)** — aba Fornecedores → Novo: nome, CNPJ,
   telefone, e-mail. CNPJ duplicado é bloqueado. Na importação em lote o
   fornecedor é criado automaticamente e, no modal do título, o botão
   `+ Novo fornecedor` permite cadastrar e já selecionar.
2. **Lançamento da NF (título)** — aba Títulos → Novo título: fornecedor,
   tipo, nº da NF, emissão, descrição, categoria (texto livre com sugestões),
   valor total (desconto opcional). O código `CP-<ANO>-<NNNN>` é gerado ao
   salvar. Parcelas: "Gerar N parcelas" preenche parcelas mensais 30/60/90 e
   divide o valor (ajustando centavos); cada linha é editável; pagamento único
   = 1 parcela. O sistema valida a soma. O título nasce **Aberto** (ou
   **Vencido**, se o vencimento já passou).
3. **Acompanhamento** — cards de vencimentos/atrasados, filtros, paginação e
   accordion das parcelas; quem tem permissão `contas_pagar` também vê o card no
   Dashboard e os lembretes no sino.
4. **Baixa** — botão na parcela: data, valor (pré-preenchido com o saldo),
   juros, multa, desconto, forma, com previsão de saldo restante e desembolso
   total. Regras: `valor_pago + desconto` não passa do saldo; juros/multa somam
   no desembolso; desconto abate. Ao confirmar: grava a baixa (idempotente),
   recalcula o status e **cria o lançamento em Contabilidade** vinculado (título
   `Nota Fiscal` gera comprovante `Diversas` citando a NF; multa e juros vão em
   `valor_juros`). Também é possível **baixar em lote**: marcar várias parcelas
   (com atalho para vencidas) e pagar todas na mesma data/forma, com valores
   editáveis por item — o sistema valida tudo antes e gera um comprovante por
   baixa.
5. **Correções** — sem baixa, tudo editável; com baixa, cabeçalho, parcelas e
   cancelamento ficam bloqueados: estornar todas as baixas primeiro. Estorno
   remove também o comprovante gerado. Cancelamento exige motivo e todas as
   ações ficam registradas no histórico.
6. **Despesas fixas** — aba Recorrências: cadastra o template e usa
   "Gerar títulos do mês" (idempotente, com código); se houver template ativo sem
   título no mês, o módulo mostra o aviso com botão para gerar.
7. **Relatórios** — aba Relatórios: escolher o tipo (posição em aberto, contas
   a vencer, contas vencidas, previsão de saídas, contas pagas, por fornecedor,
   resumo do período, recorrências ou auditoria), ajustar filtros/período,
   conferir a base de data/observações e gerar em PDF ou XLSX. O atalho
   "Exportar posição" na toolbar emite a posição em aberto em XLSX com os
   filtros comuns atuais. Todos os relatórios refletem os dados no momento da
   emissão (não há arquivo salvo nem saldo retroativo). A importação XLSX
   permanece na toolbar, com aviso de duplicidades.

### Papel de cada módulo

- **Contas a Pagar** = obrigação (o que se deve), com parcelas e baixas.
- **Contabilidade (Comprovantes)** = extrato do que foi pago. Sem baixa, nada
  aparece lá. Lançamentos antigos permanecem como estão.

---

## 7. Exemplo completo

| Quando | Ação | Resultado |
|---|---|---|
| 01/10 | Recebe NF 1234 do Fornecedor X, R$ 3.000, 3x | Cadastra fornecedor X (ou usa `+ Novo fornecedor`); lança título `CP-2026-0001` com 3 parcelas (01/11, 01/12, 01/01) — **Aberto** |
| 01/11 | Paga a 1ª parcela no Pix (R$ 1.000) | Baixa + comprovante vinculado (tipo `Diversas`, descrição cita a NF 1234); status **Parcial** |
| 05/12 | Paga a 2ª com atraso: R$ 1.000 + R$ 20 de juros | Comprovante com valor pago R$ 1.000 e `valor_juros` R$ 20; saldo da 3ª intacto |
| 01/01 | Paga a 3ª parcela | Status **Pago** (sai dos abertos) |
| Início do mês | Emite "Contas a Vencer" (próximos 30 dias) e "Posição e Pagamentos por Fornecedor" | Planeja desembolsos e negocia saldos por fornecedor |
| Fim do mês | Abre Relatórios e emite "Contas Pagas" e "Posição em Aberto" (PDF/XLSX) | Mostra pagamentos do período, saldo em aberto, vencidos e aging |

---

## 8. Testes e validação

- `backend/tests/conftest.py`: novas tabelas no banco fake + fixture
  `contas_pagar_client` (permissão `contas_pagar`).
- `backend/tests/test_contas_pagar.py`:
  - CRUD de fornecedores e bloqueio de CNPJ duplicado (normalizado só dígitos);
  - criação de título com parcelas (soma inválida → 400), código
    `CP-<ANO>-<NNNN>` e retry em colisão de unicidade;
  - paginação server-side (`limit/offset` + `X-Total-Count`), filtros, busca por
    código e `GET /resumo` (cards corretos mesmo com listagem paginada);
  - status derivado (aberto/parcial/pago/vencido/cancelado) + flag `em_atraso`
    (título parcial vencido), incluindo data corrente no fuso de Brasília;
  - baixa parcial e total, saldo e limites (`valor_pago + desconto > saldo`
    → 400);
  - idempotência: reenviar a mesma `idempotency_key` (individual e lote) devolve
    a baixa/comprovante existente sem duplicar;
  - baixa gera comprovante vinculado; estorno remove o comprovante; falha ao
    gerar comprovante desfaz a baixa (RPC/rollback compensatório no fake);
  - título do tipo `Nota Fiscal` gera comprovante `Diversas` com a NF na
    descrição; comprovante vinculado bloqueia edição/exclusão manual (409);
  - **baixa em lote**: cria N baixas + N comprovantes; valores por item; item
    inválido ou `parcela_id` repetido → 400 e nada gravado; falha no meio
    estorna baixas e comprovantes já criados;
  - edição/cancelamento de título com baixa → 409; cancelamento exige motivo,
    grava `cancelado_por`/`cancelado_em`/`motivo_cancelamento`, registra
    histórico e `GET /{id}/historico` devolve a linha do tempo;
  - recorrência: geração idempotente, código, dia clampado ao mês, mês
    cancelado não é recriado e `GET /recorrencias/pendentes` lista corretamente;
  - importação XLSX (fornecedor por CNPJ/nome, categoria livre, parcelas
    mensais com ajuste de centavos); avisos de duplicidade e
    `ignorar_duplicados`;
  - endpoint de categorias; permissões (sem `contas_pagar` → 403), inclusive
    `GET /resumo` e `GET /relatorios/{tipo}`.
- `backend/tests/test_contas_pagar_relatorios.py`:
  - cada um dos 9 tipos gera PDF válido (`%PDF`) e XLSX válido (openpyxl), com
    `Content-Disposition`/MIME e nome `contas_pagar_<tipo>_<AAAAMMDD>.<ext>`;
  - conteúdo/totais: posição (saldo, aging, por fornecedor), a vencer (limites
    de data, agrupamento), vencidas (dias/aging), previsão (semana/mês,
    `incluir_vencidas`), pagas (principal/juros/multa/desconto/desembolso,
    baixa parcial, forma/comprovante), por fornecedor (consolidado e detalhe),
    resumo do período (seções e observação de não retroatividade), recorrências
    e auditoria;
  - filtros comuns (fornecedor/categoria/tipo), cancelados fora do saldo,
    parcela de título `Parcial` somente pelo saldo aberto e filtro de
    `forma_pagamento`;
  - limites de hoje/virada de dia no fuso de Brasília (data injetada ou
    monkeypatch de `agora_fuso_brasil`), defaults (hoje→+30, +90 e mês
    corrente), `de > ate` e `vencimento_de < hoje` → 400, tipo/formato/data
    inválidos → 422, sem dados, paridade de totais PDF × XLSX e com os dados de
    origem e `/resumo`, e 403 sem `contas_pagar`.
- `backend/tests/test_notificacoes.py` (ou no arquivo do módulo): gerador
  `_gerar_lembretes_contas_pagar` idempotente, somente para usuários com
  `contas_pagar` e com resumo de vencimentos próximos/atrasados.
- Frontend:
  - `frontend/src/utils/contasPagar.test.js`: divisão de parcelas/centavos,
    saldo, atraso e validações;
  - `frontend/src/utils/contasPagarRelatorios.test.js`: catálogo dos 9 tipos,
    defaults, campos por tipo e montagem de query string/filename;
  - teste de componente crítico da central de relatórios (seleção de tipo,
    validação de datas, chamada PDF/XLSX com filtros corretos e bloqueio de
    reenvio) e dos avisos de recorrências pendentes/duplicidade na importação
    com Vitest/jsdom;
  - validar com `npm run lint`, `npm test` e `npm run build`.
- Validar com `pytest`, `ruff`, `npm run lint`, `npm test` e `npm run build`.
- Aplicar `backend/scripts/criar_contas_pagar.sql` (ou o `schema.sql` completo)
  no Supabase antes do deploy e validar a função RPC transacional
  `criar_baixas_com_comprovantes`.

---

## 9. Decisões dos itens em aberto (fechadas)

1. **Fornecedor no modal do título:** sim — botão `+ Novo fornecedor` abre
   mini-cadastro e já seleciona; a aba Fornecedores mantém o CRUD completo.
2. **Valores na baixa em lote:** por item — data/forma/observação comuns e
   valor pago (pré-preenchido com o saldo), juros, multa e desconto editáveis
   linha a linha.
3. **Comprovantes antigos:** não há migração; permanecem intactos na
   Contabilidade e títulos em aberto podem ser importados via XLSX.
4. **Numeração do título:** código sequencial `CP-<ANO>-<NNNN>` (ex.:
   `CP-2026-0001`), único e gerado no backend.
5. **Categorias:** texto livre com sugestões das categorias já usadas.
6. **Permissão:** novo módulo `contas_pagar`, independente de `comprovantes`.
7. **Juros/multa no comprovante:** multa somada em `valor_juros`; as baixas
   guardam juros e multa separados internamente.
8. **Comprovante de título Nota Fiscal:** gerado como `Diversas` (layout de
   pagamento), citando a NF na descrição e preenchendo `nome`, `cnpj`,
   `numero_nf` e `data_emissao`; os demais tipos mantêm o tipo do título.
9. **Central de relatórios:** 9 tipos (seção 3.9) disponíveis em PDF e XLSX,
   gerados sob demanda; sem persistir arquivos nem criar tabela; filtros comuns
   e específicos por tipo.
10. **Bases de data:** cada relatório declara sua base (snapshot de hoje,
    vencimento, pagamento, `created_at`, `cancelado_em` ou mês de referência).
    Posição/aging são snapshot de hoje; não há saldo retroativo porque valores,
    parcelas e cancelamentos não são versionados. `resumo_periodo` é gerencial e
    traz essa observação.
11. **Contas pagas:** regime de caixa por `data_pagamento`, uma linha por baixa
    (inclui baixas parciais); principal, juros, multa, desconto e desembolso
    separados; estornos não aparecem (ficam na auditoria).
12. **Por fornecedor:** consolidado de posição atual + pagamentos do período;
    com fornecedor selecionado anexa o detalhe. Os demais relatórios aceitam
    filtro de fornecedor.
13. **Escopo dos relatórios:** somente dados de Contas a Pagar; comprovantes
    antigos/manuais da Contabilidade não entram.

Nenhum item em aberto para iniciar a implementação.
