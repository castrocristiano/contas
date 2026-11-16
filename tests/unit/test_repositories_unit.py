from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from contas.domain.entities import (
    Account as DomainAccount,
)
from contas.domain.entities import (
    Budget as DomainBudget,
)
from contas.domain.entities import (
    Category as DomainCategory,
)
from contas.domain.entities import (
    Transaction as DomainTransaction,
)
from contas.domain.entities import (
    User as DomainUser,
)
from contas.domain.enums import (
    AccountType,
    CategoryType,
    TransactionType,
)
from contas.infrastructure.repositories.account import SQLAlchemyAccountRepository
from contas.infrastructure.repositories.budget import SQLAlchemyBudgetRepository
from contas.infrastructure.repositories.category import SQLAlchemyCategoryRepository
from contas.infrastructure.repositories.transaction import (
    SQLAlchemyTransactionRepository,
)
from contas.infrastructure.repositories.user import SQLAlchemyUserRepository
from contas.models.account import Account as ORMAccount
from contas.models.budget import Budget as ORMBudget
from contas.models.category import Category as ORMCategory
from contas.models.transaction import Transaction as ORMTransaction
from contas.models.user import AuthProvider, UserRole
from contas.models.user import User as ORMUser


@pytest.fixture
def mock_session():
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.delete = AsyncMock()
    session.exec = AsyncMock()

    @asynccontextmanager
    async def _begin_ctx():
        yield session

    session.begin = MagicMock(side_effect=_begin_ctx)
    return session


@pytest.fixture
def session_ctx(mock_session):
    @asynccontextmanager
    async def _ctx():
        yield mock_session

    return _ctx


@pytest.mark.anyio
async def test_account_repository(mock_session, session_ctx):
    repo = SQLAlchemyAccountRepository()
    uid = uuid4()
    aid = uuid4()
    orm_acc = ORMAccount(
        id=aid,
        name="Conta Principal",
        account_type="checking",
        balance=Decimal("100.00"),
        currency="BRL",
        is_active=True,
        user_id=uid,
        created_at=datetime.now(UTC),
    )

    with patch("contas.infrastructure.repositories.account.get_session", session_ctx):
        # 1. get_by_id
        mock_result = MagicMock()
        mock_result.first.return_value = orm_acc
        mock_session.exec.return_value = mock_result
        acc = await repo.get_by_id(aid, user_id=uid)
        assert acc is not None
        assert acc.name == "Conta Principal"

        # 2. list_all
        mock_result.all.return_value = [orm_acc]
        mock_session.exec.return_value = mock_result
        accs = await repo.list_all(user_id=uid)
        assert len(accs) == 1

        # 3. create
        domain_acc = DomainAccount(
            id=aid,
            name="Conta Nova",
            account_type=AccountType.CHECKING,
            balance=Decimal("50.00"),
            user_id=uid,
        )
        created = await repo.create(domain_acc)
        assert created.id == aid

        # 4. update
        updated = await repo.update(domain_acc)
        assert updated.id == aid

        # 5. delete
        mock_result.first.return_value = orm_acc
        del_ok = await repo.delete(aid, user_id=uid)
        assert del_ok is True

        # 6. bulk_delete
        assert await repo.bulk_delete([], user_id=uid) == 0
        mock_result.all.return_value = [orm_acc]
        count = await repo.bulk_delete([aid], user_id=uid, cascade=True)
        assert count == 1

        # 7. list_all with account_type
        accs_type = await repo.list_all(user_id=uid, account_type="checking")
        assert len(accs_type) == 1


@pytest.mark.anyio
async def test_category_repository(mock_session, session_ctx):
    repo = SQLAlchemyCategoryRepository()
    uid = uuid4()
    cid = uuid4()
    orm_cat = ORMCategory(
        id=cid,
        name="Transporte",
        category_type="expense",
        is_active=True,
        user_id=uid,
        created_at=datetime.now(UTC),
    )

    with patch("contas.infrastructure.repositories.category.get_session", session_ctx):
        mock_result = MagicMock()
        mock_result.first.return_value = orm_cat
        mock_session.exec.return_value = mock_result

        cat = await repo.get_by_id(cid, user_id=uid)
        assert cat is not None
        assert cat.name == "Transporte"

        cat_name = await repo.get_by_name("Transporte", user_id=uid)
        assert cat_name is not None

        mock_result.all.return_value = [orm_cat]
        cats = await repo.list_all(user_id=uid)
        assert len(cats) == 1

        domain_cat = DomainCategory(
            id=cid,
            name="Transporte",
            category_type=CategoryType.EXPENSE,
            user_id=uid,
        )
        created = await repo.create(domain_cat)
        assert created.id == cid


@pytest.mark.anyio
async def test_budget_repository(mock_session, session_ctx):
    repo = SQLAlchemyBudgetRepository()
    uid = uuid4()
    cid = uuid4()
    bid = uuid4()
    orm_b = ORMBudget(
        id=bid,
        category_id=cid,
        amount=Decimal("500.00"),
        month=11,
        year=2026,
        user_id=uid,
        created_at=datetime.now(UTC),
    )

    with patch("contas.infrastructure.repositories.budget.get_session", session_ctx):
        mock_result = MagicMock()
        mock_result.first.return_value = orm_b
        mock_result.all.return_value = [MagicMock(amount=Decimal("150.00"))]
        mock_session.exec.return_value = mock_result

        b = await repo.get(cid, 11, 2026, user_id=uid)
        assert b is not None
        assert b.amount == Decimal("500.00")

        domain_b = DomainBudget(
            id=bid,
            category_id=cid,
            amount=Decimal("500.00"),
            month=11,
            year=2026,
            user_id=uid,
        )
        saved = await repo.set_budget(domain_b)
        assert saved.amount == Decimal("500.00")

        spent = await repo.get_spent_for_category(cid, 11, 2026, user_id=uid)
        assert spent == Decimal("150.00")

        # set_budget for new budget (existing=None)
        mock_result.first.return_value = None
        new_b = await repo.set_budget(domain_b)
        assert new_b.amount == Decimal("500.00")


@pytest.mark.anyio
async def test_transaction_repository(mock_session, session_ctx):
    repo = SQLAlchemyTransactionRepository()
    uid = uuid4()
    aid = uuid4()
    tid = uuid4()
    orm_tx = ORMTransaction(
        id=tid,
        amount=Decimal("25.00"),
        transaction_type="expense",
        status="cleared",
        transaction_date=datetime.now(UTC),
        due_date=datetime.now(UTC),
        description="Lanche",
        source_account_id=aid,
        destination_account_id=None,
        category_id=None,
        user_id=uid,
        created_at=datetime.now(UTC),
    )

    with patch(
        "contas.infrastructure.repositories.transaction.get_session", session_ctx
    ):
        mock_result = MagicMock()
        mock_result.first.return_value = orm_tx
        mock_result.all.return_value = [orm_tx]
        mock_session.exec.return_value = mock_result

        tx = await repo.get_by_id(tid, user_id=uid)
        assert tx is not None

        domain_tx = DomainTransaction(
            id=tid,
            amount=Decimal("25.00"),
            transaction_type=TransactionType.EXPENSE,
            source_account_id=aid,
            user_id=uid,
        )
        created = await repo.create(domain_tx)
        assert created.id == tid

        created_many = await repo.create_many([domain_tx])
        assert len(created_many) == 1

        updated = await repo.update(domain_tx)
        assert updated.id == tid

        del_ok = await repo.delete(tid, user_id=uid)
        assert del_ok is True

        bulk_cnt = await repo.bulk_delete([tid], user_id=uid)
        assert bulk_cnt == 1

        txs = await repo.list_by_account(aid, user_id=uid)
        assert len(txs) == 1

        pending = await repo.list_pending_by_user(user_id=uid)
        assert len(pending) == 1

        inst = await repo.list_by_installment_id(uuid4(), user_id=uid)
        assert len(inst) == 1

        del_inst = await repo.delete_by_installment_id(uuid4(), user_id=uid)
        assert len(del_inst) == 1

        cnt = await repo.count_by_account(aid, user_id=uid)
        assert cnt == 1

        summary = await repo.get_summary_by_account(aid, user_id=uid)
        assert "expense" in summary


@pytest.mark.anyio
async def test_user_repository(mock_session, session_ctx):
    repo = SQLAlchemyUserRepository()
    uid = uuid4()
    orm_user = ORMUser(
        id=uid,
        email="user@example.com",
        username="testuser",
        full_name="Test User",
        auth_provider="keycloak",
        google_id=None,
        is_active=True,
        is_approved=True,
        role="user",
        hashed_password=None,
        created_at=datetime.now(UTC),
    )

    with patch("contas.infrastructure.repositories.user.get_session", session_ctx):
        mock_result = MagicMock()
        mock_result.first.return_value = orm_user
        mock_result.all.return_value = [orm_user]
        mock_result.one.return_value = 1
        mock_session.exec.return_value = mock_result

        u1 = await repo.get_by_id(uid)
        assert u1 is not None

        u2 = await repo.get_by_email("user@example.com")
        assert u2 is not None

        u3 = await repo.get_by_username("testuser")
        assert u3 is not None

        u4 = await repo.get_by_google_id("g123")
        assert u4 is not None

        count_result = MagicMock()
        count_result.first.return_value = 1
        mock_session.exec.return_value = count_result
        cnt = await repo.count()
        assert cnt == 1

        mock_session.exec.return_value = mock_result

        def_u = await repo.get_default_user()
        assert def_u is not None

        all_u = await repo.list_all()
        assert len(all_u) == 1

        domain_u = DomainUser(
            id=uid,
            name="New User",
            email="new@example.com",
            username="newuser",
            auth_provider=AuthProvider.KEYCLOAK,
            role=UserRole.USER,
        )
        created = await repo.create(domain_u)
        assert created.id == uid

        updated = await repo.update(domain_u)
        assert updated.id == uid
