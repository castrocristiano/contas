import asyncio
from uuid import UUID

from contas.application.container import get_container
from contas.domain.enums import TransactionStatus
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
from contas.server import create_server

_server = None


def get_mcp_server():
    global _server
    if _server is None:
        _server = create_server()
    return _server


def run_async(coro):
    """Safely run async coroutine in sync Streamlit context."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(asyncio.run, coro).result()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


class UIService:
    @staticmethod
    def register_user(name: str, email: str, username: str, password: str) -> dict:
        container = get_container()
        from contas.schemas.user import RegisterUserInput

        return run_async(
            container.register_user_uc.execute(
                RegisterUserInput(
                    name=name, email=email, username=username, password=password
                )
            )
        )

    @staticmethod
    def authenticate_user(identifier: str, password: str) -> dict:
        container = get_container()
        from contas.schemas.user import AuthenticateUserInput

        return run_async(
            container.authenticate_user_uc.execute(
                AuthenticateUserInput(identifier=identifier, password=password)
            )
        )

    @staticmethod
    def google_oauth(
        google_id: str, email: str, name: str, avatar_url: str | None = None
    ) -> dict:
        container = get_container()
        from contas.schemas.user import GoogleAuthInput

        return run_async(
            container.google_oauth_uc.execute(
                GoogleAuthInput(
                    google_id=google_id, email=email, name=name, avatar_url=avatar_url
                )
            )
        )

    @staticmethod
    def keycloak_oauth(
        keycloak_id: str,
        email: str,
        username: str,
        name: str,
        roles: list[str] | None = None,
        avatar_url: str | None = None,
    ) -> dict:
        container = get_container()
        from contas.schemas.user import KeycloakAuthInput

        return run_async(
            container.keycloak_oauth_uc.execute(
                KeycloakAuthInput(
                    keycloak_id=keycloak_id,
                    email=email,
                    username=username,
                    name=name,
                    roles=roles or [],
                    avatar_url=avatar_url,
                )
            )
        )

    @staticmethod
    def approve_user(user_id: str, approve: bool = True) -> dict:
        container = get_container()
        from contas.schemas.user import ApproveUserInput

        return run_async(
            container.approve_user_uc.execute(
                ApproveUserInput(user_id=user_id, approve=approve)
            )
        )

    @staticmethod
    def list_users() -> list[dict]:
        container = get_container()
        return run_async(container.list_users_uc.execute())

    @staticmethod
    def get_user_by_id(user_id: UUID | str) -> dict | None:
        async def _get() -> dict | None:
            uid = user_id if isinstance(user_id, UUID) else UUID(str(user_id))
            from contas.infrastructure.repositories.user import SQLAlchemyUserRepository

            repo = SQLAlchemyUserRepository()
            user = await repo.get_by_id(uid)
            if not user:
                return None
            return {
                "id": str(user.id),
                "name": user.name,
                "email": user.email,
                "username": user.username,
                "role": user.role,
                "is_active": user.is_active,
                "is_approved": user.is_approved,
                "avatar_url": user.avatar_url,
                "auth_provider": user.auth_provider,
            }

        return run_async(_get())

    @staticmethod
    def change_password(user_id: str, current_password: str, new_password: str) -> dict:
        container = get_container()
        from contas.schemas.user import ChangePasswordInput

        return run_async(
            container.change_password_uc.execute(
                ChangePasswordInput(
                    user_id=user_id,
                    current_password=current_password,
                    new_password=new_password,
                )
            )
        )

    @staticmethod
    def admin_reset_password(target_user_id: str, new_password: str) -> dict:
        container = get_container()
        from contas.schemas.user import AdminResetPasswordInput

        return run_async(
            container.admin_reset_password_uc.execute(
                AdminResetPasswordInput(
                    target_user_id=target_user_id,
                    new_password=new_password,
                )
            )
        )

    @staticmethod
    def list_accounts(
        include_inactive: bool = False, user_id: UUID | None = None
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["list_accounts"].fn
        return run_async(
            handler(
                payload=ListAccountsInput(
                    include_inactive=include_inactive, user_id=user_id
                )
            )
        )

    @staticmethod
    def create_account(
        name: str, account_type: str, initial_balance: str, user_id: UUID | None = None
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["create_account"].fn
        return run_async(
            handler(
                payload=CreateAccountInput(
                    name=name,
                    account_type=account_type,
                    initial_balance=initial_balance,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def update_account(
        account_id: UUID,
        name: str | None = None,
        is_active: bool | None = None,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["update_account"].fn
        return run_async(
            handler(
                payload=UpdateAccountInput(
                    account_id=account_id,
                    name=name,
                    is_active=is_active,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def delete_account(
        account_id: UUID,
        force_cascade: bool = False,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["delete_account"].fn
        return run_async(
            handler(
                payload=DeleteAccountInput(
                    account_id=account_id,
                    force_cascade=force_cascade,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def list_categories(
        category_type: str | None = None,
        include_inactive: bool = False,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["list_categories"].fn
        return run_async(
            handler(
                payload=ListCategoriesInput(
                    category_type=category_type,
                    include_inactive=include_inactive,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def create_category(
        name: str, category_type: str, user_id: UUID | None = None
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["create_category"].fn
        return run_async(
            handler(
                payload=CreateCategoryInput(
                    name=name,
                    category_type=category_type,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def get_statement(
        account_id: UUID,
        start_date: str,
        end_date: str,
        include_pending: bool = True,
        status_filter: str = "all",
        limit: int = 500,
        date_type: str = "transaction_date",
        search: str | None = None,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["get_statement"].fn
        return run_async(
            handler(
                payload=GetStatementInput(
                    account_id=account_id,
                    start_date=start_date,
                    end_date=end_date,
                    include_pending=include_pending,
                    status_filter=status_filter,
                    limit=limit,
                    date_type=date_type,
                    search=search,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def record_transaction(
        amount: str,
        transaction_type: str,
        source_account_id: UUID,
        destination_account_id: UUID | None = None,
        category_id: UUID | None = None,
        description: str = "",
        transaction_date: str | None = None,
        due_date: str | None = None,
        status: str = "cleared",
        total_installments: int | None = None,
        installment_number: int | None = None,
        total_amount: str | None = None,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["record_transaction"].fn
        return run_async(
            handler(
                payload=RecordTransactionInput(
                    amount=amount,
                    transaction_type=transaction_type,
                    source_account_id=source_account_id,
                    destination_account_id=destination_account_id,
                    category_id=category_id,
                    description=description,
                    transaction_date=transaction_date,
                    due_date=due_date,
                    status=status,
                    total_installments=total_installments,
                    installment_number=installment_number,
                    total_amount=total_amount,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def get_financial_summary(
        month: int | None = None,
        year: int | None = None,
        reference_date: str | None = None,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["get_financial_summary"].fn
        return run_async(
            handler(
                payload=GetFinancialSummaryInput(
                    month=month,
                    year=year,
                    reference_date=reference_date,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def get_budget_status(
        month: int | None = None,
        year: int | None = None,
        category_id: UUID | None = None,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["get_budget_status"].fn
        return run_async(
            handler(
                payload=GetBudgetStatusInput(
                    month=month,
                    year=year,
                    category_id=category_id,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def set_budget(
        category_id: UUID,
        amount: str,
        month: int,
        year: int,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["set_budget"].fn
        return run_async(
            handler(
                payload=SetBudgetInput(
                    category_id=category_id,
                    amount=amount,
                    month=month,
                    year=year,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def get_installment_plan(installment_id: UUID, user_id: UUID | None = None) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["get_installment_plan"].fn
        return run_async(
            handler(
                payload=GetInstallmentPlanInput(
                    installment_id=installment_id, user_id=user_id
                )
            )
        )

    @staticmethod
    def delete_transaction(
        transaction_id: UUID,
        delete_all_installments: bool = False,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["delete_transaction"].fn
        return run_async(
            handler(
                payload=DeleteTransactionInput(
                    transaction_id=transaction_id,
                    delete_all_installments=delete_all_installments,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def clear_transaction(
        transaction_id: UUID,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["clear_transaction"].fn
        return run_async(
            handler(
                payload=ClearTransactionInput(
                    transaction_id=transaction_id,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def update_transaction_status(
        transaction_id: UUID,
        new_status: TransactionStatus | str,
        user_id: UUID | None = None,
    ) -> dict:
        server = get_mcp_server()
        handler = server._tool_manager._tools["update_transaction_status"].fn
        status_enum = (
            TransactionStatus(new_status) if isinstance(new_status, str) else new_status
        )
        return run_async(
            handler(
                payload=UpdateTransactionStatusInput(
                    transaction_id=transaction_id,
                    new_status=status_enum,
                    user_id=user_id,
                )
            )
        )

    @staticmethod
    def revert_transaction_to_pending(
        transaction_id: UUID,
        user_id: UUID | None = None,
    ) -> dict:
        return UIService.update_transaction_status(
            transaction_id=transaction_id,
            new_status=TransactionStatus.PENDING,
            user_id=user_id,
        )

    @staticmethod
    def get_dashboard_projections(
        user_id: UUID | None = None,
        until_date: str | None = None,
    ) -> dict:
        container = get_container()
        from contas.schemas.account import GetDashboardProjectionsInput

        return run_async(
            container.get_dashboard_projections_uc.execute(
                GetDashboardProjectionsInput(
                    user_id=user_id,
                    until_date=until_date,
                )
            )
        )
