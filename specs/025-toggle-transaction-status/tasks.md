# Tasks: Ajuste e Reversão de Status de Transações no Extrato (025-toggle-transaction-status)

- [x] T001: Definir schemas `UpdateTransactionStatusInput` e `UpdateTransactionStatusResponse` em `src/contas/schemas/transaction.py`
- [x] T002: Implementar use case `UpdateTransactionStatusUseCase` em `src/contas/application/use_cases/transactions.py` com suporte bidirecional (`PENDING` <-> `CLEARED`) e recálculo de saldos
- [x] T003: Integrar `UpdateTransactionStatusUseCase` ao container `src/contas/application/container.py` e refatorar `ClearTransactionUseCase` para delegar
- [x] T004: Registrar tool `update_transaction_status` em `src/contas/tools/transactions.py`
- [x] T005: Adicionar métodos `update_transaction_status` e `revert_transaction` em `src/contas/ui/services.py`
- [x] T006: Implementar interface de reversão de status em lote e avulsa em `src/contas/ui/app.py` na seção de Extrato
- [x] T007: Adicionar suporte à tool `update_transaction_status` no assistente financeiro (`src/contas/services/financial_chat.py`)
- [x] T008: Criar testes unitários para `UpdateTransactionStatusUseCase` e `update_transaction_status` tool em `tests/unit/test_clean_architecture_use_cases.py`
- [x] T009: Executar testes unitários com pytest e validar formatação com Ruff
- [x] T010: Atualizar documentação do projeto (`README.md`, `wiki/`) e sincronizar
