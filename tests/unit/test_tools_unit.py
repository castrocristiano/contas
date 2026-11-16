from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from contas.domain.enums import (
    AccountType,
    CategoryType,
    TransactionStatus,
    TransactionType,
)
from contas.domain.errors import AccountNotFoundError
from contas.schemas.account import (
    CreateAccountInput,
    DeleteAccountInput,
    ListAccountsInput,
    UpdateAccountInput,
)
from contas.schemas.budget import GetBudgetStatusInput, SetBudgetInput
from contas.schemas.category import CreateCategoryInput, ListCategoriesInput
from contas.schemas.transaction import (
    ClearTransactionInput,
    DeleteTransactionInput,
    GetFinancialSummaryInput,
    GetInstallmentPlanInput,
    GetStatementInput,
    RecordTransactionInput,
    UpdateTransactionStatusInput,
)
from contas.tools.accounts import register_account_tools
from contas.tools.budgets import register_budget_tools
from contas.tools.categories import register_category_tools
from contas.tools.errors import (
    AccountNotFoundError as ToolAccountNotFoundError,
)
from contas.tools.errors import (
    ContasError as ToolContasError,
)
from contas.tools.errors import (
    ValidationError as ToolValidationError,
)
from contas.tools.health import register_health_tools
from contas.tools.transactions import register_transaction_tools


@pytest.fixture
def mock_container():
    c = MagicMock()
    c.create_account_uc.execute = AsyncMock(
        return_value={"id": str(uuid4()), "name": "Conta"}
    )
    c.list_accounts_uc.execute = AsyncMock(return_value={"accounts": [], "count": 0})
    c.update_account_uc.execute = AsyncMock(
        return_value={"id": str(uuid4()), "name": "Atualizada"}
    )
    c.delete_account_uc.execute = AsyncMock(
        return_value={"account_id": str(uuid4()), "action_taken": "deleted"}
    )
    c.bulk_delete_accounts_uc.execute = AsyncMock(return_value=1)

    c.create_category_uc.execute = AsyncMock(
        return_value={"id": str(uuid4()), "name": "Categoria"}
    )
    c.list_categories_uc.execute = AsyncMock(
        return_value={"categories": [], "count": 0}
    )

    c.set_budget_uc.execute = AsyncMock(return_value={"amount": "100.00"})
    c.get_budget_status_uc.execute = AsyncMock(return_value={"summary": {}})

    c.record_transaction_uc.execute = AsyncMock(return_value={"id": str(uuid4())})
    c.get_statement_uc.execute = AsyncMock(return_value={"transactions": []})
    c.get_installment_plan_uc.execute = AsyncMock(return_value={"installments": []})
    c.get_financial_summary_uc.execute = AsyncMock(return_value={"net": "0.00"})
    c.delete_transaction_uc.execute = AsyncMock(return_value={"deleted_count": 1})
    c.clear_transaction_uc.execute = AsyncMock(return_value={"status": "cleared"})
    c.update_transaction_status_uc.execute = AsyncMock(
        return_value={"new_status": "pending"}
    )
    return c


@pytest.fixture
def fake_mcp():
    class FakeMCPServer:
        def __init__(self):
            self.tools = {}

        def tool(self):
            def decorator(fn):
                self.tools[fn.__name__] = fn
                return fn

            return decorator

    server = FakeMCPServer()
    register_account_tools(server)
    register_category_tools(server)
    register_budget_tools(server)
    register_transaction_tools(server)
    register_health_tools(server)
    return server


@pytest.mark.anyio
async def test_account_tools(fake_mcp, mock_container):
    with patch("contas.tools.accounts.get_container", return_value=mock_container):
        res1 = await fake_mcp.tools["create_account"](
            CreateAccountInput(
                name="Banco",
                account_type=AccountType.CHECKING,
                initial_balance="100.00",
            )
        )
        assert "id" in res1

        res2 = await fake_mcp.tools["list_accounts"](ListAccountsInput())
        assert "accounts" in res2

        res3 = await fake_mcp.tools["update_account"](
            UpdateAccountInput(account_id=uuid4(), name="Novo")
        )
        assert "id" in res3

        res4 = await fake_mcp.tools["delete_account"](
            DeleteAccountInput(account_id=uuid4())
        )
        assert res4["action_taken"] == "deleted"

        # Test error handling in _execute_uc
        mock_container.delete_account_uc.execute = AsyncMock(
            side_effect=AccountNotFoundError("123")
        )
        err_res = await fake_mcp.tools["delete_account"](
            DeleteAccountInput(account_id=uuid4())
        )
        assert "error" in err_res
        assert err_res["error"]["code"] == "ACCOUNT_NOT_FOUND"


@pytest.mark.anyio
async def test_category_and_budget_tools(fake_mcp, mock_container):
    with (
        patch("contas.tools.categories.get_container", return_value=mock_container),
        patch("contas.tools.budgets.get_container", return_value=mock_container),
    ):
        cat_res = await fake_mcp.tools["create_category"](
            CreateCategoryInput(name="Mercado", category_type=CategoryType.EXPENSE)
        )
        assert "id" in cat_res

        cat_list = await fake_mcp.tools["list_categories"](ListCategoriesInput())
        assert "categories" in cat_list

        b_res = await fake_mcp.tools["set_budget"](
            SetBudgetInput(category_id=uuid4(), amount="200.00", month=11, year=2026)
        )
        assert b_res["amount"] == "100.00"

        b_stat = await fake_mcp.tools["get_budget_status"](
            GetBudgetStatusInput(month=11, year=2026)
        )
        assert "summary" in b_stat


@pytest.mark.anyio
async def test_transaction_and_health_tools(fake_mcp, mock_container):
    with patch("contas.tools.transactions.get_container", return_value=mock_container):
        t1 = await fake_mcp.tools["record_transaction"](
            RecordTransactionInput(
                amount="50.00",
                transaction_type=TransactionType.EXPENSE,
                source_account_id=uuid4(),
                description="Café",
            )
        )
        assert "id" in t1

        stmt = await fake_mcp.tools["get_statement"](
            GetStatementInput(
                account_id=uuid4(), start_date="2026-11-01", end_date="2026-11-30"
            )
        )
        assert "transactions" in stmt

        plan = await fake_mcp.tools["get_installment_plan"](
            GetInstallmentPlanInput(installment_id=uuid4())
        )
        assert "installments" in plan

        summary = await fake_mcp.tools["get_financial_summary"](
            GetFinancialSummaryInput()
        )
        assert "net" in summary

        del_tx = await fake_mcp.tools["delete_transaction"](
            DeleteTransactionInput(transaction_id=uuid4())
        )
        assert del_tx["deleted_count"] == 1

        clr_tx = await fake_mcp.tools["clear_transaction"](
            ClearTransactionInput(transaction_id=uuid4())
        )
        assert clr_tx["status"] == "cleared"

        upd_tx = await fake_mcp.tools["update_transaction_status"](
            UpdateTransactionStatusInput(
                transaction_id=uuid4(), new_status=TransactionStatus.PENDING
            )
        )
        assert upd_tx["new_status"] == "pending"

    @asynccontextmanager
    async def fake_session_ctx():
        mock_sess = AsyncMock()
        mock_sess.exec = AsyncMock()
        yield mock_sess

    with patch("contas.tools.health.get_session", fake_session_ctx):
        h = await fake_mcp.tools["health_check"]()
        assert h["status"] == "healthy"

    @asynccontextmanager
    async def failing_session_ctx():
        raise RuntimeError("DB Down")
        yield  # unreachable

    with patch("contas.tools.health.get_session", failing_session_ctx):
        h_fail = await fake_mcp.tools["health_check"]()
        assert h_fail["status"] == "unhealthy"


def test_tool_errors_to_dict():
    err = ToolContasError(
        code="TEST_ERR", message="Test message", details={"key": "value"}
    )
    d = err.to_dict()
    assert d["error"]["code"] == "TEST_ERR"
    assert d["error"]["message"] == "Test message"
    assert d["error"]["details"] == {"key": "value"}

    val_err = ToolValidationError("Invalid input", details={"field": "amount"})
    assert val_err.code == "VALIDATION_ERROR"
    assert val_err.to_dict()["error"]["details"] == {"field": "amount"}

    acc_err = ToolAccountNotFoundError("acc-123")
    assert acc_err.code == "ACCOUNT_NOT_FOUND"
    assert acc_err.details["account_id"] == "acc-123"


@pytest.mark.anyio
async def test_tools_exception_handling(fake_mcp):
    err_container = MagicMock()
    err_container.create_account_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("a1")
    )
    err_container.list_accounts_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("a2")
    )
    err_container.update_account_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("a3")
    )
    err_container.delete_account_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("a4")
    )
    err_container.create_category_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("c1")
    )
    err_container.list_categories_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("c2")
    )
    err_container.set_budget_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("b1")
    )
    err_container.get_budget_status_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("b2")
    )
    err_container.record_transaction_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("t1")
    )
    err_container.update_transaction_status_uc.execute = AsyncMock(
        side_effect=AccountNotFoundError("u1")
    )

    with patch("contas.tools.accounts.get_container", return_value=err_container):
        res1 = await fake_mcp.tools["create_account"](
            CreateAccountInput(name="C", account_type=AccountType.CHECKING)
        )
        assert "error" in res1

        res2 = await fake_mcp.tools["list_accounts"](ListAccountsInput())
        assert "error" in res2

        res3 = await fake_mcp.tools["update_account"](
            UpdateAccountInput(account_id=uuid4(), name="X")
        )
        assert "error" in res3

        res4 = await fake_mcp.tools["delete_account"](
            DeleteAccountInput(account_id=uuid4())
        )
        assert "error" in res4

    with patch("contas.tools.categories.get_container", return_value=err_container):
        res5 = await fake_mcp.tools["create_category"](
            CreateCategoryInput(name="C", category_type=CategoryType.EXPENSE)
        )
        assert "error" in res5

        res6 = await fake_mcp.tools["list_categories"](ListCategoriesInput())
        assert "error" in res6

    with patch("contas.tools.budgets.get_container", return_value=err_container):
        res7 = await fake_mcp.tools["set_budget"](
            SetBudgetInput(category_id=uuid4(), amount="100.00", month=11, year=2026)
        )
        assert "error" in res7

        res8 = await fake_mcp.tools["get_budget_status"](GetBudgetStatusInput())
        assert "error" in res8

    with patch("contas.tools.transactions.get_container", return_value=err_container):
        res9 = await fake_mcp.tools["record_transaction"](
            RecordTransactionInput(
                amount="10.00",
                transaction_type=TransactionType.EXPENSE,
                source_account_id=uuid4(),
            )
        )
        assert "error" in res9

        res10 = await fake_mcp.tools["update_transaction_status"](
            UpdateTransactionStatusInput(
                transaction_id=uuid4(),
                new_status=TransactionStatus.PENDING,
            )
        )
        assert "error" in res10
