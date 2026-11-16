# Architectural Plan: Ajuste e Reversão de Status de Transações no Extrato (025-toggle-transaction-status)

## Architecture Overview

```mermaid
flowchart TD
    UI[Extrato de Movimentações - Streamlit] -->|Reverter ou Liquidar| UIService[UIService]
    Chat[Financial Chat Assistant] -->|update_transaction_status / clear_transaction| MCP[MCP Server Tools]
    UIService --> MCP
    MCP --> Container[Application Container]
    Container --> UC[UpdateTransactionStatusUseCase]
    Container --> ClearUC[ClearTransactionUseCase]
    ClearUC -.->|delegação| UC
    UC --> AccRepo[AccountRepository]
    UC --> TxRepo[TransactionRepository]
```

## Component Adjustments

### 1. Schemas (`src/contas/schemas/transaction.py`)
- `UpdateTransactionStatusInput`:
  - `transaction_id: UUID`
  - `new_status: TransactionStatus` (`cleared` | `pending`)
  - `user_id: UUID | None`
- `UpdateTransactionStatusResponse`:
  - `transaction_id: UUID`
  - `previous_status: TransactionStatus`
  - `new_status: TransactionStatus`
  - `amount: str`
  - `source_account: SourceAccountSummary`
  - `destination_account: SourceAccountSummary | None`
  - `message: str`

### 2. Application Layer (`src/contas/application/use_cases/transactions.py` & `container.py`)
- `UpdateTransactionStatusUseCase`:
  - Recebe `account_repo` e `transaction_repo`.
  - Verifica se a transação existe e pertence ao `user_id`.
  - Se `tx.status == new_status`: idempotente, retorna status atual sem alterar saldos.
  - Se mudando de `PENDING` para `CLEARED`:
    - `EXPENSE`: `source_account.balance -= tx.amount`
    - `INCOME`: `source_account.balance += tx.amount`
    - `TRANSFER`: `source_account.balance -= tx.amount`, `dest.balance += tx.amount`
  - Se mudando de `CLEARED` para `PENDING`:
    - `EXPENSE`: `source_account.balance += tx.amount` (estorno do débito)
    - `INCOME`: `source_account.balance -= tx.amount` (estorno do crédito)
    - `TRANSFER`: `source_account.balance += tx.amount`, `dest.balance -= tx.amount`
  - Atualiza saldo das contas envolvidas no repositório.
  - Atualiza `tx.status = new_status` no repositório de transações.
  - Retorna `UpdateTransactionStatusResponse`.
- Atualizar `ClearTransactionUseCase` para reutilizar a mesma lógica ou delegar para `UpdateTransactionStatusUseCase(new_status=TransactionStatus.CLEARED)`.
- Registrar `update_transaction_status_uc` no Container de injeção de dependência.

### 3. MCP Tools (`src/contas/tools/transactions.py`)
- Criar tool `update_transaction_status(payload: UpdateTransactionStatusInput) -> dict`.

### 4. UI Service & App (`src/contas/ui/services.py` & `src/contas/ui/app.py`)
- Em `UIService`:
  - Adicionar `update_transaction_status(transaction_id: UUID, new_status: TransactionStatus, user_id: UUID | None = None) -> dict`.
  - Adicionar `revert_transaction(transaction_id: UUID, user_id: UUID | None = None) -> dict` (atalho para `new_status=TransactionStatus.PENDING`).
- Em `app.py`:
  - Na seção de Extrato de Movimentações:
    - Adicionar expander `⏳ Reverter para Pendente (Desfazer Liquidação)`.
    - Permitir reverter transações selecionadas na tabela (onde `Status == "Liquidado"`) em lote.
    - Permitir escolher transação liquidada avulsa em selectbox e reverter.
    - Exibir toast/alert de sucesso informando o saldo restaurado.

### 5. Financial Chat Assistant (`src/contas/services/financial_chat.py`)
- Adicionar tool `update_transaction_status` às tools disponíveis para o assistente OpenAI.
- Adicionar instrução e handler de confirmação para ações de reverter ou alterar status de transação.

### 6. Documentação & Wiki
- Atualizar `wiki/03-Visao-Geral-e-Dashboard.md` ou `wiki/05-MCP-Server-e-Tools.md`.
- Atualizar `README.md` destacando o suporte a reversão de status de transações.
