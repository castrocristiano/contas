from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from contas.domain.enums import (
    AccountType,
    CategoryType,
    TransactionStatus,
    TransactionType,
)
from contas.ui.services import UIService


@pytest.fixture
def mock_mcp():
    server = MagicMock()
    tool_mgr = MagicMock()
    server._tool_manager = tool_mgr
    tools = {}

    def add_mock_tool(name, return_val):
        mock_tool = MagicMock()
        mock_tool.fn = AsyncMock(return_value=return_val)
        tools[name] = mock_tool

    add_mock_tool("create_account", {"id": str(uuid4()), "name": "Conta"})
    add_mock_tool("list_accounts", {"accounts": [], "count": 0})
    add_mock_tool("update_account", {"id": str(uuid4())})
    add_mock_tool("delete_account", {"action_taken": "deleted"})
    add_mock_tool("create_category", {"id": str(uuid4())})
    add_mock_tool("list_categories", {"categories": [], "count": 0})
    add_mock_tool("set_budget", {"amount": "100.00"})
    add_mock_tool("get_budget_status", {"summary": {}})
    add_mock_tool("record_transaction", {"id": str(uuid4())})
    add_mock_tool("get_statement", {"transactions": []})
    add_mock_tool("get_installment_plan", {"installments": []})
    add_mock_tool("get_financial_summary", {"net": "0.00"})
    add_mock_tool("delete_transaction", {"deleted_count": 1})
    add_mock_tool("clear_transaction", {"status": "cleared"})
    add_mock_tool("update_transaction_status", {"new_status": "pending"})

    tool_mgr._tools = tools
    return server


def test_ui_services_methods(mock_mcp):
    with patch("contas.ui.services.get_mcp_server", return_value=mock_mcp):
        # Accounts
        assert "id" in UIService.create_account("Conta", AccountType.CHECKING, "10.00")
        assert "accounts" in UIService.list_accounts()
        assert "id" in UIService.update_account(uuid4(), name="Renomeada")
        assert "action_taken" in UIService.delete_account(uuid4())

        # Categories
        assert "id" in UIService.create_category("Alimentação", CategoryType.EXPENSE)
        assert "categories" in UIService.list_categories()

        # Budgets
        assert "amount" in UIService.set_budget(uuid4(), "150.00", 11, 2026)
        assert "summary" in UIService.get_budget_status(11, 2026)

        # Transactions
        assert "id" in UIService.record_transaction(
            "50.00", TransactionType.EXPENSE, uuid4(), description="Café"
        )
        assert "transactions" in UIService.get_statement(
            uuid4(), "2026-11-01", "2026-11-30"
        )
        assert "installments" in UIService.get_installment_plan(uuid4())
        assert "net" in UIService.get_financial_summary()
        assert "deleted_count" in UIService.delete_transaction(uuid4())
        assert "status" in UIService.clear_transaction(uuid4())
        assert "new_status" in UIService.update_transaction_status(
            uuid4(), TransactionStatus.PENDING
        )
        assert "new_status" in UIService.revert_transaction_to_pending(uuid4())
