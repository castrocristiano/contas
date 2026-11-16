from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from contas.application.ports.repositories import (
    IAccountRepository,
    IBudgetRepository,
    ICategoryRepository,
    ITransactionRepository,
)
from contas.application.use_cases.accounts import (
    BulkDeleteAccountsUseCase,
    CreateAccountUseCase,
    DeleteAccountUseCase,
    ListAccountsUseCase,
    UpdateAccountUseCase,
)
from contas.application.use_cases.budgets import (
    GetBudgetStatusUseCase,
    SetBudgetUseCase,
)
from contas.application.use_cases.categories import (
    CreateCategoryUseCase,
    ListCategoriesUseCase,
)
from contas.application.use_cases.invoices import (
    ParseInvoiceUseCase,
    RefineInvoiceUseCase,
)
from contas.application.use_cases.transactions import (
    DeleteTransactionUseCase,
    GetDashboardProjectionsUseCase,
    GetFinancialSummaryUseCase,
    GetInstallmentPlanUseCase,
    GetStatementUseCase,
    RecordTransactionUseCase,
    UpdateTransactionStatusUseCase,
)
from contas.domain.entities import Account, Budget, Category, Transaction
from contas.domain.enums import (
    AccountType,
    CategoryType,
    TransactionStatus,
    TransactionType,
)
from contas.domain.errors import (
    AccountNotFoundError,
    CategoryAlreadyExistsError,
    CategoryNotFoundError,
    InstallmentPlanNotFoundError,
    TransactionNotFoundError,
    ValidationError,
)
from contas.schemas.account import (
    CreateAccountInput,
    DeleteAccountInput,
    GetDashboardProjectionsInput,
    ListAccountsInput,
    UpdateAccountInput,
)
from contas.schemas.budget import GetBudgetStatusInput, SetBudgetInput
from contas.schemas.category import CreateCategoryInput, ListCategoriesInput
from contas.schemas.transaction import (
    DeleteTransactionInput,
    GetFinancialSummaryInput,
    GetInstallmentPlanInput,
    GetStatementInput,
    RecordTransactionInput,
    UpdateTransactionStatusInput,
)


class InMemoryAccountRepository(IAccountRepository):
    def __init__(self):
        self.accounts: dict[UUID, Account] = {}

    async def get_by_id(
        self, account_id: UUID, user_id: UUID | None = None, only_active: bool = True
    ) -> Account | None:
        acc = self.accounts.get(account_id)
        if acc and user_id and acc.user_id != user_id:
            return None
        if acc and only_active and not acc.is_active:
            return None
        return acc

    async def list_all(
        self,
        user_id: UUID | None = None,
        only_active: bool = True,
        account_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Account]:
        res = list(self.accounts.values())
        if user_id:
            res = [a for a in res if a.user_id == user_id]
        if only_active:
            res = [a for a in res if a.is_active]
        if account_type:
            res = [a for a in res if a.account_type == account_type]
        return res[offset : offset + limit]

    async def create(self, account: Account) -> Account:
        self.accounts[account.id] = account
        return account

    async def update(self, account: Account) -> Account:
        self.accounts[account.id] = account
        return account

    async def delete(self, account_id: UUID, user_id: UUID | None = None) -> bool:
        if account_id in self.accounts:
            if user_id and self.accounts[account_id].user_id != user_id:
                return False
            del self.accounts[account_id]
            return True
        return False

    async def bulk_delete(
        self,
        account_ids: list[UUID],
        cascade: bool = False,
        user_id: UUID | None = None,
    ) -> int:
        count = 0
        for aid in account_ids:
            if aid in self.accounts:
                if user_id and self.accounts[aid].user_id != user_id:
                    continue
                del self.accounts[aid]
                count += 1
        return count


class InMemoryCategoryRepository(ICategoryRepository):
    def __init__(self):
        self.categories: dict[UUID, Category] = {}

    async def get_by_id(
        self, category_id: UUID, user_id: UUID | None = None, only_active: bool = True
    ) -> Category | None:
        cat = self.categories.get(category_id)
        if cat and user_id and cat.user_id != user_id:
            return None
        if cat and only_active and not cat.is_active:
            return None
        return cat

    async def get_by_name(
        self, name: str, user_id: UUID | None = None
    ) -> Category | None:
        for c in self.categories.values():
            if c.name == name and (user_id is None or c.user_id == user_id):
                return c
        return None

    async def list_all(
        self,
        user_id: UUID | None = None,
        only_active: bool = True,
        category_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Category]:
        res = list(self.categories.values())
        if user_id:
            res = [c for c in res if c.user_id == user_id]
        if only_active:
            res = [c for c in res if c.is_active]
        if category_type:
            res = [c for c in res if c.category_type == category_type]
        return res[offset : offset + limit]

    async def create(self, category: Category) -> Category:
        self.categories[category.id] = category
        return category


class InMemoryTransactionRepository(ITransactionRepository):
    def __init__(self):
        self.transactions: dict[UUID, Transaction] = {}

    async def get_by_id(
        self, transaction_id: UUID, user_id: UUID | None = None
    ) -> Transaction | None:
        tx = self.transactions.get(transaction_id)
        if tx and user_id and tx.user_id != user_id:
            return None
        return tx

    async def create(self, transaction: Transaction) -> Transaction:
        self.transactions[transaction.id] = transaction
        return transaction

    async def create_many(self, transactions: list[Transaction]) -> list[Transaction]:
        for t in transactions:
            self.transactions[t.id] = t
        return transactions

    async def update(self, transaction: Transaction) -> Transaction:
        self.transactions[transaction.id] = transaction
        return transaction

    async def delete(self, transaction_id: UUID, user_id: UUID | None = None) -> bool:
        if transaction_id in self.transactions:
            if user_id and self.transactions[transaction_id].user_id != user_id:
                return False
            del self.transactions[transaction_id]
            return True
        return False

    async def bulk_delete(
        self, transaction_ids: list[UUID], user_id: UUID | None = None
    ) -> int:
        count = 0
        for tid in transaction_ids:
            if tid in self.transactions:
                if user_id and self.transactions[tid].user_id != user_id:
                    continue
                del self.transactions[tid]
                count += 1
        return count

    async def list_by_account(
        self,
        account_id: UUID,
        user_id: UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        date_type: str = "transaction_date",
        search: str | None = None,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Transaction]:
        res = [
            t
            for t in self.transactions.values()
            if t.source_account_id == account_id
            and (user_id is None or t.user_id == user_id)
        ]
        if status_filter == "cleared":
            res = [t for t in res if t.status == TransactionStatus.CLEARED]
        elif status_filter == "pending":
            res = [t for t in res if t.status == TransactionStatus.PENDING]
        if search:
            res = [t for t in res if search.lower() in t.description.lower()]
        if start_date or end_date:
            filtered = []
            for t in res:
                d = (
                    (t.due_date or t.transaction_date)
                    if date_type == "due_date"
                    else t.transaction_date
                )
                if start_date and d < start_date:
                    continue
                if end_date and d > end_date:
                    continue
                filtered.append(t)
            res = filtered
        return res[offset : offset + limit]

    async def list_pending_by_user(
        self,
        user_id: UUID | None = None,
        until_date: datetime | None = None,
    ) -> list[Transaction]:
        res = [
            t
            for t in self.transactions.values()
            if t.status == TransactionStatus.PENDING
            and (user_id is None or t.user_id == user_id)
        ]
        if until_date:
            res = [t for t in res if (t.due_date or t.transaction_date) <= until_date]
        return res

    async def list_by_installment_id(
        self, installment_id: UUID, user_id: UUID | None = None
    ) -> list[Transaction]:
        return [
            t
            for t in self.transactions.values()
            if t.installment_id == installment_id
            and (user_id is None or t.user_id == user_id)
        ]

    async def delete_by_installment_id(
        self, installment_id: UUID, user_id: UUID | None = None
    ) -> list[Transaction]:
        deleted = []
        for tid, t in list(self.transactions.items()):
            if t.installment_id == installment_id and (
                user_id is None or t.user_id == user_id
            ):
                deleted.append(t)
                del self.transactions[tid]
        return deleted

    async def count_by_account(
        self, account_id: UUID, user_id: UUID | None = None
    ) -> int:
        return len(
            [
                t
                for t in self.transactions.values()
                if (
                    t.source_account_id == account_id
                    or t.destination_account_id == account_id
                )
                and (user_id is None or t.user_id == user_id)
            ]
        )


class InMemoryBudgetRepository(IBudgetRepository):
    def __init__(self):
        self.budgets: dict[tuple[UUID, int, int], Budget] = {}

    async def get(
        self, category_id: UUID, month: int, year: int, user_id: UUID | None = None
    ) -> Budget | None:
        b = self.budgets.get((category_id, month, year))
        if b and user_id and b.user_id != user_id:
            return None
        return b

    async def set_budget(self, budget: Budget) -> Budget:
        self.budgets[(budget.category_id, budget.month, budget.year)] = budget
        return budget

    async def get_spent_for_category(
        self, category_id: UUID, month: int, year: int, user_id: UUID | None = None
    ) -> Decimal:
        return Decimal("0.00")

    async def get_summary_by_account(
        self,
        account_id: UUID,
        user_id: UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        date_type: str = "transaction_date",
    ) -> dict[str, Decimal]:
        return {
            "income": Decimal("0.00"),
            "expense": Decimal("0.00"),
            "net": Decimal("0.00"),
        }


@pytest.mark.anyio
async def test_create_and_list_account_use_cases_pure_in_memory():
    repo = InMemoryAccountRepository()
    create_uc = CreateAccountUseCase(repo)
    list_uc = ListAccountsUseCase(repo)

    created = await create_uc.execute(
        CreateAccountInput(
            name="Conta Teste",
            account_type=AccountType.CHECKING,
            initial_balance="250.00",
        )
    )
    assert created["name"] == "Conta Teste"
    assert created["balance"] == "250.00"

    listed = await list_uc.execute(ListAccountsInput())
    assert listed["count"] == 1
    assert listed["total_balance"] == "250.00"


@pytest.mark.anyio
async def test_record_transaction_missing_account_raises_domain_error():
    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()
    uc = RecordTransactionUseCase(account_repo, tx_repo, cat_repo)

    missing_id = uuid4()
    tx_input = RecordTransactionInput(
        amount="50.00",
        transaction_type=TransactionType.EXPENSE,
        source_account_id=missing_id,
    )
    with pytest.raises(AccountNotFoundError):
        await uc.execute(tx_input)


@pytest.mark.anyio
async def test_record_transaction_expense_updates_balance_in_memory():
    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()

    acc = Account(
        name="Nubank",
        account_type=AccountType.CHECKING,
        balance=Decimal("500.00"),
    )
    await account_repo.create(acc)

    uc = RecordTransactionUseCase(account_repo, tx_repo, cat_repo)
    res = await uc.execute(
        RecordTransactionInput(
            amount="120.00",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="Restaurante",
        )
    )

    assert res["source_account"]["new_balance"] == "380.00"
    updated_acc = await account_repo.get_by_id(acc.id)
    assert updated_acc.balance == Decimal("380.00")


@pytest.mark.anyio
async def test_get_financial_summary_use_case():
    from contas.application.use_cases.transactions import GetFinancialSummaryUseCase
    from contas.schemas.transaction import GetFinancialSummaryInput

    account_repo = InMemoryAccountRepository()
    acc = Account(
        name="Conta Corrente",
        account_type=AccountType.CHECKING,
        balance=Decimal("1500.50"),
    )
    await account_repo.create(acc)

    uc = GetFinancialSummaryUseCase(account_repo)

    # With month and year
    res = await uc.execute(GetFinancialSummaryInput(month=10, year=2026))
    assert res["reference_date"] == "2026-10-01"
    assert res["total_assets"] == "1500.50"
    assert len(res["accounts"]) == 1

    # With reference_date
    res2 = await uc.execute(GetFinancialSummaryInput(reference_date="2026-05-15"))
    assert res2["reference_date"] == "2026-05-15"


@pytest.mark.anyio
async def test_create_credit_card_account():
    account_repo = InMemoryAccountRepository()
    uc = CreateAccountUseCase(account_repo)

    res = await uc.execute(
        CreateAccountInput(
            name="Cartão Nubank",
            account_type=AccountType.CREDIT_CARD,
            initial_balance="0.00",
        )
    )
    assert res["account_type"] == "credit_card"
    created = await account_repo.get_by_id(UUID(res["id"]))
    assert created is not None
    assert created.account_type == AccountType.CREDIT_CARD


@pytest.mark.anyio
async def test_record_transaction_with_due_date():
    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()

    acc = Account(
        name="Cartão",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("0.00"),
    )
    await account_repo.create(acc)

    uc = RecordTransactionUseCase(account_repo, tx_repo, cat_repo)

    # 1. With explicit due_date
    res1 = await uc.execute(
        RecordTransactionInput(
            amount="250.00",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="Compra Online",
            transaction_date="2026-10-01",
            due_date="2026-10-20",
        )
    )
    tx1 = await tx_repo.get_by_id(UUID(res1["id"]))
    assert tx1.due_date == datetime(2026, 10, 20, tzinfo=UTC)
    assert "2026-10-20" in res1["due_date"]

    # 2. Without due_date (defaults to transaction_date)
    res2 = await uc.execute(
        RecordTransactionInput(
            amount="50.00",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="Lanche",
            transaction_date="2026-10-02",
        )
    )
    tx2 = await tx_repo.get_by_id(UUID(res2["id"]))
    assert tx2.due_date == datetime(2026, 10, 2, tzinfo=UTC)
    assert "2026-10-02" in res2["due_date"]


@pytest.mark.anyio
async def test_record_installment_transaction_with_due_date():
    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()

    acc = Account(
        name="Cartão",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("0.00"),
    )
    await account_repo.create(acc)

    uc = RecordTransactionUseCase(account_repo, tx_repo, cat_repo)

    res = await uc.execute(
        RecordTransactionInput(
            amount="100.00",
            total_amount="300.00",
            total_installments=3,
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="Eletrônico",
            transaction_date="2026-10-05",
            due_date="2026-10-25",
        )
    )
    installments = await tx_repo.list_by_installment_id(UUID(res["installment_id"]))
    assert len(installments) == 3
    # Sorted by installment_number
    installments.sort(key=lambda x: x.installment_number)

    assert installments[0].transaction_date == datetime(2026, 10, 5, tzinfo=UTC)
    assert installments[0].due_date == datetime(2026, 10, 25, tzinfo=UTC)

    assert installments[1].transaction_date == datetime(2026, 11, 5, tzinfo=UTC)
    assert installments[1].due_date == datetime(2026, 11, 25, tzinfo=UTC)

    assert installments[2].transaction_date == datetime(2026, 12, 5, tzinfo=UTC)
    assert installments[2].due_date == datetime(2026, 12, 25, tzinfo=UTC)


@pytest.mark.anyio
async def test_get_statement_filter_by_date_type():
    from contas.application.use_cases.transactions import GetStatementUseCase
    from contas.schemas.transaction import GetStatementInput

    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()

    acc = Account(
        name="Cartão",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("0.00"),
    )
    await account_repo.create(acc)

    # tx1: transaction_date in Sept, due_date in Oct
    tx1 = Transaction(
        amount=Decimal("100.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=acc.id,
        description="Compra Setembro",
        transaction_date=datetime(2026, 9, 28, tzinfo=UTC),
        due_date=datetime(2026, 10, 10, tzinfo=UTC),
    )
    await tx_repo.create(tx1)

    # tx2: transaction_date in Oct, due_date in Nov
    tx2 = Transaction(
        amount=Decimal("200.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=acc.id,
        description="Compra Outubro",
        transaction_date=datetime(2026, 10, 5, tzinfo=UTC),
        due_date=datetime(2026, 11, 10, tzinfo=UTC),
    )
    await tx_repo.create(tx2)

    uc = GetStatementUseCase(account_repo, tx_repo, cat_repo)

    # Query with date_type="transaction_date" for October (2026-10-01 to 2026-10-31)
    res_tx_date = await uc.execute(
        GetStatementInput(
            account_id=acc.id,
            start_date="2026-10-01",
            end_date="2026-10-31",
            date_type="transaction_date",
        )
    )
    assert len(res_tx_date["transactions"]) == 1
    assert res_tx_date["transactions"][0]["description"] == "Compra Outubro"

    # Query with date_type="due_date" for October (2026-10-01 to 2026-10-31)
    res_due_date = await uc.execute(
        GetStatementInput(
            account_id=acc.id,
            start_date="2026-10-01",
            end_date="2026-10-31",
            date_type="due_date",
        )
    )
    assert len(res_due_date["transactions"]) == 1
    assert res_due_date["transactions"][0]["description"] == "Compra Setembro"
    assert "2026-10-10" in res_due_date["transactions"][0]["due_date"]


@pytest.mark.anyio
async def test_update_account_use_case_success():
    repo = InMemoryAccountRepository()
    acc = Account(
        name="Nubank Antigo",
        account_type=AccountType.CHECKING,
        balance=Decimal("100.00"),
    )
    await repo.create(acc)

    uc = UpdateAccountUseCase(repo)
    updated = await uc.execute(
        UpdateAccountInput(
            account_id=acc.id,
            name="Nubank Principal",
            is_active=False,
        )
    )

    assert updated["id"] == str(acc.id)
    assert updated["name"] == "Nubank Principal"
    persisted = await repo.get_by_id(acc.id, only_active=False)
    assert persisted is not None
    assert persisted.name == "Nubank Principal"
    assert persisted.is_active is False


@pytest.mark.anyio
async def test_update_account_use_case_not_found():
    repo = InMemoryAccountRepository()
    uc = UpdateAccountUseCase(repo)

    update_input = UpdateAccountInput(
        account_id=uuid4(),
        name="Inexistente",
    )
    with pytest.raises(AccountNotFoundError):
        await uc.execute(update_input)


@pytest.mark.anyio
async def test_clear_transaction_use_case_and_user_isolation():
    from contas.application.use_cases.transactions import ClearTransactionUseCase
    from contas.domain.enums import TransactionStatus
    from contas.domain.errors import TransactionNotFoundError
    from contas.schemas.transaction import ClearTransactionInput

    user1 = uuid4()
    user2 = uuid4()

    account_repo = InMemoryAccountRepository()
    tx_repo = InMemoryTransactionRepository()
    cat_repo = InMemoryCategoryRepository()

    acc = Account(
        name="Cartão Magalu",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("0.00"),
        user_id=user1,
    )
    await account_repo.create(acc)

    record_uc = RecordTransactionUseCase(account_repo, tx_repo, cat_repo)
    clear_uc = ClearTransactionUseCase(account_repo, tx_repo)

    # Record a pending invoice installment (e.g. 2/4 of 61.12)
    recorded = await record_uc.execute(
        RecordTransactionInput(
            amount="61.12",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="PICPAY*Cristiano D02/04",
            status=TransactionStatus.PENDING,
            total_installments=4,
            installment_number=2,
            user_id=user1,
        )
    )
    assert recorded["amount"] == "61.12"
    assert recorded["status"] == "pending"
    assert recorded["installment_number"] == 2
    assert recorded["total_installments"] == 4
    # Must NOT have generated 4 installments or divided 61.12 by 4
    assert len(tx_repo.transactions) == 1
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "0.00"
    )

    tx_id = UUID(recorded["id"])

    # Another user (user2) cannot clear user1's transaction
    wrong_user_input = ClearTransactionInput(transaction_id=tx_id, user_id=user2)
    with pytest.raises(TransactionNotFoundError):
        await clear_uc.execute(wrong_user_input)

    # user1 clears the pending transaction -> balance is updated
    cleared = await clear_uc.execute(
        ClearTransactionInput(transaction_id=tx_id, user_id=user1)
    )
    assert cleared["status"] == "cleared"
    assert cleared["source_account"]["new_balance"] == "-61.12"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "-61.12"
    )
    # Calling clear again on an already-cleared transaction is idempotent
    cleared_again = await clear_uc.execute(
        ClearTransactionInput(transaction_id=tx_id, user_id=user1)
    )
    assert cleared_again["status"] == "cleared"
    assert cleared_again["source_account"]["new_balance"] == "-61.12"

    # Also test clearing pending INCOME and TRANSFER
    acc2 = Account(
        name="Conta Corrente",
        account_type=AccountType.CHECKING,
        balance=Decimal("100.00"),
        user_id=user1,
    )
    await account_repo.create(acc2)

    inc_tx = await record_uc.execute(
        RecordTransactionInput(
            amount="200.00",
            transaction_type=TransactionType.INCOME,
            source_account_id=acc2.id,
            description="Salário Pendente",
            status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    cleared_inc = await clear_uc.execute(
        ClearTransactionInput(transaction_id=UUID(inc_tx["id"]), user_id=user1)
    )
    assert cleared_inc["source_account"]["new_balance"] == "300.00"

    trf_tx = await record_uc.execute(
        RecordTransactionInput(
            amount="61.12",
            transaction_type=TransactionType.TRANSFER,
            source_account_id=acc2.id,
            destination_account_id=acc.id,
            description="Pagamento Fatura",
            status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    cleared_trf = await clear_uc.execute(
        ClearTransactionInput(transaction_id=UUID(trf_tx["id"]), user_id=user1)
    )
    assert cleared_trf["source_account"]["new_balance"] == "238.88"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "0.00"
    )


@pytest.mark.anyio
async def test_update_transaction_status_use_case_revert_and_clear():
    account_repo = InMemoryAccountRepository()
    transaction_repo = InMemoryTransactionRepository()
    category_repo = InMemoryCategoryRepository()

    record_uc = RecordTransactionUseCase(account_repo, transaction_repo, category_repo)
    update_uc = UpdateTransactionStatusUseCase(account_repo, transaction_repo)

    user1 = uuid4()
    user2 = uuid4()

    # 1. EXPENSE: Initial balance R$ 1000.00
    acc = Account(
        name="Cartão Crédito",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("1000.00"),
        user_id=user1,
    )
    await account_repo.create(acc)

    # Create expense as CLEARED -> balance becomes 900.00
    res = await record_uc.execute(
        RecordTransactionInput(
            amount="100.00",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=acc.id,
            description="Supermercado",
            status=TransactionStatus.CLEARED,
            user_id=user1,
        )
    )
    tx_id = UUID(res["id"])
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "900.00"
    )

    # Multi-tenant test: user2 cannot update user1's transaction
    invalid_user_input = UpdateTransactionStatusInput(
        transaction_id=tx_id,
        new_status=TransactionStatus.PENDING,
        user_id=user2,
    )
    with pytest.raises(TransactionNotFoundError):
        await update_uc.execute(invalid_user_input)

    # Revert to PENDING: balance is restored to 1000.00 (+100.00)
    rev_res = await update_uc.execute(
        UpdateTransactionStatusInput(
            transaction_id=tx_id,
            new_status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    assert rev_res["new_status"] == "pending"
    assert rev_res["previous_status"] == "cleared"
    assert rev_res["source_account"]["new_balance"] == "1000.00"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "1000.00"
    )

    # Calling PENDING again is idempotent
    rev_again = await update_uc.execute(
        UpdateTransactionStatusInput(
            transaction_id=tx_id,
            new_status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    assert rev_again["new_status"] == "pending"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "1000.00"
    )

    # Clear it again: balance debited back to 900.00
    clr_res = await update_uc.execute(
        UpdateTransactionStatusInput(
            transaction_id=tx_id,
            new_status=TransactionStatus.CLEARED,
            user_id=user1,
        )
    )
    assert clr_res["new_status"] == "cleared"
    assert clr_res["source_account"]["new_balance"] == "900.00"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "900.00"
    )

    # 2. INCOME: Reverting CLEARED income removes money from balance
    inc_tx = await record_uc.execute(
        RecordTransactionInput(
            amount="500.00",
            transaction_type=TransactionType.INCOME,
            source_account_id=acc.id,
            description="Freelance",
            status=TransactionStatus.CLEARED,
            user_id=user1,
        )
    )
    inc_tx_id = UUID(inc_tx["id"])
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "1400.00"
    )

    rev_inc = await update_uc.execute(
        UpdateTransactionStatusInput(
            transaction_id=inc_tx_id,
            new_status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    assert rev_inc["new_status"] == "pending"
    assert rev_inc["source_account"]["new_balance"] == "900.00"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "900.00"
    )

    # 3. TRANSFER: Reverting CLEARED transfer restores source and deducts destination
    acc_dest = Account(
        name="Poupança",
        account_type=AccountType.SAVINGS,
        balance=Decimal("200.00"),
        user_id=user1,
    )
    await account_repo.create(acc_dest)

    trf_tx = await record_uc.execute(
        RecordTransactionInput(
            amount="100.00",
            transaction_type=TransactionType.TRANSFER,
            source_account_id=acc.id,
            destination_account_id=acc_dest.id,
            description="Transferência Poupança",
            status=TransactionStatus.CLEARED,
            user_id=user1,
        )
    )
    trf_id = UUID(trf_tx["id"])
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "800.00"
    )
    assert (
        await account_repo.get_by_id(acc_dest.id, user_id=user1)
    ).balance == Decimal("300.00")

    rev_trf = await update_uc.execute(
        UpdateTransactionStatusInput(
            transaction_id=trf_id,
            new_status=TransactionStatus.PENDING,
            user_id=user1,
        )
    )
    assert rev_trf["new_status"] == "pending"
    assert rev_trf["source_account"]["new_balance"] == "900.00"
    assert rev_trf["destination_account"]["new_balance"] == "200.00"
    assert (await account_repo.get_by_id(acc.id, user_id=user1)).balance == Decimal(
        "900.00"
    )
    assert (
        await account_repo.get_by_id(acc_dest.id, user_id=user1)
    ).balance == Decimal("200.00")


@pytest.mark.anyio
async def test_category_use_cases():
    category_repo = InMemoryCategoryRepository()
    create_uc = CreateCategoryUseCase(category_repo)
    list_uc = ListCategoriesUseCase(category_repo)
    user_id = uuid4()

    # Create category
    res = await create_uc.execute(
        CreateCategoryInput(
            name="Alimentação",
            category_type=CategoryType.EXPENSE,
            user_id=user_id,
        )
    )
    assert res["name"] == "Alimentação"
    assert res["category_type"] == "expense"

    # Duplicate name raises CategoryAlreadyExistsError
    dup_input = CreateCategoryInput(
        name="Alimentação",
        category_type=CategoryType.EXPENSE,
        user_id=user_id,
    )
    with pytest.raises(CategoryAlreadyExistsError):
        await create_uc.execute(dup_input)

    # List categories
    listed = await list_uc.execute(
        ListCategoriesInput(user_id=user_id, include_inactive=True)
    )
    assert listed["count"] == 1
    assert listed["categories"][0]["name"] == "Alimentação"


@pytest.mark.anyio
async def test_budget_use_cases():
    budget_repo = InMemoryBudgetRepository()
    category_repo = InMemoryCategoryRepository()
    set_budget_uc = SetBudgetUseCase(budget_repo, category_repo)
    user_id = uuid4()

    # Non-existent category
    non_existent_budget = SetBudgetInput(
        category_id=uuid4(),
        amount="500.00",
        month=11,
        year=2026,
        user_id=user_id,
    )
    with pytest.raises(CategoryNotFoundError):
        await set_budget_uc.execute(non_existent_budget)

    # Income category cannot have budget
    inc_cat = Category(
        name="Salário",
        category_type=CategoryType.INCOME,
        user_id=user_id,
    )
    await category_repo.create(inc_cat)
    inc_budget_input = SetBudgetInput(
        category_id=inc_cat.id,
        amount="500.00",
        month=11,
        year=2026,
        user_id=user_id,
    )
    with pytest.raises(ValidationError):
        await set_budget_uc.execute(inc_budget_input)

    # Expense category sets budget successfully
    exp_cat = Category(
        name="Lazer",
        category_type=CategoryType.EXPENSE,
        user_id=user_id,
    )
    await category_repo.create(exp_cat)
    b_res = await set_budget_uc.execute(
        SetBudgetInput(
            category_id=exp_cat.id,
            amount="300.00",
            month=11,
            year=2026,
            user_id=user_id,
        )
    )
    assert b_res["amount"] == "300.00"
    assert b_res["category_name"] == "Lazer"


@pytest.mark.anyio
async def test_delete_and_bulk_delete_accounts():
    account_repo = InMemoryAccountRepository()
    transaction_repo = InMemoryTransactionRepository()
    delete_uc = DeleteAccountUseCase(account_repo, transaction_repo)
    bulk_uc = BulkDeleteAccountsUseCase(account_repo)
    user_id = uuid4()

    # Non-existent account
    del_acc_not_found = DeleteAccountInput(account_id=uuid4(), user_id=user_id)
    with pytest.raises(AccountNotFoundError):
        await delete_uc.execute(del_acc_not_found)

    # Account without transactions: permanently deleted
    acc1 = Account(
        name="Conta 1",
        account_type=AccountType.CHECKING,
        balance=Decimal("0.00"),
        user_id=user_id,
    )
    await account_repo.create(acc1)
    del_res = await delete_uc.execute(
        DeleteAccountInput(account_id=acc1.id, user_id=user_id)
    )
    assert del_res["action_taken"] == "deleted"

    # Account with transactions without force_cascade: soft-deleted (deactivated)
    acc2 = Account(
        name="Conta 2",
        account_type=AccountType.CHECKING,
        balance=Decimal("100.00"),
        user_id=user_id,
    )
    await account_repo.create(acc2)
    tx = Transaction(
        amount=Decimal("50.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=acc2.id,
        user_id=user_id,
    )
    await transaction_repo.create(tx)

    deact_res = await delete_uc.execute(
        DeleteAccountInput(account_id=acc2.id, user_id=user_id, force_cascade=False)
    )
    assert deact_res["action_taken"] == "deactivated"

    # Account with transactions with force_cascade: permanently deleted
    force_res = await delete_uc.execute(
        DeleteAccountInput(account_id=acc2.id, user_id=user_id, force_cascade=True)
    )
    assert force_res["action_taken"] == "deleted"

    # Bulk delete
    acc3 = Account(
        name="Conta 3",
        account_type=AccountType.CHECKING,
        balance=Decimal("0.00"),
        user_id=user_id,
    )
    await account_repo.create(acc3)
    count = await bulk_uc.execute([acc3.id], user_id=user_id)
    assert count == 1


@pytest.mark.anyio
async def test_delete_transaction_and_installment_plan_use_cases():
    account_repo = InMemoryAccountRepository()
    transaction_repo = InMemoryTransactionRepository()
    delete_tx_uc = DeleteTransactionUseCase(account_repo, transaction_repo)
    plan_uc = GetInstallmentPlanUseCase(transaction_repo)
    user_id = uuid4()

    # Non-existent transaction raises TransactionNotFoundError
    del_tx_not_found = DeleteTransactionInput(transaction_id=uuid4(), user_id=user_id)
    with pytest.raises(TransactionNotFoundError):
        await delete_tx_uc.execute(del_tx_not_found)

    # Non-existent installment plan raises InstallmentPlanNotFoundError
    plan_not_found = GetInstallmentPlanInput(installment_id=uuid4(), user_id=user_id)
    with pytest.raises(InstallmentPlanNotFoundError):
        await plan_uc.execute(plan_not_found)

    # Create account and installment transactions
    acc = Account(
        name="Cartão Parcelas",
        account_type=AccountType.CREDIT_CARD,
        balance=Decimal("500.00"),
        user_id=user_id,
    )
    await account_repo.create(acc)
    inst_id = uuid4()

    tx1 = Transaction(
        amount=Decimal("100.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=acc.id,
        status=TransactionStatus.CLEARED,
        installment_id=inst_id,
        installment_number=1,
        total_installments=2,
        user_id=user_id,
        description="Notebook 1/2",
    )
    tx2 = Transaction(
        amount=Decimal("100.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=acc.id,
        status=TransactionStatus.PENDING,
        installment_id=inst_id,
        installment_number=2,
        total_installments=2,
        user_id=user_id,
        description="Notebook 2/2",
    )
    await transaction_repo.create(tx1)
    await transaction_repo.create(tx2)

    # Query installment plan
    plan_res = await plan_uc.execute(
        GetInstallmentPlanInput(installment_id=inst_id, user_id=user_id)
    )
    assert plan_res["total_amount"] == "200.00"
    assert plan_res["paid_amount"] == "100.00"
    assert plan_res["remaining_amount"] == "100.00"
    assert plan_res["paid_installments"] == 1

    # Delete all installments (reverts cleared amount to balance)
    del_res = await delete_tx_uc.execute(
        DeleteTransactionInput(
            transaction_id=tx1.id,
            delete_all_installments=True,
            user_id=user_id,
        )
    )
    assert del_res["deleted_count"] == 2
    assert del_res["reverted_amount"] == "100.00"
    assert (await account_repo.get_by_id(acc.id, user_id=user_id)).balance == Decimal(
        "600.00"
    )


def test_invoice_use_cases_delegation():
    from unittest.mock import MagicMock, patch

    with patch(
        "contas.application.use_cases.invoices.extract_text_from_pdf"
    ) as mock_ext:
        mock_ext.return_value = "Texto Fatura"
        assert ParseInvoiceUseCase.extract_text(b"dummy") == "Texto Fatura"

    with patch("contas.application.use_cases.invoices.check_pdf_encrypted") as mock_enc:
        mock_enc.return_value = False
        assert ParseInvoiceUseCase.is_encrypted(b"dummy") is False

    with patch(
        "contas.application.use_cases.invoices.parse_invoice_with_openai"
    ) as mock_parse:
        mock_parse.return_value = MagicMock()
        assert ParseInvoiceUseCase.parse_with_ai("texto", ["Outros"]) is not None

    with patch(
        "contas.application.use_cases.invoices.refine_items_with_chat"
    ) as mock_ref:
        mock_ref.return_value = ([], "ok")
        assert RefineInvoiceUseCase.refine_with_chat([], "remover", []) == ([], "ok")


@pytest.mark.anyio
async def test_get_budget_status_use_case():
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, MagicMock, patch

    from contas.models.budget import Budget as ORMBudget
    from contas.models.category import Category as ORMCategory
    from contas.models.transaction import Transaction as ORMTransaction

    budget_repo = InMemoryBudgetRepository()
    category_repo = InMemoryCategoryRepository()
    uc = GetBudgetStatusUseCase(budget_repo, category_repo)

    cid = uuid4()
    uid = uuid4()
    orm_budget = ORMBudget(
        id=uuid4(),
        category_id=cid,
        amount=Decimal("200.00"),
        month=11,
        year=2026,
        user_id=uid,
    )
    orm_cat = ORMCategory(
        id=cid, name="Supermercado", category_type="expense", user_id=uid
    )
    orm_tx = ORMTransaction(
        id=uuid4(),
        amount=Decimal("150.00"),
        transaction_type="expense",
        status="cleared",
        transaction_date=datetime(2026, 11, 15, tzinfo=UTC),
        due_date=datetime(2026, 11, 15, tzinfo=UTC),
        category_id=cid,
        user_id=uid,
    )

    mock_session = AsyncMock()
    mock_b_res = MagicMock()
    mock_b_res.all.return_value = [orm_budget]
    mock_c_res = MagicMock()
    mock_c_res.all.return_value = [orm_cat]
    mock_t_res = MagicMock()
    mock_t_res.all.return_value = [orm_tx]

    mock_session.exec.side_effect = [mock_b_res, mock_c_res, mock_t_res]

    @asynccontextmanager
    async def mock_ctx():
        yield mock_session

    with patch("contas.db.session.get_session", mock_ctx):
        res = await uc.execute(GetBudgetStatusInput(month=11, year=2026, user_id=uid))
        assert len(res["budgets"]) == 1
        assert res["budgets"][0]["spent_amount"] == "150.00"
        assert res["budgets"][0]["remaining_balance"] == "50.00"
        assert res["summary"]["total_spent"] == "150.00"

        # Filter with category_id
        mock_session.exec.side_effect = [mock_b_res, mock_c_res, mock_t_res]
        res_cat = await uc.execute(
            GetBudgetStatusInput(month=11, year=2026, user_id=uid, category_id=cid)
        )
        assert len(res_cat["budgets"]) == 1

        # Empty budgets
        empty_res = MagicMock()
        empty_res.all.return_value = []
        mock_session.exec.side_effect = [empty_res, empty_res]
        res_empty = await uc.execute(
            GetBudgetStatusInput(month=11, year=2026, user_id=uid)
        )
        assert len(res_empty["budgets"]) == 0


@pytest.mark.anyio
async def test_financial_summary_and_projections_variations():
    account_repo = InMemoryAccountRepository()
    transaction_repo = InMemoryTransactionRepository()
    summary_uc = GetFinancialSummaryUseCase(account_repo)
    proj_uc = GetDashboardProjectionsUseCase(account_repo, transaction_repo)
    user_id = uuid4()

    acc = Account(
        name="Investimento",
        account_type=AccountType.INVESTMENT,
        balance=Decimal("1000.00"),
        user_id=user_id,
    )
    await account_repo.create(acc)

    # 1. Summary with year only
    s1 = await summary_uc.execute(GetFinancialSummaryInput(year=2026, user_id=user_id))
    assert s1["reference_date"] == "2026-01-01"
    assert s1["total_assets"] == "1000.00"

    # 2. Summary with month only
    s2 = await summary_uc.execute(GetFinancialSummaryInput(month=5, user_id=user_id))
    assert "-05-01" in s2["reference_date"]

    # 3. Summary with default
    s3 = await summary_uc.execute(GetFinancialSummaryInput(user_id=user_id))
    assert s3["total_assets"] == "1000.00"

    # 4. Projections with valid until_date
    p1 = await proj_uc.execute(
        GetDashboardProjectionsInput(until_date="2026-12-31T23:59:59", user_id=user_id)
    )
    assert p1["total_current_balance"] == "1000.00"

    # 5. Projections with invalid until_date (triggers ValueError fallback)
    p2 = await proj_uc.execute(
        GetDashboardProjectionsInput(until_date="invalid-date", user_id=user_id)
    )
    assert p2["total_current_balance"] == "1000.00"


@pytest.mark.anyio
async def test_delete_transaction_income_and_transfer():
    account_repo = InMemoryAccountRepository()
    transaction_repo = InMemoryTransactionRepository()
    delete_tx_uc = DeleteTransactionUseCase(account_repo, transaction_repo)
    user_id = uuid4()

    src_acc = Account(
        name="Conta Origem",
        account_type=AccountType.CHECKING,
        balance=Decimal("500.00"),
        user_id=user_id,
    )
    dest_acc = Account(
        name="Conta Destino",
        account_type=AccountType.SAVINGS,
        balance=Decimal("200.00"),
        user_id=user_id,
    )
    await account_repo.create(src_acc)
    await account_repo.create(dest_acc)

    # Income transaction deletion
    tx_inc = Transaction(
        amount=Decimal("100.00"),
        transaction_type=TransactionType.INCOME,
        source_account_id=src_acc.id,
        status=TransactionStatus.CLEARED,
        user_id=user_id,
    )
    await transaction_repo.create(tx_inc)
    del_inc = await delete_tx_uc.execute(
        DeleteTransactionInput(transaction_id=tx_inc.id, user_id=user_id)
    )
    assert del_inc["deleted_count"] == 1
    # Balance of src_acc was 500, deleting cleared income subtracts 100 -> 400
    assert (
        await account_repo.get_by_id(src_acc.id, user_id=user_id)
    ).balance == Decimal("400.00")

    # Transfer transaction deletion
    tx_trf = Transaction(
        amount=Decimal("50.00"),
        transaction_type=TransactionType.TRANSFER,
        source_account_id=src_acc.id,
        destination_account_id=dest_acc.id,
        status=TransactionStatus.CLEARED,
        user_id=user_id,
    )
    await transaction_repo.create(tx_trf)
    del_trf = await delete_tx_uc.execute(
        DeleteTransactionInput(transaction_id=tx_trf.id, user_id=user_id)
    )
    assert del_trf["deleted_count"] == 1
    # Deleting transfer adds back to source (400 + 50 = 450) and subtracts from dest (200 - 50 = 150)
    assert (
        await account_repo.get_by_id(src_acc.id, user_id=user_id)
    ).balance == Decimal("450.00")
    assert (
        await account_repo.get_by_id(dest_acc.id, user_id=user_id)
    ).balance == Decimal("150.00")


@pytest.mark.anyio
async def test_record_transaction_and_statement_category_branches():
    account_repo = InMemoryAccountRepository()
    category_repo = InMemoryCategoryRepository()
    transaction_repo = InMemoryTransactionRepository()
    record_uc = RecordTransactionUseCase(account_repo, transaction_repo, category_repo)
    stmt_uc = GetStatementUseCase(account_repo, transaction_repo, category_repo)
    user_id = uuid4()

    src_acc = Account(
        name="Conta CC",
        account_type=AccountType.CHECKING,
        balance=Decimal("300.00"),
        user_id=user_id,
    )
    await account_repo.create(src_acc)

    cat = Category(
        name="Alimentação", category_type=CategoryType.EXPENSE, user_id=user_id
    )
    await category_repo.create(cat)

    # Transfer with non-existent destination account
    trf_missing_dest = RecordTransactionInput(
        amount="50.00",
        transaction_type=TransactionType.TRANSFER,
        source_account_id=src_acc.id,
        destination_account_id=uuid4(),
        user_id=user_id,
    )
    with pytest.raises(AccountNotFoundError):
        await record_uc.execute(trf_missing_dest)

    # Record with non-existent category
    rec_missing_cat = RecordTransactionInput(
        amount="50.00",
        transaction_type=TransactionType.EXPENSE,
        source_account_id=src_acc.id,
        category_id=uuid4(),
        user_id=user_id,
    )
    with pytest.raises(CategoryNotFoundError):
        await record_uc.execute(rec_missing_cat)

    # Record with valid category
    rec_res = await record_uc.execute(
        RecordTransactionInput(
            amount="50.00",
            transaction_type=TransactionType.EXPENSE,
            source_account_id=src_acc.id,
            category_id=cat.id,
            status=TransactionStatus.CLEARED,
            user_id=user_id,
        )
    )
    assert rec_res["id"] is not None

    # Get statement verifies category name is resolved
    stmt = await stmt_uc.execute(
        GetStatementInput(
            account_id=src_acc.id,
            start_date="2026-01-01",
            end_date="2026-12-31",
            user_id=user_id,
        )
    )
    assert stmt["transactions"][0]["category"] == "Alimentação"

    # UpdateTransactionStatusUseCase line 537 & 530 coverage
    status_uc = UpdateTransactionStatusUseCase(account_repo, transaction_repo)
    missing_tx_input = UpdateTransactionStatusInput(
        transaction_id=uuid4(),
        new_status=TransactionStatus.CLEARED,
        user_id=user_id,
    )
    with pytest.raises(TransactionNotFoundError):
        await status_uc.execute(missing_tx_input)

    orphan_tx = Transaction(
        amount=Decimal("20.00"),
        transaction_type=TransactionType.EXPENSE,
        source_account_id=uuid4(),  # not in account_repo
        status=TransactionStatus.PENDING,
        user_id=user_id,
    )
    await transaction_repo.create(orphan_tx)
    orphan_input = UpdateTransactionStatusInput(
        transaction_id=orphan_tx.id,
        new_status=TransactionStatus.CLEARED,
        user_id=user_id,
    )
    with pytest.raises(AccountNotFoundError):
        await status_uc.execute(orphan_input)
