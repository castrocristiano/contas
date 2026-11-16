# Feature Specification: Ajuste e Reversão de Status de Transações no Extrato (025-toggle-transaction-status)

**Feature Branch**: `feature/025-toggle-transaction-status`

**Created**: 2026-11-15

**Status**: Planned

**Input**: User description: "crie uma feature para ajustar o status da transação em Extrato de Movimentações, sendo possível ajustar o status dela não apenas como liquidada ou excluir, mas também para pendente, pois não há forma de reverter no momento. junto com essa feature, leve os ajustes da doc"

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reverter Transação Liquidada para Pendente no Extrato (Priority: P1) 🎯 MVP

Como usuário do sistema de gestão financeira pessoal,
Quero poder reverter transações que foram liquidadas (marcadas como pagas) de volta para o status "Pendente",
Para que eu consiga corrigir quitações indevidas, ajustes errôneos de importação ou pagamentos cancelados, restaurando automaticamente o saldo da conta.

**Why this priority**: Atualmente, uma vez liquidada uma transação, o usuário não tem opção na interface para desfazê-la ou devolvê-la ao status pendente sem ter que excluir o lançamento e recriá-lo manualmente.

**Independent Test**: Pode ser testado acessando o Extrato de Movimentações de uma conta, selecionando uma ou mais transações com status "Liquidado" e acionando a ação de reverter para pendente. O status deve mudar para "Pendente" e o saldo da conta deve estornar a quantia exata da transação (ex: somar de volta o valor da despesa liquidada).

**Acceptance Scenarios**:
1. **Given** uma despesa de R$ 100,00 com status "Liquidado" na conta Corrente (saldo R$ 900,00), **When** o usuário aciona a reversão para status "Pendente", **Then** a transação passa a ter status "Pendente" e o saldo da conta Corrente é restaurado para R$ 1.000,00 (+ R$ 100,00).
2. **Given** uma receita de R$ 500,00 com status "Liquidado" na conta Corrente (saldo R$ 1.500,00), **When** o usuário reverte para "Pendente", **Then** o status muda para "Pendente" e o saldo da conta Corrente é ajustado para R$ 1.000,00 (- R$ 500,00).
3. **Given** uma transferência de R$ 200,00 liquidada da Conta A para Conta B, **When** o usuário reverte para "Pendente", **Then** o saldo da Conta A aumenta em R$ 200,00 e o saldo da Conta B diminui em R$ 200,00.

---

### User Story 2 - Ajuste de Status em Lote e Individual na Interface do Extrato (Priority: P2)

Como usuário gerenciando múltiplos lançamentos no Extrato de Movimentações,
Quero selecionar múltiplas transações na tabela interativa e aplicar a reversão para pendente em lote (ou escolher uma transação individual em dropdown),
Para agilizar a conciliação quando várias faturas ou compras foram liquidadas por engano.

**Why this priority**: Segue o mesmo padrão de usabilidade e ergonomia já estabelecido para "Liquidar Lançamentos" e "Excluir Lançamentos" em lote.

**Independent Test**: Selecionar 3 transações liquidadas na tabela com os checkboxes, abrir o painel de reversão e clicar no botão de lote. Todas as 3 devem ter o status alterado para pendente e os saldos devidamente recalculados.

**Acceptance Scenarios**:
1. **Given** 3 transações liquidadas selecionadas na tabela do Extrato, **When** o usuário acessa o expander "⏳ Reverter para Pendente (Desfazer Liquidação)" e clica no botão de confirmação em lote, **Then** as 3 transações são convertidas para pendentes, os saldos são estornados e uma mensagem de sucesso confirma o número de alterações.
2. **Given** nenhuma transação selecionada na tabela, **When** o usuário seleciona um lançamento no selectbox de transações liquidadas avulsas e confirma, **Then** apenas aquele lançamento é revertido para pendente.
3. **Given** uma tentativa de reverter uma transação que já está pendente, **When** a operação é solicitada, **Then** a operação é idempotente e não altera os saldos da conta.

---

### User Story 3 - Suporte a Atualização de Status via MCP Tool e Financial Chat (Priority: P3)

Como usuário interagindo pelo chat inteligente ou via integração MCP,
Quero poder pedir "reverta a transação do supermercado para pendente" ou atualizar o status via tool `update_transaction_status`,
Para manter paridade arquitetural entre a UI, as tools MCP e o agente conversacional.

**Why this priority**: Assegura a consistência de Clean Architecture e MCP existente no projeto Contas.

**Independent Test**: Invocar a tool `update_transaction_status` com `new_status="pending"` via unit tests e verificar o retorno e os saldos persistidos.

**Acceptance Scenarios**:
1. **Given** payload `UpdateTransactionStatusInput` válido com `transaction_id` e `new_status: "pending"`, **When** `update_transaction_status` é executado, **Then** o status é atualizado no repositório e o saldo da conta refletido corretamente.

---

## Edge Cases

- **Transação de Transferência entre contas com Conta de Destino Inativa**: Se a conta de destino existir, o saldo deve ser estornado normalmente mesmo se estiver inativa (`only_active=False`).
- **Idempotência**: Tentar definir status "pending" para transação que já é "pending", ou "cleared" para transação que já é "cleared", não deve duplicar movimentações de saldo.
- **Transação pertencente a outro usuário (Multi-tenant)**: Validação estrita de posse pelo `user_id`. Tentativa de alterar status de transação alheia lança `TransactionNotFoundError`.
