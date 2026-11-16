from uuid import uuid4

import pytest

from contas.application.ports.repositories import IUserRepository
from contas.application.use_cases.auth import (
    AdminResetPasswordUseCase,
    ApproveUserUseCase,
    AuthenticateUserUseCase,
    ChangePasswordUseCase,
    GoogleOAuthUseCase,
    ListUsersUseCase,
    RegisterUserUseCase,
)
from contas.domain.entities import User
from contas.domain.errors import (
    AccountPendingApprovalError,
    InvalidCredentialsError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from contas.schemas.user import (
    AdminResetPasswordInput,
    ApproveUserInput,
    AuthenticateUserInput,
    ChangePasswordInput,
    GoogleAuthInput,
    RegisterUserInput,
)


class InMemoryUserRepository(IUserRepository):
    def __init__(self):
        self.users: dict = {}

    async def get_by_id(self, user_id):
        return self.users.get(user_id)

    async def get_by_email(self, email: str):
        for u in self.users.values():
            if u.email == email.lower().strip():
                return u
        return None

    async def get_by_username(self, username: str):
        for u in self.users.values():
            if u.username == username.lower().strip():
                return u
        return None

    async def get_by_google_id(self, google_id: str):
        for u in self.users.values():
            if u.google_id == google_id:
                return u
        return None

    async def count(self) -> int:
        return len(self.users)

    async def list_all(self, limit: int = 100, offset: int = 0):
        return list(self.users.values())[offset : offset + limit]

    async def create(self, user: User) -> User:
        self.users[user.id] = user
        return user

    async def update(self, user: User) -> User:
        self.users[user.id] = user
        return user


@pytest.mark.anyio
async def test_first_user_is_admin_and_approved():
    repo = InMemoryUserRepository()
    reg_uc = RegisterUserUseCase(repo)
    auth_uc = AuthenticateUserUseCase(repo)

    res = await reg_uc.execute(
        RegisterUserInput(
            name="Super Admin",
            email="admin@example.com",
            username="admin",
            password="securepassword123",
        )
    )
    assert res["role"] == "admin"
    assert res["is_approved"] is True

    # Can authenticate immediately
    logged = await auth_uc.execute(
        AuthenticateUserInput(
            identifier="admin",
            password="securepassword123",
        )
    )
    assert logged["username"] == "admin"
    assert logged["role"] == "admin"


@pytest.mark.anyio
async def test_second_user_is_not_approved_until_admin_approves():
    repo = InMemoryUserRepository()
    reg_uc = RegisterUserUseCase(repo)
    auth_uc = AuthenticateUserUseCase(repo)
    approve_uc = ApproveUserUseCase(repo)

    # 1. Admin registered
    await reg_uc.execute(
        RegisterUserInput(
            name="Admin",
            email="admin@example.com",
            username="admin",
            password="adminpassword",
        )
    )

    # 2. Second user registers
    user2 = await reg_uc.execute(
        RegisterUserInput(
            name="Cliente Normal",
            email="cliente@example.com",
            username="cliente",
            password="clientepassword",
        )
    )
    assert user2["role"] == "user"
    assert user2["is_approved"] is False

    # 3. User tries to log in and receives AccountPendingApprovalError
    with pytest.raises(AccountPendingApprovalError):
        await auth_uc.execute(
            AuthenticateUserInput(
                identifier="cliente",
                password="clientepassword",
            )
        )

    # 4. Admin approves user
    approved = await approve_uc.execute(
        ApproveUserInput(
            user_id=user2["id"],
            approve=True,
        )
    )
    assert approved["is_approved"] is True

    # 5. User can now authenticate
    logged = await auth_uc.execute(
        AuthenticateUserInput(
            identifier="cliente",
            password="clientepassword",
        )
    )
    assert logged["username"] == "cliente"


@pytest.mark.anyio
async def test_duplicate_email_or_username_raises_error():
    repo = InMemoryUserRepository()
    reg_uc = RegisterUserUseCase(repo)

    await reg_uc.execute(
        RegisterUserInput(
            name="User 1",
            email="user1@example.com",
            username="user1",
            password="password123",
        )
    )

    with pytest.raises(UserAlreadyExistsError, match="e-mail"):
        await reg_uc.execute(
            RegisterUserInput(
                name="User 2",
                email="user1@example.com",
                username="user2",
                password="password123",
            )
        )

    with pytest.raises(UserAlreadyExistsError, match="login"):
        await reg_uc.execute(
            RegisterUserInput(
                name="User 3",
                email="user3@example.com",
                username="user1",
                password="password123",
            )
        )


@pytest.mark.anyio
async def test_keycloak_oauth_use_case_admin_and_regular_users():
    from contas.application.use_cases.auth import KeycloakOAuthUseCase
    from contas.schemas.user import KeycloakAuthInput

    repo = InMemoryUserRepository()
    kc_uc = KeycloakOAuthUseCase(repo)

    # 1. First user via Keycloak (becomes admin and approved)
    first_res = await kc_uc.execute(
        KeycloakAuthInput(
            keycloak_id="kc-sub-1",
            email="kc_admin@example.com",
            username="kc_admin",
            name="Keycloak Admin",
            roles=["user"],
        )
    )
    assert first_res["role"] == "admin"
    assert first_res["is_approved"] is True

    # 2. Second user via Keycloak with 'admin' role in Keycloak is also auto-approved
    second_res = await kc_uc.execute(
        KeycloakAuthInput(
            keycloak_id="kc-sub-2",
            email="kc_role_admin@example.com",
            username="kc_admin",  # colliding username should get suffix kc_admin1
            name="Role Admin",
            roles=["admin"],
        )
    )
    assert second_res["role"] == "admin"
    assert second_res["is_approved"] is True
    assert second_res["username"] == "kc_admin1"

    # 3. Third user without admin role requires approval
    pending_input = KeycloakAuthInput(
        keycloak_id="kc-sub-3",
        email="regular@example.com",
        username="regular_user",
        name="Regular User",
        roles=["user"],
    )
    with pytest.raises(AccountPendingApprovalError):
        await kc_uc.execute(pending_input)

    # 4. Existing user logging in again with 'admin' role gets promoted and approved
    promoted = await kc_uc.execute(
        KeycloakAuthInput(
            keycloak_id="kc-sub-3",
            email="regular@example.com",
            username="regular_user",
            name="Regular User Updated",
            roles=["admin"],
            avatar_url="https://example.com/avatar.png",
        )
    )
    assert promoted["is_approved"] is True
    assert promoted["role"] == "admin"
    assert promoted["name"] == "Regular User Updated"


def test_keycloak_oauth_service_urls_and_token_exchange(monkeypatch):
    import base64
    import json

    from contas.security.oauth_keycloak import KeycloakOAuthService

    svc = KeycloakOAuthService(
        server_url="http://localhost:8180",
        internal_url="http://keycloak:8080",
        realm="contas",
        client_id="contas-app",
        client_secret="test-client-secret",
        redirect_uri="http://localhost:8501",
    )
    assert svc.is_configured is True
    auth_url = svc.get_authorization_url()
    assert (
        "http://localhost:8180/realms/contas/protocol/openid-connect/auth" in auth_url
    )
    assert "client_id=contas-app" in auth_url

    reg_url = svc.get_registration_url()
    assert "/protocol/openid-connect/registrations" in reg_url

    logout_url = svc.get_logout_url()
    assert "/protocol/openid-connect/logout" in logout_url

    # Build a fake JWT with realm_access and resource_access roles
    header_b64 = (
        base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode())
        .decode()
        .rstrip("=")
    )
    payload_b64 = (
        base64.urlsafe_b64encode(
            json.dumps(
                {
                    "sub": "kc-uuid-999",
                    "preferred_username": "cristiano",
                    "realm_access": {"roles": ["admin", "user"]},
                    "resource_access": {"contas-app": {"roles": ["manager"]}},
                }
            ).encode()
        )
        .decode()
        .rstrip("=")
    )
    fake_jwt = f"{header_b64}.{payload_b64}.sig"

    class FakeResponse:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    def fake_post(url, data=None, timeout=10):
        assert url == "http://keycloak:8080/realms/contas/protocol/openid-connect/token"
        assert data["client_id"] == "contas-app"
        return FakeResponse({"access_token": fake_jwt})

    def fake_get(url, headers=None, timeout=10):
        assert (
            url == "http://keycloak:8080/realms/contas/protocol/openid-connect/userinfo"
        )
        assert headers["Authorization"] == f"Bearer {fake_jwt}"
        return FakeResponse(
            {
                "sub": "kc-uuid-999",
                "email": "cristiano@example.com",
                "name": "Cristiano Castro",
                "picture": "https://example.com/pic.png",
            }
        )

    import requests

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(requests, "get", fake_get)

    info_code = svc.exchange_code_for_user_info("auth-code-123")
    assert info_code.sub == "kc-uuid-999"
    assert info_code.email == "cristiano@example.com"
    assert info_code.username == "cristiano"
    assert "admin" in info_code.roles
    assert "manager" in info_code.roles

    info_pwd = svc.authenticate_with_password("cristiano", "pass")
    assert info_pwd.sub == "kc-uuid-999"
    assert info_pwd.name == "Cristiano Castro"

    # Simulate 401 Unauthorized on /userinfo due to internal vs external URL issuer mismatch
    def fake_get_401(url, headers=None, timeout=10):
        resp = FakeResponse({})
        resp.ok = False
        return resp

    monkeypatch.setattr(requests, "get", fake_get_401)
    info_fallback = svc.exchange_code_for_user_info("auth-code-456")
    assert info_fallback.sub == "kc-uuid-999"
    assert info_fallback.username == "cristiano"
    assert "admin" in info_fallback.roles


@pytest.mark.anyio
async def test_google_oauth_use_case():
    repo = InMemoryUserRepository()
    uc = GoogleOAuthUseCase(repo)

    # 1. New user (first user) -> approved admin
    res1 = await uc.execute(
        GoogleAuthInput(
            google_id="g1",
            email="admin@example.com",
            name="Admin Google",
            avatar_url="https://avatar.png",
        )
    )
    assert res1["email"] == "admin@example.com"
    assert res1["role"] == "admin"

    # 2. Existing user by google_id
    res2 = await uc.execute(
        GoogleAuthInput(
            google_id="g1",
            email="admin@example.com",
            name="Admin Google",
        )
    )
    assert res2["id"] == res1["id"]

    # 3. Existing user by email but different google_id -> links account
    u_local = User(
        name="Local User",
        email="local@example.com",
        username="localuser",
        is_active=True,
        is_approved=True,
    )
    await repo.create(u_local)
    res3 = await uc.execute(
        GoogleAuthInput(
            google_id="g2",
            email="local@example.com",
            name="Local User",
            avatar_url="https://new-avatar.png",
        )
    )
    assert res3["id"] == str(u_local.id)
    linked = await repo.get_by_id(u_local.id)
    assert linked.google_id == "g2"

    # 4. Inactive user -> InvalidCredentialsError
    u_inactive = User(
        name="Inactive",
        email="inactive@example.com",
        username="inactive",
        google_id="g_inact",
        is_active=False,
        is_approved=True,
    )
    await repo.create(u_inactive)
    inact_input = GoogleAuthInput(
        google_id="g_inact",
        email="inactive@example.com",
        name="Inactive",
    )
    with pytest.raises(InvalidCredentialsError):
        await uc.execute(inact_input)

    # 5. Pending user -> AccountPendingApprovalError
    u_pending = User(
        name="Pending",
        email="pending@example.com",
        username="pending",
        google_id="g_pend",
        is_active=True,
        is_approved=False,
    )
    await repo.create(u_pending)
    pend_input = GoogleAuthInput(
        google_id="g_pend",
        email="pending@example.com",
        name="Pending",
    )
    with pytest.raises(AccountPendingApprovalError):
        await uc.execute(pend_input)


@pytest.mark.anyio
async def test_approve_and_list_users():
    repo = InMemoryUserRepository()
    approve_uc = ApproveUserUseCase(repo)
    list_uc = ListUsersUseCase(repo)

    not_found_input = ApproveUserInput(user_id=str(uuid4()), approve=True)
    with pytest.raises(UserNotFoundError):
        await approve_uc.execute(not_found_input)

    u = User(name="Test", email="test@ex.com", username="testuser", is_approved=False)
    await repo.create(u)

    approved = await approve_uc.execute(
        ApproveUserInput(user_id=str(u.id), approve=True)
    )
    assert approved["is_approved"] is True

    listed = await list_uc.execute()
    assert len(listed) == 1
    assert listed[0]["username"] == "testuser"


@pytest.mark.anyio
async def test_password_use_cases_validation():
    repo = InMemoryUserRepository()
    change_uc = ChangePasswordUseCase(repo)
    admin_reset_uc = AdminResetPasswordUseCase(repo)

    change_not_found = ChangePasswordInput(
        user_id=str(uuid4()),
        current_password="old",
        new_password="newpassword123",
    )
    with pytest.raises(UserNotFoundError):
        await change_uc.execute(change_not_found)

    admin_not_found = AdminResetPasswordInput(
        target_user_id=str(uuid4()), new_password="newpassword123"
    )
    with pytest.raises(UserNotFoundError):
        await admin_reset_uc.execute(admin_not_found)

    u = User(name="User", email="u@ex.com", username="uuser", is_active=True)
    await repo.create(u)

    short_change = ChangePasswordInput.model_construct(
        user_id=str(u.id), current_password="old", new_password="123"
    )
    with pytest.raises(ValueError, match="mínimo 6 caracteres"):
        await change_uc.execute(short_change)

    short_admin = AdminResetPasswordInput.model_construct(
        target_user_id=str(u.id), new_password="123"
    )
    with pytest.raises(ValueError, match="mínimo 6 caracteres"):
        await admin_reset_uc.execute(short_admin)
