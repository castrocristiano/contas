import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pandas as pd
import streamlit as st

from contas.config import settings
from contas.models.account import AccountType
from contas.models.category import CategoryType
from contas.models.transaction import TransactionStatus, TransactionType
from contas.services.financial_chat import (
    PendingAction,
    chat_with_financial_assistant,
    execute_pending_action,
)
from contas.ui.services import UIService

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Configuração da Página
st.set_page_config(
    page_title="Contas — Gestão Financeira",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded",
)


def format_currency(value_str: str | float) -> str:
    val = float(value_str)
    return f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def run_app():
    import sys

    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", __file__]
    sys.exit(stcli.main())


def main():
    # -------------------------------------------------------------
    # INTERCEPTOR DE AUTENTICAÇÃO E SESSÃO PERSISTENTE
    # -------------------------------------------------------------
    from contas.security.session import (
        create_session_token,
        render_clear_cookie_script,
        render_set_cookie_script,
        verify_session_token,
    )
    from contas.ui.views.auth import render_auth_view

    current_user = st.session_state.get("user")
    if not current_user or not st.session_state.get("authenticated"):
        cookies = getattr(st.context, "cookies", {}) or {}
        raw_token = cookies.get(settings.session_cookie_name)
        if raw_token:
            user_id = verify_session_token(raw_token)
            if user_id:
                try:
                    user_data = UIService.get_user_by_id(user_id)
                    if (
                        user_data
                        and user_data.get("is_active")
                        and user_data.get("is_approved")
                    ):
                        st.session_state["user"] = user_data
                        st.session_state["authenticated"] = True
                        current_user = user_data
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Falha ao restaurar sessão pelo cookie: %s", exc)

    if not current_user or not st.session_state.get("authenticated"):
        render_auth_view()
        return

    # Garante que o cookie de sessão está gravado no navegador
    pending_token = st.session_state.pop("_set_session_token", None)
    if pending_token:
        render_set_cookie_script(pending_token)
    else:
        cookies = getattr(st.context, "cookies", {}) or {}
        if not cookies.get(settings.session_cookie_name) and current_user.get("id"):
            token = create_session_token(current_user["id"])
            render_set_cookie_script(token)

    current_user_id = UUID(current_user["id"])
    user_role = current_user.get("role", "user")

    # Sidebar com dados do usuário logado
    st.sidebar.markdown(f"### 👤 {current_user['name']}")
    role_badge = "👑 Administrador" if user_role == "admin" else "👤 Usuário"
    st.sidebar.caption(f"{role_badge} • @{current_user['username']}")
    if st.sidebar.button("🚪 Sair (Logout)", use_container_width=True):
        st.session_state.clear()
        render_clear_cookie_script()
        st.rerun()

    st.sidebar.divider()
    st.sidebar.title("💰 Contas")
    st.sidebar.caption("Gestão Financeira Residencial Inteligente")

    nav_options = [
        "📊 Dashboard & Extrato",
        "➕ Novo Lançamento",
        "🧾 Importar Fatura PDF",
        "💬 Assistente Financeiro",
        "🎯 Orçamentos & Metas",
        "⚙️ Configurações",
    ]
    if user_role == "admin":
        nav_options.append("👥 Gerenciamento de Usuários")

    menu = st.sidebar.radio(
        "Navegação",
        nav_options,
        index=0,
    )

    # -------------------------------------------------------------
    # 1. DASHBOARD & EXTRATO
    # -------------------------------------------------------------
    if menu == "📊 Dashboard & Extrato":
        st.title("📊 Visão Geral das Finanças")

        # Carregar Contas e Projeções Financeiras
        accounts_data = UIService.list_accounts(user_id=current_user_id)
        accounts = accounts_data.get("accounts", [])

        projections_data = UIService.get_dashboard_projections(user_id=current_user_id)
        proj_accounts = {
            a["account_id"]: a for a in projections_data.get("accounts", [])
        }
        total_curr_balance = float(
            projections_data.get("total_current_balance", "0.00")
        )
        total_proj_balance = float(
            projections_data.get("total_projected_balance", "0.00")
        )
        total_pending_exp = float(projections_data.get("total_pending_expense", "0.00"))

        # Alternador de Visão no Topo
        dashboard_view_mode = st.radio(
            "Modo de Visualização do Saldo",
            options=[
                "🟢 Saldo Atual (Realizado)",
                "🔮 Saldo Projetado (Abatendo pendências do mês)",
            ],
            horizontal=True,
            index=0,
        )
        is_projected = "Projetado" in dashboard_view_mode

        # Métricas no Topo
        col_total, col_proj, col_pend, col_acc_count = st.columns([1.5, 1.5, 1.5, 1])
        with col_total:
            st.metric(
                "Patrimônio Realizado",
                format_currency(total_curr_balance),
                help="Soma do saldo em conta que já considera todos os lançamentos quitados.",
            )
        with col_proj:
            delta_proj = total_proj_balance - total_curr_balance
            st.metric(
                "Patrimônio Projetado",
                format_currency(total_proj_balance),
                delta=f"{delta_proj:+.2f}".replace(".", ","),
                delta_color="normal",
                help="Saldo previsto após a quitação de todas as receitas e despesas pendentes do mês corrente.",
            )
        with col_pend:
            st.metric(
                "Despesas a Pagar (Mês)",
                format_currency(total_pending_exp),
                help="Total de despesas pendentes com vencimento até o fim do mês.",
            )
        with col_acc_count:
            st.metric("Contas Ativas", len(accounts))

        st.subheader("💳 Saldos por Conta")
        if accounts:
            cols = st.columns(min(len(accounts), 4))
            for i, acc in enumerate(accounts):
                p_info = proj_accounts.get(acc["id"], {})
                proj_val = float(p_info.get("projected_balance", acc["balance"]))
                curr_val = float(acc["balance"])
                is_negative = p_info.get("is_projected_negative", False)

                display_val = proj_val if is_projected else curr_val
                delta_str = (
                    f"Projetado: {format_currency(proj_val)}"
                    if not is_projected
                    else f"Atual: {format_currency(curr_val)}"
                )

                with cols[i % 4]:
                    card = st.container(border=True)
                    if is_projected and is_negative:
                        card.error(
                            f"⚠️ Atenção: Saldo projetado negativo ({format_currency(proj_val)})"
                        )
                    card.metric(
                        label=f"{acc['name']} ({acc['account_type'].upper()})",
                        value=format_currency(display_val),
                        delta=delta_str,
                        delta_color="off",
                    )
        else:
            st.info(
                "Nenhuma conta cadastrada. Cadastre uma conta no menu 'Novo Lançamento' ou 'Configurações'."
            )

        st.divider()

        # Seção de Extrato
        st.subheader("📜 Extrato de Movimentações")
        if accounts:
            acc_by_id = {a["id"]: a for a in accounts}
            (
                filter_col1,
                filter_col_type,
                filter_col_status,
                filter_col2,
                filter_col3,
            ) = st.columns([2, 1.3, 1.7, 1, 1])
            with filter_col1:
                selected_acc_id = st.selectbox(
                    "Conta",
                    options=list(acc_by_id.keys()),
                    format_func=lambda aid: (
                        f"{acc_by_id[aid]['name']} ({acc_by_id[aid]['account_type'].upper()})"
                    ),
                    index=0,
                )
                selected_acc = acc_by_id[selected_acc_id]

            with filter_col_type:
                tipo_data = st.selectbox(
                    "Filtrar por",
                    options=["Data Lançamento", "Data Vencimento"],
                    index=0,
                )
                date_type_val = (
                    "due_date" if tipo_data == "Data Vencimento" else "transaction_date"
                )

            with filter_col_status:
                status_options = [
                    "Todas",
                    "Apenas Pendentes (ocultar quitadas)",
                    "Apenas Quitadas",
                ]
                selected_status_label = st.selectbox(
                    "Status",
                    options=status_options,
                    index=0,
                )
                if selected_status_label == "Apenas Pendentes (ocultar quitadas)":
                    status_filter_val = "pending"
                    include_pending_val = True
                elif selected_status_label == "Apenas Quitadas":
                    status_filter_val = "cleared"
                    include_pending_val = False
                else:
                    status_filter_val = "all"
                    include_pending_val = True

            with filter_col2:
                today = datetime.now(UTC).date()
                start_date = st.date_input(
                    "Data Inicial", value=today - timedelta(days=30)
                )
            with filter_col3:
                end_date = st.date_input("Data Final", value=today + timedelta(days=60))

            if selected_acc:
                statement = UIService.get_statement(
                    account_id=UUID(selected_acc["id"]),
                    start_date=start_date.isoformat(),
                    end_date=end_date.isoformat(),
                    include_pending=include_pending_val,
                    status_filter=status_filter_val,
                    date_type=date_type_val,
                    user_id=current_user_id,
                )

                txs = statement.get("transactions", [])
                if txs:
                    summary = statement.get("summary", {})
                    sum_col1, sum_col2, sum_col3, sum_col4 = st.columns(4)
                    sum_col1.metric(
                        "Receitas", format_currency(summary.get("total_income", "0.00"))
                    )
                    sum_col2.metric(
                        "Despesas",
                        format_currency(summary.get("total_expense", "0.00")),
                    )
                    sum_col3.metric(
                        "Resultado Líquido", format_currency(summary.get("net", "0.00"))
                    )
                    sum_col4.metric("Qtd. Transações", summary.get("count", 0))

                    # Tabela interativa com ordenação e seleção
                    statement_state_key = f"statement_select_all_{selected_acc['id']}"
                    if statement_state_key not in st.session_state:
                        st.session_state[statement_state_key] = False

                    btn_c1, btn_c2, _ = st.columns([1, 1, 4])
                    with btn_c1:
                        if st.button(
                            "☑️ Selecionar Tudo",
                            key=f"btn_stmt_select_all_{selected_acc['id']}",
                        ):
                            st.session_state[statement_state_key] = True
                            st.rerun()
                    with btn_c2:
                        if st.button(
                            "⬜ Desmarcar Tudo",
                            key=f"btn_stmt_deselect_all_{selected_acc['id']}",
                        ):
                            st.session_state[statement_state_key] = False
                            st.rerun()

                    default_select = st.session_state[statement_state_key]
                    df_data = []
                    for t in txs:
                        inst_info = ""
                        if t.get("installment_number") and t.get("total_installments"):
                            inst_info = (
                                f"{t['installment_number']}/{t['total_installments']}"
                            )

                        df_data.append(
                            {
                                "Selecionar": default_select,
                                "ID": t["id"],
                                "Data": datetime.fromisoformat(
                                    t["transaction_date"]
                                ).date(),
                                "Vencimento": datetime.fromisoformat(
                                    t["due_date"]
                                ).date()
                                if t.get("due_date")
                                else datetime.fromisoformat(
                                    t["transaction_date"]
                                ).date(),
                                "Descrição": t["description"],
                                "Categoria": t.get("category") or "—",
                                "Tipo": t["transaction_type"].upper(),
                                "Status": "Liquidado"
                                if t["status"] == "cleared"
                                else "Pendente",
                                "Parcela": inst_info or "À vista",
                                "Valor (R$)": float(t["amount"]),
                                "_raw": t,
                            }
                        )

                    edited_stmt_df = st.data_editor(
                        pd.DataFrame(df_data).drop(columns=["_raw"]),
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Selecionar": st.column_config.CheckboxColumn(
                                "Selecionar", default=default_select
                            ),
                            "ID": st.column_config.TextColumn("ID", disabled=True),
                            "Data": st.column_config.DateColumn(
                                "Data Lançamento", format="DD/MM/YYYY", disabled=True
                            ),
                            "Vencimento": st.column_config.DateColumn(
                                "Vencimento", format="DD/MM/YYYY", disabled=True
                            ),
                            "Descrição": st.column_config.TextColumn(
                                "Descrição", disabled=True
                            ),
                            "Categoria": st.column_config.TextColumn(
                                "Categoria", disabled=True
                            ),
                            "Tipo": st.column_config.TextColumn("Tipo", disabled=True),
                            "Status": st.column_config.TextColumn(
                                "Status", disabled=True
                            ),
                            "Parcela": st.column_config.TextColumn(
                                "Parcela", disabled=True
                            ),
                            "Valor (R$)": st.column_config.NumberColumn(
                                "Valor (R$)", format="R$ %.2f", disabled=True
                            ),
                        },
                        disabled=[
                            "ID",
                            "Data",
                            "Vencimento",
                            "Descrição",
                            "Categoria",
                            "Tipo",
                            "Status",
                            "Parcela",
                            "Valor (R$)",
                        ],
                        key=f"editor_statement_{selected_acc['id']}",
                    )

                    selected_tx_rows = edited_stmt_df[edited_stmt_df["Selecionar"]]
                    sel_tx_count = len(selected_tx_rows)

                    # Ações de Gerenciamento: Liquidar, Reverter para Pendente e Excluir
                    with st.expander(
                        "✅ Liquidar Lançamentos (Marcar como Pago/Liquidado)",
                        expanded=False,
                    ):
                        st.caption(
                            "Marque como liquidada uma ou mais transações pendentes selecionadas na tabela acima, "
                            "ou selecione uma avulsa abaixo. Ao liquidar, o valor é debitado/creditado no saldo da conta."
                        )

                        pending_selected_rows = selected_tx_rows[
                            selected_tx_rows["Status"] == "Pendente"
                        ]
                        pending_sel_count = len(pending_selected_rows)

                        if pending_sel_count > 0:
                            st.info(
                                f"📌 Há **{pending_sel_count}** transação(ões) **pendente(s)** selecionada(s) na tabela."
                            )
                            col_clear_batch, _ = st.columns([1, 3])
                            with col_clear_batch:
                                if st.button(
                                    f"✅ Liquidar {pending_sel_count} Lançamento(s) Selecionado(s)",
                                    type="primary",
                                    key=f"btn_clear_selected_tx_{selected_acc['id']}",
                                ):
                                    clear_success = 0
                                    clear_errors = []
                                    with st.spinner(
                                        f"Liquidando {pending_sel_count} transações..."
                                    ):
                                        for _, row in pending_selected_rows.iterrows():
                                            tx_id = UUID(row["ID"])
                                            res = UIService.clear_transaction(
                                                transaction_id=tx_id,
                                                user_id=current_user_id,
                                            )
                                            if "error" in res:
                                                clear_errors.append(
                                                    f"{row['Descrição']}: {res['error']['message']}"
                                                )
                                            else:
                                                clear_success += 1
                                    if clear_success > 0:
                                        st.success(
                                            f"🎉 {clear_success} lançamento(s) liquidado(s) com sucesso! O saldo da conta foi atualizado."
                                        )
                                    if clear_errors:
                                        st.error(
                                            "Erros ao liquidar:\n"
                                            + "\n".join(clear_errors)
                                        )
                                    st.session_state[statement_state_key] = False
                                    st.rerun()
                            st.divider()

                        pending_txs = [t for t in txs if t["status"] != "cleared"]
                        if pending_txs:
                            pending_options = {
                                f"{datetime.fromisoformat(t['transaction_date']).strftime('%d/%m/%Y')} - {t['description']} ({format_currency(t['amount'])}) [{t['id'][:8]}]": t
                                for t in pending_txs
                            }
                            selected_pending_label = st.selectbox(
                                "Ou escolha uma transação pendente avulsa:",
                                options=list(pending_options.keys()),
                                key=f"select_tx_clear_{selected_acc['id']}",
                            )
                            if selected_pending_label:
                                chosen_clear_tx = pending_options[
                                    selected_pending_label
                                ]
                                col_clr_btn, _ = st.columns([1, 4])
                                with col_clr_btn:
                                    if st.button(
                                        "Confirmar Liquidação Avulsa",
                                        type="primary",
                                        key=f"btn_confirm_clear_tx_{selected_acc['id']}",
                                    ):
                                        clr_res = UIService.clear_transaction(
                                            transaction_id=UUID(chosen_clear_tx["id"]),
                                            user_id=current_user_id,
                                        )
                                        if "error" in clr_res:
                                            st.error(
                                                f"Erro ao liquidar: {clr_res['error']['message']}"
                                            )
                                        else:
                                            st.success(
                                                clr_res.get(
                                                    "message",
                                                    "Transação liquidada com sucesso!",
                                                )
                                            )
                                            st.session_state[statement_state_key] = (
                                                False
                                            )
                                            st.rerun()
                        else:
                            st.info(
                                "Não há transações pendentes nesta conta no período filtrado."
                            )

                    with st.expander(
                        "⏳ Reverter para Pendente (Desfazer Liquidação)",
                        expanded=False,
                    ):
                        st.caption(
                            "Reverta para o status pendente uma ou mais transações já liquidadas selecionadas na tabela acima, "
                            "ou selecione uma avulsa abaixo. Ao reverter para pendente, o valor que havia sido debitado/creditado no saldo da conta é estornado automaticamente."
                        )

                        cleared_selected_rows = selected_tx_rows[
                            selected_tx_rows["Status"] == "Liquidado"
                        ]
                        cleared_sel_count = len(cleared_selected_rows)

                        if cleared_sel_count > 0:
                            st.info(
                                f"📌 Há **{cleared_sel_count}** transação(ões) **liquidada(s)** selecionada(s) na tabela."
                            )
                            col_revert_batch, _ = st.columns([1, 3])
                            with col_revert_batch:
                                if st.button(
                                    f"⏳ Reverter {cleared_sel_count} Lançamento(s) para Pendente",
                                    type="primary",
                                    key=f"btn_revert_selected_tx_{selected_acc['id']}",
                                ):
                                    revert_success = 0
                                    revert_errors = []
                                    with st.spinner(
                                        f"Revertendo {cleared_sel_count} transações para pendente..."
                                    ):
                                        for _, row in cleared_selected_rows.iterrows():
                                            tx_id = UUID(row["ID"])
                                            res = (
                                                UIService.revert_transaction_to_pending(
                                                    transaction_id=tx_id,
                                                    user_id=current_user_id,
                                                )
                                            )
                                            if "error" in res:
                                                revert_errors.append(
                                                    f"{row['Descrição']}: {res['error']['message']}"
                                                )
                                            else:
                                                revert_success += 1
                                    if revert_success > 0:
                                        st.success(
                                            f"🎉 {revert_success} lançamento(s) revertido(s) para pendente com sucesso! O saldo da conta foi restaurado."
                                        )
                                    if revert_errors:
                                        st.error(
                                            "Erros ao reverter para pendente:\n"
                                            + "\n".join(revert_errors)
                                        )
                                    st.session_state[statement_state_key] = False
                                    st.rerun()
                            st.divider()

                        cleared_txs = [t for t in txs if t["status"] == "cleared"]
                        if cleared_txs:
                            cleared_options = {
                                f"{datetime.fromisoformat(t['transaction_date']).strftime('%d/%m/%Y')} - {t['description']} ({format_currency(t['amount'])}) [{t['id'][:8]}]": t
                                for t in cleared_txs
                            }
                            selected_cleared_label = st.selectbox(
                                "Ou escolha uma transação liquidada avulsa para reverter:",
                                options=list(cleared_options.keys()),
                                key=f"select_tx_revert_{selected_acc['id']}",
                            )
                            if selected_cleared_label:
                                chosen_revert_tx = cleared_options[
                                    selected_cleared_label
                                ]
                                col_rev_btn, _ = st.columns([1, 4])
                                with col_rev_btn:
                                    if st.button(
                                        "Confirmar Reversão para Pendente",
                                        type="primary",
                                        key=f"btn_confirm_revert_tx_{selected_acc['id']}",
                                    ):
                                        rev_res = (
                                            UIService.revert_transaction_to_pending(
                                                transaction_id=UUID(
                                                    chosen_revert_tx["id"]
                                                ),
                                                user_id=current_user_id,
                                            )
                                        )
                                        if "error" in rev_res:
                                            st.error(
                                                f"Erro ao reverter: {rev_res['error']['message']}"
                                            )
                                        else:
                                            st.success(
                                                rev_res.get(
                                                    "message",
                                                    "Transação revertida para pendente com sucesso!",
                                                )
                                            )
                                            st.session_state[statement_state_key] = (
                                                False
                                            )
                                            st.rerun()
                        else:
                            st.info(
                                "Não há transações liquidadas nesta conta no período filtrado."
                            )

                    with st.expander("🗑️ Excluir Lançamentos"):
                        st.caption(
                            "Exclua uma ou mais transações selecionadas na tabela acima, ou escolha uma transação avulsa abaixo. Se a transação for liquidada, o saldo será estornado automaticamente."
                        )

                        if sel_tx_count > 0:
                            st.info(
                                f"📌 Há **{sel_tx_count}** transação(ões) selecionada(s) na tabela."
                            )
                            col_del_batch, _ = st.columns([1, 3])
                            with col_del_batch:
                                if st.button(
                                    f"🗑️ Excluir {sel_tx_count} Lançamento(s) Selecionado(s)",
                                    type="primary",
                                    key=f"btn_delete_selected_tx_{selected_acc['id']}",
                                ):
                                    batch_success = 0
                                    batch_errors = []
                                    with st.spinner(
                                        f"Excluindo {sel_tx_count} transações..."
                                    ):
                                        for _, row in selected_tx_rows.iterrows():
                                            tx_id = UUID(row["ID"])
                                            res = UIService.delete_transaction(
                                                transaction_id=tx_id,
                                                delete_all_installments=False,
                                                user_id=current_user_id,
                                            )
                                            if "error" in res:
                                                batch_errors.append(
                                                    f"{row['Descrição']}: {res['error']['message']}"
                                                )
                                            else:
                                                batch_success += 1
                                    if batch_success > 0:
                                        st.success(
                                            f"{batch_success} lançamento(s) excluído(s) com sucesso!"
                                        )
                                    if batch_errors:
                                        st.error(
                                            "Erros ao excluir:\n"
                                            + "\n".join(batch_errors)
                                        )
                                    st.session_state[statement_state_key] = False
                                    st.rerun()
                            st.divider()

                        tx_options = {
                            f"{datetime.fromisoformat(t['transaction_date']).strftime('%d/%m/%Y')} - {t['description']} ({format_currency(t['amount'])}) [{t['id'][:8]}]": t
                            for t in txs
                        }
                        selected_label = st.selectbox(
                            "Ou escolha uma transação avulsa:",
                            options=list(tx_options.keys()),
                            key="select_tx_delete",
                        )

                        if selected_label:
                            chosen_tx = tx_options[selected_label]
                            is_inst = bool(chosen_tx.get("installment_id"))

                            delete_all = False
                            if is_inst:
                                st.info(
                                    f"Esta transação faz parte de uma compra parcelada ({chosen_tx.get('installment_number')}/{chosen_tx.get('total_installments')})."
                                )
                                delete_all = st.checkbox(
                                    "Excluir TODAS as parcelas desta compra parcelada",
                                    value=False,
                                    help="Se marcado, remove todas as parcelas do plano e estorna as que já foram liquidadas.",
                                )

                            col_del_btn, _ = st.columns([1, 4])
                            with col_del_btn:
                                if st.button(
                                    "Confirmar Exclusão Avulsa",
                                    type="primary",
                                    key="btn_confirm_delete_tx",
                                ):
                                    del_res = UIService.delete_transaction(
                                        transaction_id=UUID(chosen_tx["id"]),
                                        delete_all_installments=delete_all,
                                        user_id=current_user_id,
                                    )
                                    if "error" in del_res:
                                        st.error(
                                            f"Erro ao excluir: {del_res['error']['message']}"
                                        )
                                    else:
                                        st.success(
                                            del_res.get(
                                                "message",
                                                "Transação excluída com sucesso!",
                                            )
                                        )
                                        st.rerun()
                else:
                    st.info("Nenhuma transação encontrada no período selecionado.")

    # -------------------------------------------------------------
    # 2. NOVO LANÇAMENTO
    # -------------------------------------------------------------
    elif menu == "➕ Novo Lançamento":
        st.title("➕ Registrar Transação")

        accounts_data = UIService.list_accounts(user_id=current_user_id)
        accounts = accounts_data.get("accounts", [])

        if not accounts:
            st.warning("Cadastre uma conta antes de realizar lançamentos.")
        else:
            acc_by_id = {a["id"]: a for a in accounts}
            categories_data = UIService.list_categories(user_id=current_user_id)
            categories = categories_data.get("categories", [])

            # Seleções fora do form para permitir lógica condicional
            pre_col1, pre_col2 = st.columns(2)
            with pre_col1:
                tipo = st.selectbox(
                    "Tipo de Transação", ["Despesa", "Receita", "Transferência"]
                )
            with pre_col2:
                conta_origem_id = st.selectbox(
                    "Conta de Origem",
                    options=list(acc_by_id.keys()),
                    format_func=lambda aid: (
                        f"{acc_by_id[aid]['name']} ({acc_by_id[aid]['account_type'].upper()})"
                    ),
                )

            selected_account = acc_by_id.get(conta_origem_id)
            is_credit_card = (
                selected_account is not None
                and selected_account.get("account_type") == "credit_card"
            )

            with st.form("form_transaction"):
                col1, col2 = st.columns(2)
                with col1:
                    valor = st.text_input("Valor (R$)", placeholder="ex: 150.00")
                    descricao = st.text_input(
                        "Descrição", placeholder="ex: Almoço de domingo"
                    )

                with col2:
                    data_tx = st.date_input(
                        "Data do Lançamento", value=datetime.now(UTC).date()
                    )
                    if is_credit_card:
                        data_venc = st.date_input(
                            "📅 Data de Vencimento da Fatura",
                            value=data_tx,
                            help="Data de vencimento da fatura do cartão de crédito.",
                        )
                    else:
                        data_venc = st.date_input(
                            "Data de Vencimento",
                            value=data_tx,
                            help="Data de vencimento do pagamento (opcional para contas comuns).",
                        )

                conta_dest_id = None
                if tipo == "Transferência":
                    dest_options = [aid for aid in acc_by_id if aid != conta_origem_id]
                    if dest_options:
                        conta_dest_id = st.selectbox(
                            "Conta de Destino",
                            options=dest_options,
                            format_func=lambda aid: (
                                f"{acc_by_id[aid]['name']} ({acc_by_id[aid]['account_type'].upper()})"
                            ),
                        )

                categoria = None
                if tipo != "Transferência" and categories:
                    filtered_cats = [
                        c
                        for c in categories
                        if (tipo == "Despesa" and c["category_type"] == "expense")
                        or (tipo == "Receita" and c["category_type"] == "income")
                    ]
                    categoria = st.selectbox(
                        "Categoria",
                        options=[c["name"] for c in filtered_cats],
                    )

                # Opção de Parcelamento (apenas para despesa)
                is_parcelada = False
                qtd_parcelas = 1
                if tipo == "Despesa":
                    st.subheader("💳 Opção de Parcelamento")
                    is_parcelada = st.checkbox("Esta despesa é parcelada?")
                    if is_parcelada:
                        qtd_parcelas = st.number_input(
                            "Número de Parcelas",
                            min_value=2,
                            max_value=72,
                            value=3,
                            step=1,
                        )
                        st.caption(
                            "A primeira parcela será debitada na data selecionada; as parcelas restantes serão agendadas mensalmente com status pendente."
                        )

                submitted = st.form_submit_button(
                    "Confirmar Lançamento", type="primary"
                )
                if submitted:
                    try:
                        acc_source = acc_by_id[conta_origem_id]
                        acc_dest = (
                            acc_by_id.get(conta_dest_id) if conta_dest_id else None
                        )
                        cat_obj = next(
                            (c for c in categories if c["name"] == categoria), None
                        )

                        tipo_map = {
                            "Despesa": TransactionType.EXPENSE,
                            "Receita": TransactionType.INCOME,
                            "Transferência": TransactionType.TRANSFER,
                        }

                        res = UIService.record_transaction(
                            amount=valor,
                            transaction_type=tipo_map[tipo],
                            source_account_id=UUID(acc_source["id"]),
                            destination_account_id=UUID(acc_dest["id"])
                            if acc_dest
                            else None,
                            category_id=UUID(cat_obj["id"]) if cat_obj else None,
                            description=descricao,
                            transaction_date=f"{data_tx.isoformat()}T12:00:00Z",
                            due_date=f"{data_venc.isoformat()}T12:00:00Z",
                            total_installments=qtd_parcelas if is_parcelada else None,
                            total_amount=valor if is_parcelada else None,
                            user_id=current_user_id,
                        )

                        if "error" in res:
                            st.error(f"Erro ao registrar: {res['error']['message']}")
                        else:
                            st.success("Transação registrada com sucesso!")
                            st.rerun()
                    except (ValueError, KeyError, TypeError) as exc:
                        st.error(f"Erro de validação: {exc}")

    # -------------------------------------------------------------
    # 3. IMPORTAR FATURA PDF & CHAT INTERATIVO
    # -------------------------------------------------------------
    elif menu == "🧾 Importar Fatura PDF":
        from contas.services.invoice_parser import (
            check_pdf_encrypted,
            extract_installment_from_description,
            extract_text_from_pdf,
            parse_invoice_with_openai,
            refine_items_with_chat,
        )

        st.title("🧾 Importar Fatura de Cartão (PDF)")
        st.caption(
            "Carregue sua fatura em PDF, use o chat interativo para filtrar despesas com IA e importe os lançamentos com um clique."
        )

        accounts_data = UIService.list_accounts(user_id=current_user_id)
        accounts = accounts_data.get("accounts", [])
        categories_data = UIService.list_categories(
            category_type="expense", user_id=current_user_id
        )
        categories = categories_data.get("categories", [])
        category_names = [c["name"] for c in categories]

        if not accounts:
            st.warning("Cadastre uma conta antes de importar faturas.")
            st.stop()

        acc_by_id = {a["id"]: a for a in accounts}
        account_ids = list(acc_by_id.keys())

        if (
            "invoice_target_account_id" not in st.session_state
            or st.session_state["invoice_target_account_id"] not in acc_by_id
        ):
            default_cc = next(
                (a["id"] for a in accounts if a.get("account_type") == "credit_card"),
                account_ids[0],
            )
            st.session_state["invoice_target_account_id"] = default_cc

        def _sync_from_top_acc() -> None:
            sel = st.session_state.get("select_invoice_acc_top")
            if sel in acc_by_id:
                st.session_state["invoice_target_account_id"] = sel
                st.session_state["select_invoice_acc_bottom"] = sel

        def _sync_from_bottom_acc() -> None:
            sel = st.session_state.get("select_invoice_acc_bottom")
            if sel in acc_by_id:
                st.session_state["invoice_target_account_id"] = sel
                st.session_state["select_invoice_acc_top"] = sel

        st.session_state["select_invoice_acc_top"] = st.session_state[
            "invoice_target_account_id"
        ]

        col_cfg1, col_cfg2, col_cfg3 = st.columns([1.2, 1.2, 1.6])
        with col_cfg1:
            selected_acc_id = st.selectbox(
                "💳 Conta de Destino das Despesas",
                options=account_ids,
                format_func=lambda aid: (
                    f"{acc_by_id[aid]['name']} ({acc_by_id[aid]['account_type'].upper()})"
                ),
                key="select_invoice_acc_top",
                on_change=_sync_from_top_acc,
            )
            st.session_state["invoice_target_account_id"] = selected_acc_id
            chosen_account = acc_by_id[selected_acc_id]
        with col_cfg2:
            from contas.services.openai_models import (
                DEFAULT_MODEL,
                get_available_openai_models,
            )

            available_models = get_available_openai_models()
            default_idx = (
                available_models.index(DEFAULT_MODEL)
                if DEFAULT_MODEL in available_models
                else 0
            )

            model_col, btn_refresh_col = st.columns([5, 1])
            with model_col:
                selected_model = st.selectbox(
                    "🤖 Modelo de IA (OpenAI)",
                    options=available_models,
                    index=default_idx,
                    help="gpt-4o: Modelo emblemático multimodal da OpenAI (padrão)\ngpt-4o-mini: Mais rápido e econômico\no1: Modelo avançado de raciocínio",
                )
            with btn_refresh_col:
                st.write("")
                st.write("")
                if st.button(
                    "🔄",
                    help="Atualizar lista de modelos disponíveis na sua conta OpenAI",
                    key="btn_refresh_openai_models",
                ):
                    with st.spinner("Atualizando modelos da OpenAI..."):
                        get_available_openai_models(force_refresh=True)
                    st.toast(
                        "Lista de modelos OpenAI atualizada com sucesso!", icon="🔄"
                    )
                    st.rerun()
        with col_cfg3:
            pdf_file = st.file_uploader(
                "Selecione o arquivo PDF da fatura", type=["pdf"]
            )

        # Inicializa estado da sessão para os itens extraídos e histórico do chat
        if "invoice_items" not in st.session_state:
            st.session_state["invoice_items"] = []
        if "invoice_items_original" not in st.session_state:
            st.session_state["invoice_items_original"] = []
        if "chat_history" not in st.session_state:
            st.session_state["chat_history"] = []
        if "last_processed_file" not in st.session_state:
            st.session_state["last_processed_file"] = None

        pdf_password = None
        is_encrypted = False
        pdf_bytes = None

        if pdf_file is not None:
            pdf_bytes = pdf_file.read()
            pdf_file.seek(0)
            try:
                is_encrypted = check_pdf_encrypted(pdf_bytes)
            except Exception:  # noqa: BLE001
                is_encrypted = False

            if is_encrypted:
                st.info("🔒 Este arquivo PDF está protegido por senha.")
                pdf_password = st.text_input(
                    "Digite a senha para abrir a fatura (ex: primeiros dígitos do CPF, etc.)",
                    type="password",
                    key=f"pdf_pwd_{pdf_file.name}",
                )

        # Só processa se não for criptografado OU se a senha tiver sido preenchida
        can_process = pdf_file is not None and (not is_encrypted or bool(pdf_password))
        process_key = (
            f"{pdf_file.name}:{pdf_password}:{selected_model}" if pdf_file else None
        )

        if can_process and st.session_state["last_processed_file"] != process_key:
            with st.spinner(
                f"Lendo arquivo PDF e extraindo compras com OpenAI ({selected_model})..."
            ):
                try:
                    raw_text = extract_text_from_pdf(pdf_bytes, password=pdf_password)
                    parsed_container = parse_invoice_with_openai(
                        raw_text, categories=category_names, model=selected_model
                    )
                    items_dicts = [item.model_dump() for item in parsed_container.items]
                    st.session_state["invoice_items"] = items_dicts
                    st.session_state["invoice_items_original"] = [
                        dict(it) for it in items_dicts
                    ]
                    st.session_state["invoice_due_date"] = (
                        parsed_container.invoice_due_date
                    )
                    st.session_state["last_processed_file"] = process_key
                    st.session_state["chat_history"] = [
                        {
                            "role": "assistant",
                            "content": f"Encontrei **{len(items_dicts)} despesas** na fatura usando o modelo **{selected_model}**! Você pode me pedir para filtrar (ex: *'remova compras do iFood'* ou *'mantenha só gastos acima de R$ 50'*), marcar para importar, desfazer filtros (*'desfaça os filtros'*) ou tirar dúvidas.",
                        }
                    ]
                    st.success(
                        f"Fatura processada com sucesso via {selected_model}! {len(items_dicts)} despesas encontradas."
                    )
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Erro ao processar fatura: {exc}")

        items = st.session_state["invoice_items"]

        if items:
            total_invoice = sum(float(i["amount"]) for i in items)
            m1, m2 = st.columns(2)
            m1.metric("Total da Fatura (Itens Atuais)", format_currency(total_invoice))
            m2.metric("Quantidade de Despesas", len(items))

            st.divider()

            # Seção de Chat Interativo
            st.subheader("💬 Chat Interativo de Refinamento e Filtro")
            st.caption(
                f"Converse com a IA ({selected_model}) para ajustar a lista antes de efetivar os lançamentos."
            )

            for msg in st.session_state["chat_history"]:
                with st.chat_message(msg["role"]):
                    st.write(msg["content"])

            user_query = st.chat_input(
                "Ex: Desconsidere gastos de farmácia, desfaça os filtros, ou selecione apenas mercado..."
            )
            if user_query:
                st.session_state["chat_history"].append(
                    {"role": "user", "content": user_query}
                )
                with st.spinner(f"Processando solicitação com {selected_model}..."):
                    try:
                        updated_items, reply = refine_items_with_chat(
                            current_items=st.session_state["invoice_items"],
                            user_message=user_query,
                            categories=category_names,
                            original_items=st.session_state.get(
                                "invoice_items_original", []
                            ),
                            model=selected_model,
                        )
                        st.session_state["invoice_items"] = updated_items
                        st.session_state["chat_history"].append(
                            {"role": "assistant", "content": reply}
                        )
                        st.session_state.pop("editor_invoice_items", None)
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Erro no chat: {exc}")

            st.divider()

            # Tabela e Seleção Final para Importação
            st.subheader("📋 Lançamentos a Importar")
            st.caption(
                "Confira os lançamentos abaixo. Marque ou desmarque os que deseja cadastrar no sistema."
            )

            # Opções de importação e parcelas futuras
            # Tentar sugerir a data de vencimento extraída da fatura
            extracted_due = st.session_state.get("invoice_due_date")
            initial_due_date = datetime.now(UTC).date()
            if extracted_due:
                try:
                    initial_due_date = date.fromisoformat(str(extracted_due)[:10])
                except (ValueError, TypeError):
                    logger.debug(
                        "Could not parse extracted invoice due date: %s", extracted_due
                    )

            col_due, col_opt1, col_opt2, col_opt3 = st.columns([1.5, 1.8, 1.8, 1.8])
            with col_due:
                invoice_due_date_val = st.date_input(
                    "📅 Vencimento da Fatura (Cartão)",
                    value=initial_due_date,
                    format="DD/MM/YYYY",
                    help="Data em que esta fatura vence e deve ser paga.",
                )
            with col_opt1:
                import_as_pending = st.checkbox(
                    "⏳ Lançar como 'Pendente' (não liquidada)",
                    value=True,
                    help="Recomendado para faturas de cartão de crédito. As despesas são salvas como pendentes e só são liquidadas quando você pagar a fatura.",
                )
            with col_opt2:
                include_future_txs = st.checkbox(
                    "📅 Listar lançamentos de faturas futuras",
                    value=True,
                    help="Exibe despesas e parcelas listadas para próximas faturas no PDF.",
                )
            with col_opt3:
                project_future_installments = st.checkbox(
                    "🔮 Projetar parcelas futuras restantes como pendentes",
                    value=False,
                    help="Se uma compra for parcela 2/10, lança automaticamente as parcelas 3 a 10 como despesas pendentes nos meses seguintes.",
                )

            # Controles de seleção mestre
            invoice_select_key = "invoice_select_all"
            if invoice_select_key not in st.session_state:
                st.session_state[invoice_select_key] = True

            inv_col1, inv_col2, inv_col3, _ = st.columns([1.2, 1.2, 2, 2])
            with inv_col1:
                if st.button("☑️ Selecionar Tudo", key="btn_invoice_select_all"):
                    st.session_state[invoice_select_key] = True
                    for item in items:
                        item["selected_for_import"] = True
                    st.session_state.pop("editor_invoice_items", None)
                    st.rerun()
            with inv_col2:
                if st.button("⬜ Desmarcar Tudo", key="btn_invoice_deselect_all"):
                    st.session_state[invoice_select_key] = False
                    for item in items:
                        item["selected_for_import"] = False
                    st.session_state.pop("editor_invoice_items", None)
                    st.rerun()
            with inv_col3:
                if st.button(
                    "🎯 Apenas Fatura Atual (Sem Futuras)",
                    key="btn_invoice_select_current_only",
                ):
                    st.session_state[invoice_select_key] = True
                    for item in items:
                        item["selected_for_import"] = not bool(
                            item.get("is_future", False)
                        )
                    st.session_state.pop("editor_invoice_items", None)
                    st.rerun()

            from contas.utils.installments import add_months

            default_inv_select = st.session_state[invoice_select_key]
            df_import = []
            for idx, item in enumerate(items):
                try:
                    item_amount = float(item.get("amount", 0))
                except (ValueError, TypeError):
                    item_amount = 0.0

                if item_amount <= 0:
                    continue

                is_fut = bool(item.get("is_future", False))
                if not include_future_txs and is_fut:
                    continue

                inst_text = "À vista"
                cur_inst = item.get("installment_current")
                tot_inst = item.get("installment_total")
                if not cur_inst or not tot_inst:
                    auto_cur, auto_tot = extract_installment_from_description(
                        str(item.get("description", ""))
                    )
                    if auto_cur and auto_tot:
                        cur_inst = auto_cur
                        tot_inst = auto_tot
                        item["installment_current"] = auto_cur
                        item["installment_total"] = auto_tot

                if cur_inst and tot_inst:
                    inst_text = f"{cur_inst}/{tot_inst}"

                raw_date = str(item.get("date", ""))[:10]
                try:
                    parsed_date = date.fromisoformat(raw_date)
                except ValueError:
                    parsed_date = datetime.now(UTC).date()

                # Se for lançamento futuro de parcela ou próxima fatura, calcula o vencimento futuro
                item_due_date = invoice_due_date_val
                if is_fut:
                    # Se tiver número de parcela futura, adiciona 1 mês
                    base_due_dt = datetime(
                        invoice_due_date_val.year,
                        invoice_due_date_val.month,
                        invoice_due_date_val.day,
                        tzinfo=UTC,
                    )
                    item_due_date = add_months(base_due_dt, 1).date()

                is_selected = bool(item.get("selected_for_import", default_inv_select))
                df_import.append(
                    {
                        "Importar": is_selected,
                        "Data Compra": parsed_date,
                        "Vencimento": item_due_date,
                        "Descrição": item["description"],
                        "Valor": item_amount,
                        "Categoria": item.get("category_suggestion") or "Outros",
                        "Parcela": inst_text,
                        "Fatura Futura?": is_fut,
                        "_raw_item": item,
                    }
                )

            if not df_import:
                st.info("Nenhuma despesa para exibir com os filtros atuais.")
            else:
                display_df = pd.DataFrame(
                    [
                        {k: v for k, v in row.items() if k != "_raw_item"}
                        for row in df_import
                    ]
                )
                if not display_df.empty:
                    if "Data Compra" in display_df.columns:
                        display_df["Data Compra"] = pd.to_datetime(
                            display_df["Data Compra"]
                        )
                    if "Vencimento" in display_df.columns:
                        display_df["Vencimento"] = pd.to_datetime(
                            display_df["Vencimento"]
                        )

                edited_df = st.data_editor(
                    display_df,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "Importar": st.column_config.CheckboxColumn(
                            "Importar?", default=default_inv_select
                        ),
                        "Data Compra": st.column_config.DateColumn(
                            "Data da Compra", format="DD/MM/YYYY"
                        ),
                        "Vencimento": st.column_config.DateColumn(
                            "Vencimento Fatura", format="DD/MM/YYYY"
                        ),
                        "Descrição": st.column_config.TextColumn("Descrição"),
                        "Categoria": st.column_config.TextColumn("Categoria"),
                        "Parcela": st.column_config.TextColumn("Parcela"),
                        "Valor": st.column_config.NumberColumn(
                            "Valor (R$)", format="R$ %.2f"
                        ),
                        "Fatura Futura?": st.column_config.CheckboxColumn(
                            "Fatura Futura?",
                            help="Se marcado, será gravado com status 'pendente' sem descontar o saldo imediatamente.",
                        ),
                    },
                    key="editor_invoice_items",
                )

                selected_df = edited_df[edited_df["Importar"] == True]
                total_selected = (
                    float(selected_df["Valor"].sum()) if not selected_df.empty else 0.0
                )
                count_selected = len(selected_df)

                st.session_state["select_invoice_acc_bottom"] = st.session_state[
                    "invoice_target_account_id"
                ]
                col_dest_confirm, col_tot_info = st.columns([1.5, 2.5])
                with col_dest_confirm:
                    bottom_acc_id = st.selectbox(
                        "💳 Confirmar Conta de Destino para Importação",
                        options=account_ids,
                        format_func=lambda aid: (
                            f"{acc_by_id[aid]['name']} ({acc_by_id[aid]['account_type'].upper()})"
                        ),
                        key="select_invoice_acc_bottom",
                        on_change=_sync_from_bottom_acc,
                    )
                    st.session_state["invoice_target_account_id"] = bottom_acc_id
                    chosen_account = acc_by_id[bottom_acc_id]
                with col_tot_info:
                    st.info(
                        f"💰 **Total Selecionado para Importar:** {format_currency(total_selected)} ({count_selected} despesas selecionadas) → Conta: **{chosen_account['name']}**"
                    )

                if st.button(
                    f"🚀 Confirmar e Lançar Despesas Selecionadas na conta '{chosen_account['name']}'",
                    type="primary",
                ):
                    selected_indices = selected_df.index.tolist()
                    if not selected_indices:
                        st.warning("Nenhum lançamento selecionado para importação.")
                    else:
                        success_count = 0
                        projected_count = 0
                        errors = []

                        with st.spinner(
                            f"Importando {len(selected_indices)} despesas na conta {chosen_account['name']}..."
                        ):
                            for idx in selected_indices:
                                row = edited_df.iloc[idx]
                                orig_item = df_import[idx]["_raw_item"]
                                # Resolver ID da categoria se existir
                                cat_id = None
                                matched_cat = next(
                                    (
                                        c
                                        for c in categories
                                        if c["name"].lower()
                                        == str(row["Categoria"]).lower()
                                    ),
                                    None,
                                )
                                if matched_cat:
                                    cat_id = UUID(matched_cat["id"])

                                try:
                                    val_float = float(row["Valor"])
                                except (ValueError, TypeError):
                                    val_float = 0.0

                                if val_float <= 0:
                                    continue

                                val_str = f"{val_float:.2f}"
                                dt_col = row["Data Compra"]
                                if hasattr(dt_col, "strftime"):
                                    row_date_str = dt_col.strftime("%Y-%m-%d")
                                elif hasattr(dt_col, "isoformat"):
                                    row_date_str = dt_col.isoformat()[:10]
                                else:
                                    row_date_str = str(dt_col)[:10]

                                due_col = row["Vencimento"]
                                if hasattr(due_col, "strftime"):
                                    row_due_str = due_col.strftime("%Y-%m-%d")
                                elif hasattr(due_col, "isoformat"):
                                    row_due_str = due_col.isoformat()[:10]
                                else:
                                    row_due_str = str(due_col)[:10]

                                is_future_tx = bool(row["Fatura Futura?"])
                                status_to_save = (
                                    TransactionStatus.PENDING
                                    if (import_as_pending or is_future_tx)
                                    else TransactionStatus.CLEARED
                                )

                                cur_inst = orig_item.get("installment_current")
                                tot_inst = orig_item.get("installment_total")

                                # Verificar se a coluna Parcela foi editada pelo usuário (ex: '2/4')
                                parcela_str = str(row.get("Parcela", "")).strip()
                                if parcela_str and parcela_str.lower() != "à vista":
                                    p_cur, p_tot = extract_installment_from_description(
                                        parcela_str
                                    )
                                    if p_cur and p_tot:
                                        cur_inst, tot_inst = p_cur, p_tot

                                if not cur_inst or not tot_inst:
                                    d_cur, d_tot = extract_installment_from_description(
                                        str(row["Descrição"])
                                    )
                                    if d_cur and d_tot:
                                        cur_inst, tot_inst = d_cur, d_tot

                                res = UIService.record_transaction(
                                    amount=val_str,
                                    transaction_type=TransactionType.EXPENSE,
                                    source_account_id=UUID(chosen_account["id"]),
                                    category_id=cat_id,
                                    description=str(row["Descrição"]),
                                    transaction_date=f"{row_date_str}T12:00:00Z",
                                    due_date=f"{row_due_str}T12:00:00Z",
                                    status=status_to_save.value,
                                    total_installments=tot_inst,
                                    installment_number=cur_inst,
                                    user_id=current_user_id,
                                )
                                if "error" in res:
                                    errors.append(
                                        f"{row['Descrição']}: {res['error']['message']}"
                                    )
                                else:
                                    success_count += 1

                                # Projetar parcelas futuras restantes caso solicitado
                                if (
                                    project_future_installments
                                    and cur_inst
                                    and tot_inst
                                    and cur_inst < tot_inst
                                ):
                                    base_due_dt = datetime.fromisoformat(
                                        f"{row_due_str}T12:00:00+00:00"
                                    )
                                    for next_inst in range(cur_inst + 1, tot_inst + 1):
                                        offset = next_inst - cur_inst
                                        future_due_dt = add_months(base_due_dt, offset)
                                        future_due_str = future_due_dt.strftime(
                                            "%Y-%m-%dT12:00:00Z"
                                        )
                                        # Data de compra mantém a original ou futura
                                        sub_res = UIService.record_transaction(
                                            amount=val_str,
                                            transaction_type=TransactionType.EXPENSE,
                                            source_account_id=UUID(
                                                chosen_account["id"]
                                            ),
                                            category_id=cat_id,
                                            description=str(row["Descrição"]),
                                            transaction_date=f"{row_date_str}T12:00:00Z",
                                            due_date=future_due_str,
                                            status=TransactionStatus.PENDING.value,
                                            total_installments=tot_inst,
                                            installment_number=next_inst,
                                            user_id=current_user_id,
                                        )
                                        if "error" not in sub_res:
                                            projected_count += 1

                        if errors:
                            st.error("Alguns erros ocorreram:\n" + "\n".join(errors))
                        if success_count > 0:
                            msg = f"{success_count} despesas foram importadas com sucesso na conta {chosen_account['name']}!"
                            if projected_count > 0:
                                msg += f" ({projected_count} parcelas futuras restantes foram projetadas como pendentes)"
                            st.success(msg)
                            # Limpa estado da fatura
                            st.session_state["invoice_items"] = []
                            st.session_state["invoice_items_original"] = []
                            st.session_state["chat_history"] = []
                            st.session_state["last_processed_file"] = None
                            st.session_state[invoice_select_key] = True
                            st.rerun()
        else:
            st.info("Envie um arquivo PDF de fatura acima para iniciar.")

    # -------------------------------------------------------------
    # 4. ASSISTENTE FINANCEIRO (CHAT)
    # -------------------------------------------------------------
    elif menu == "💬 Assistente Financeiro":
        st.title("💬 Assistente Financeiro")
        st.caption(
            "Converse em linguagem natural sobre suas finanças. "
            "Pergunte saldos, extratos, orçamentos ou peça para registrar uma transação."
        )

        # Sidebar extras
        if st.sidebar.button("🗑️ Limpar Conversa", key="btn_clear_chat"):
            logger.info("Chat conversation cleared by user.")
            st.session_state["financial_chat_history"] = []
            st.session_state["financial_pending_action"] = None
            st.rerun()

        st.sidebar.divider()
        st.sidebar.subheader("⚙️ Configurações do Assistente")
        store_logs = st.sidebar.toggle(
            "Registrar chamadas no OpenAI Logs",
            value=settings.openai_store,
            help="Envia o parâmetro 'store: true' nas requisições da OpenAI para permitir visualização na aba 'Completions' em https://platform.openai.com/logs/completions.",
            key="toggle_openai_store",
        )
        settings.openai_store = store_logs
        if store_logs:
            st.sidebar.caption(
                "🟢 Registro ativo na aba [Completions](https://platform.openai.com/logs/completions) do OpenAI Logs."
            )
        else:
            st.sidebar.caption("⚪ Registro desativado.")

        # Session state initialisation
        if "financial_chat_history" not in st.session_state:
            st.session_state["financial_chat_history"] = []
        if "financial_pending_action" not in st.session_state:
            st.session_state["financial_pending_action"] = None

        chat_history: list[dict] = st.session_state["financial_chat_history"]
        pending: PendingAction | None = st.session_state["financial_pending_action"]

        # Toast notification queue
        if toast_msg := st.session_state.pop("financial_chat_toast", None):
            st.toast(toast_msg["message"], icon=toast_msg.get("icon", "✅"))

        # Render chat history
        for msg in chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        # Confirmation block for pending write actions
        if pending is not None:
            with st.container(border=True):
                st.warning("⚠️ **Confirme a ação abaixo antes de efetivar:**")
                st.markdown(pending.summary)
                col_ok, col_cancel, _ = st.columns([1, 1, 4])
                with col_ok:
                    if st.button(
                        "✅ Confirmar", type="primary", key="btn_confirm_pending"
                    ):
                        logger.info(
                            "User confirmed pending action: %s", pending.tool_name
                        )
                        with st.spinner("Processando operação..."):
                            result = execute_pending_action(pending)
                        if "error" in result:
                            err_desc = result["error"].get("message", result["error"])
                            logger.error(
                                "Execution failed for action %s: %s",
                                pending.tool_name,
                                result["error"],
                            )
                            st.session_state["financial_chat_toast"] = {
                                "message": f"Erro: {err_desc}",
                                "icon": "❌",
                            }
                            st.error(f"Erro ao processar: {err_desc}")
                        else:
                            success_msg = result.get(
                                "message", "Operação realizada com sucesso!"
                            )
                            logger.info(
                                "Execution succeeded for action %s: %s",
                                pending.tool_name,
                                success_msg,
                            )
                            st.session_state["financial_chat_toast"] = {
                                "message": success_msg,
                                "icon": "✅",
                            }
                            st.success(success_msg)
                            chat_history.append(
                                {
                                    "role": "assistant",
                                    "content": f"✅ {success_msg} Posso ajudar com mais alguma coisa?",
                                }
                            )
                        st.session_state["financial_pending_action"] = None
                        st.rerun()
                with col_cancel:
                    if st.button("❌ Cancelar", key="btn_cancel_pending"):
                        logger.info(
                            "User cancelled pending action: %s", pending.tool_name
                        )
                        st.session_state["financial_chat_toast"] = {
                            "message": "Operação cancelada pelo usuário.",
                            "icon": "⚠️",
                        }
                        chat_history.append(
                            {
                                "role": "assistant",
                                "content": "Operação cancelada. Nenhuma alteração foi realizada nas suas contas. Como mais posso ajudar?",
                            }
                        )
                        st.session_state["financial_pending_action"] = None
                        st.rerun()

        # Chat input
        user_input = st.chat_input(
            "Ex: Qual meu saldo total? / Lance R$ 80 de supermercado na Nubank / Como estão meus orçamentos?"
        )
        if user_input:
            logger.info("Chat user input received: %s", user_input)
            chat_history.append({"role": "user", "content": user_input})
            with st.chat_message("user"):
                st.markdown(user_input)

            with (
                st.chat_message("assistant"),
                st.spinner("Analisando suas finanças e preparando resposta..."),
            ):
                try:
                    reply, new_pending = chat_with_financial_assistant(
                        messages=chat_history,
                        user_id=current_user_id,
                    )
                    logger.info(
                        "Assistant reply generated (pending action: %s)",
                        bool(new_pending),
                    )
                    st.markdown(reply)
                    chat_history.append({"role": "assistant", "content": reply})
                    st.session_state["financial_pending_action"] = new_pending
                except Exception as exc:
                    logger.exception(
                        "Error while processing financial assistant message"
                    )
                    err_msg = f"Erro ao consultar o assistente: {exc}"
                    st.error(err_msg)
                    chat_history.append({"role": "assistant", "content": err_msg})

            st.session_state["financial_chat_history"] = chat_history
            if st.session_state["financial_pending_action"] is not None:
                st.rerun()

    # -------------------------------------------------------------
    # 5. ORÇAMENTOS & METAS
    # -------------------------------------------------------------
    elif menu == "🎯 Orçamentos & Metas":
        st.title("🎯 Acompanhamento Orçamentário")

        now = datetime.now(UTC)
        col_m, col_y = st.columns(2)
        with col_m:
            mes = st.selectbox(
                "Mês de Referência", list(range(1, 13)), index=now.month - 1
            )
        with col_y:
            ano = st.number_input("Ano", min_value=2020, max_value=2030, value=now.year)

        status_data = UIService.get_budget_status(
            month=mes, year=ano, user_id=current_user_id
        )
        summary = status_data.get("summary", {})
        budgets = status_data.get("budgets", [])

        # Resumo Orçamentário
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Total Previsto", format_currency(summary.get("total_budgeted", "0.00"))
        )
        c2.metric("Total Gasto", format_currency(summary.get("total_spent", "0.00")))
        c3.metric(
            "Saldo Restante", format_currency(summary.get("total_remaining", "0.00"))
        )
        c4.metric("% Consumido", f"{float(summary.get('overall_percentage', 0)):.1f}%")

        st.divider()

        st.subheader("📊 Metas por Categoria")
        if budgets:
            for b in budgets:
                with st.container(border=True):
                    col_cat, col_val = st.columns([3, 1])
                    with col_cat:
                        st.markdown(f"### {b['category_name']}")
                        pct = float(b["spent_percentage"])
                        prog = min(pct / 100.0, 1.0)
                        st.progress(prog)
                        if b["is_exceeded"]:
                            st.error(
                                f"⚠️ Limite estourado em {format_currency(abs(float(b['remaining_balance'])))} ({pct:.1f}% consumido)"
                            )
                        else:
                            st.caption(
                                f"{pct:.1f}% consumido — Restam {format_currency(b['remaining_balance'])}"
                            )
                    with col_val:
                        st.metric("Limite", format_currency(b["budget_amount"]))
                        st.metric("Gasto", format_currency(b["spent_amount"]))
        else:
            st.info("Nenhum orçamento cadastrado para este mês.")

        # Formulário para Definir/Atualizar Orçamento
        st.subheader("➕ Definir ou Atualizar Orçamento")
        categories_data = UIService.list_categories(
            category_type="expense", user_id=current_user_id
        )
        expense_cats = categories_data.get("categories", [])

        if expense_cats:
            with st.form("form_budget"):
                b_cat_name = st.selectbox(
                    "Categoria de Despesa", [c["name"] for c in expense_cats]
                )
                b_val = st.text_input("Limite Mensal (R$)", placeholder="ex: 600.00")
                if st.form_submit_button("Salvar Orçamento", type="primary"):
                    try:
                        cat_obj = next(
                            c for c in expense_cats if c["name"] == b_cat_name
                        )
                        res = UIService.set_budget(
                            category_id=UUID(cat_obj["id"]),
                            amount=b_val,
                            month=mes,
                            year=ano,
                            user_id=current_user_id,
                        )
                        if "error" in res:
                            st.error(f"Erro: {res['error']['message']}")
                        else:
                            st.success("Orçamento salvo com sucesso!")
                            st.rerun()
                    except (ValueError, KeyError, TypeError) as exc:
                        st.error(f"Erro: {exc}")

    # -------------------------------------------------------------
    # 4. CONFIGURAÇÕES
    # -------------------------------------------------------------
    elif menu == "⚙️ Configurações":
        st.title("⚙️ Gerenciamento de Contas e Categorias")

        col_new_acc, col_new_cat = st.columns(2)

        with col_new_acc, st.container(border=True):
            st.subheader("🏦 Cadastrar Nova Conta")
            with st.form("form_new_acc"):
                acc_name = st.text_input("Nome da Conta", placeholder="ex: Nubank")
                acc_type = st.selectbox(
                    "Tipo de Conta",
                    [
                        AccountType.CHECKING,
                        AccountType.SAVINGS,
                        AccountType.INVESTMENT,
                        AccountType.CASH,
                        AccountType.CREDIT_CARD,
                    ],
                    format_func=lambda x: {
                        AccountType.CHECKING: "Conta Corrente",
                        AccountType.SAVINGS: "Poupança",
                        AccountType.INVESTMENT: "Investimento",
                        AccountType.CASH: "Dinheiro / Carteira",
                        AccountType.CREDIT_CARD: "Cartão de Crédito",
                    }.get(x, x.value),
                )
                acc_init = st.text_input("Saldo Inicial (R$)", value="0.00")
                if st.form_submit_button("Criar Conta"):
                    res = UIService.create_account(
                        acc_name, acc_type, acc_init, user_id=current_user_id
                    )
                    if "error" in res:
                        st.error(f"Erro: {res['error']['message']}")
                    else:
                        st.success(f"Conta '{acc_name}' criada!")
                        st.rerun()

        with col_new_cat, st.container(border=True):
            st.subheader("🏷️ Cadastrar Nova Categoria")
            with st.form("form_new_cat"):
                cat_name = st.text_input("Nome da Categoria", placeholder="ex: Saúde")
                cat_type = st.selectbox(
                    "Tipo", [CategoryType.EXPENSE, CategoryType.INCOME]
                )
                if st.form_submit_button("Criar Categoria"):
                    res = UIService.create_category(
                        cat_name, cat_type, user_id=current_user_id
                    )
                    if "error" in res:
                        st.error(f"Erro: {res['error']['message']}")
                    else:
                        st.success(f"Categoria '{cat_name}' criada!")
                        st.rerun()

        st.divider()

        # Edição de Nome de Conta
        st.subheader("✏️ Editar Nome da Conta")
        accounts_data = UIService.list_accounts(
            include_inactive=True, user_id=current_user_id
        )
        all_accounts = accounts_data.get("accounts", [])

        if not all_accounts:
            st.info("Nenhuma conta cadastrada.")
        else:
            all_acc_by_id = {a["id"]: a for a in all_accounts}
            with st.container(border=True):
                col_sel_edit, col_name_edit, col_btn_edit = st.columns([2, 2, 1])
                with col_sel_edit:
                    selected_edit_acc_id = st.selectbox(
                        "Selecione a Conta",
                        list(all_acc_by_id.keys()),
                        format_func=lambda aid: (
                            f"{all_acc_by_id[aid]['name']} ({all_acc_by_id[aid]['account_type'].upper()})"
                        ),
                        key="select_acc_to_edit",
                    )
                target_acc = all_acc_by_id[selected_edit_acc_id]
                with col_name_edit:
                    new_acc_name = st.text_input(
                        "Novo Nome",
                        value=target_acc["name"],
                        key=f"input_edit_acc_name_{target_acc['id']}",
                    )
                with col_btn_edit:
                    st.write("")
                    st.write("")
                    if st.button(
                        "Salvar Nome", type="primary", key="btn_save_acc_name"
                    ):
                        if not new_acc_name or not new_acc_name.strip():
                            st.error("O nome da conta não pode ser vazio.")
                        elif new_acc_name.strip() == target_acc["name"]:
                            st.info("Nenhuma alteração no nome.")
                        else:
                            res = UIService.update_account(
                                account_id=UUID(target_acc["id"]),
                                name=new_acc_name.strip(),
                                user_id=current_user_id,
                            )
                            if "error" in res:
                                st.error(
                                    f"Erro: {res['error'].get('message', res['error'])}"
                                )
                            else:
                                st.success(
                                    f"Conta renomeada para '{new_acc_name.strip()}' com sucesso!"
                                )
                                st.rerun()

        st.divider()

        # Gerenciamento e Exclusão de Contas (Individual e em Lote)
        st.subheader("🗑️ Gerenciar e Excluir Contas (em Lote)")
        if not all_accounts:
            st.info("Nenhuma conta cadastrada.")
        else:
            with st.container(border=True):
                st.caption(
                    "Selecione uma ou mais contas abaixo para excluir ou desativar em lote. "
                    "Contas com movimentações serão desativadas (soft-delete), a menos que a opção em cascata seja marcada."
                )

                # Controles mestre de seleção
                accounts_select_key = "accounts_select_all"
                if accounts_select_key not in st.session_state:
                    st.session_state[accounts_select_key] = False

                acc_c1, acc_c2, _ = st.columns([1, 1, 4])
                with acc_c1:
                    if st.button("☑️ Selecionar Tudo", key="btn_accounts_select_all"):
                        st.session_state[accounts_select_key] = True
                        st.rerun()
                with acc_c2:
                    if st.button("⬜ Desmarcar Tudo", key="btn_accounts_deselect_all"):
                        st.session_state[accounts_select_key] = False
                        st.rerun()

                default_acc_select = st.session_state[accounts_select_key]

                # Prepare DataFrame for data_editor
                accounts_df = pd.DataFrame(
                    [
                        {
                            "Selecionar": default_acc_select,
                            "ID": a["id"],
                            "Nome": a["name"],
                            "Tipo": a["account_type"].upper(),
                            "Saldo": float(a["balance"]),
                            "Ativa": "Sim" if a.get("is_active", True) else "Não",
                        }
                        for a in all_accounts
                    ]
                )

                edited_df = st.data_editor(
                    accounts_df,
                    column_config={
                        "Selecionar": st.column_config.CheckboxColumn(
                            "Selecionar",
                            help="Marque as contas que deseja excluir",
                            default=default_acc_select,
                        ),
                        "ID": st.column_config.TextColumn("ID", disabled=True),
                        "Nome": st.column_config.TextColumn("Nome", disabled=True),
                        "Tipo": st.column_config.TextColumn("Tipo", disabled=True),
                        "Saldo": st.column_config.NumberColumn(
                            "Saldo (R$)", format="R$ %.2f", disabled=True
                        ),
                        "Ativa": st.column_config.TextColumn("Ativa", disabled=True),
                    },
                    disabled=["ID", "Nome", "Tipo", "Saldo", "Ativa"],
                    hide_index=True,
                    width="stretch",
                    key="editor_accounts_bulk_delete",
                )

                selected_rows = edited_df[edited_df["Selecionar"]]
                selected_count = len(selected_rows)

                col_opt, col_btn = st.columns([2, 1])
                with col_opt:
                    force_cascade = st.checkbox(
                        "⚠️ Excluir permanentemente do banco junto com todo o histórico (Cascade)",
                        value=False,
                        help="Se desmarcado e a conta tiver movimentações, ela será apenas desativada (soft-delete). Se marcado, apaga todas as transações associadas permanentemente.",
                        key="chk_force_cascade_bulk",
                    )

                with col_btn:
                    btn_label = (
                        f"🗑️ Excluir Selecionadas ({selected_count})"
                        if selected_count > 0
                        else "🗑️ Excluir Contas Selecionadas"
                    )
                    confirm_delete = st.button(
                        btn_label,
                        type="primary",
                        disabled=selected_count == 0,
                        key="btn_delete_accounts_bulk",
                    )

                if confirm_delete:
                    success_list = []
                    error_list = []

                    with st.spinner(f"Excluindo {selected_count} conta(s)..."):
                        for _, row in selected_rows.iterrows():
                            acc_id_str = row["ID"]
                            acc_name = row["Nome"]
                            res = UIService.delete_account(
                                account_id=UUID(acc_id_str),
                                force_cascade=force_cascade,
                                user_id=current_user_id,
                            )
                            if "error" in res:
                                error_list.append(
                                    f"**{acc_name}**: {res['error'].get('message', res['error'])}"
                                )
                            else:
                                success_list.append(acc_name)

                    if success_list:
                        st.success(
                            f"✅ {len(success_list)} conta(s) processada(s) com sucesso: {', '.join(success_list)}"
                        )
                    if error_list:
                        for err in error_list:
                            st.error(f"❌ {err}")

                    st.session_state[accounts_select_key] = False
                    st.rerun()

        st.divider()

        # Segurança & Troca de Senha
        st.subheader("🔒 Alterar Minha Senha")
        with st.container(border=True):
            st.caption(
                "Atualize sua senha de acesso. A nova senha deve ter no mínimo 6 caracteres."
            )
            with st.form("form_change_password"):
                col_p1, col_p2, col_p3 = st.columns(3)
                with col_p1:
                    pwd_current = st.text_input("Senha Atual", type="password")
                with col_p2:
                    pwd_new = st.text_input("Nova Senha", type="password")
                with col_p3:
                    pwd_new2 = st.text_input("Confirme a Nova Senha", type="password")

                btn_change_pwd = st.form_submit_button(
                    "Atualizar Senha", type="primary"
                )

            if btn_change_pwd:
                if not pwd_current.strip() or not pwd_new.strip():
                    st.error("Preencha a senha atual e a nova senha.")
                elif pwd_new != pwd_new2:
                    st.error("A confirmação da senha não confere.")
                elif len(pwd_new) < 6:
                    st.error("A nova senha deve ter no mínimo 6 caracteres.")
                else:
                    try:
                        UIService.change_password(
                            user_id=str(current_user_id),
                            current_password=pwd_current,
                            new_password=pwd_new,
                        )
                        st.success("✅ Senha alterada com sucesso!")
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"❌ Não foi possível alterar a senha: {exc}")

    # -------------------------------------------------------------
    # 7. GERENCIAMENTO DE USUÁRIOS (ADMIN)
    # -------------------------------------------------------------
    elif menu == "👥 Gerenciamento de Usuários":
        st.title("👥 Gerenciamento e Aprovação de Usuários")
        st.caption(
            "Apenas administradores podem aprovar o acesso de novos usuários ao sistema."
        )

        users = UIService.list_users()

        pending_users = [u for u in users if not u.get("is_approved")]
        approved_users = [u for u in users if u.get("is_approved")]

        # Seção de Cadastros Pendentes
        st.subheader(f"⏳ Cadastros Aguardando Aprovação ({len(pending_users)})")
        if not pending_users:
            st.success("Nenhum usuário aguardando aprovação no momento.")
        else:
            for pu in pending_users:
                with st.container(border=True):
                    col_info, col_actions = st.columns([3, 1.5])
                    with col_info:
                        st.markdown(f"**{pu['name']}** (@{pu['username']})")
                        st.caption(
                            f"E-mail: `{pu['email']}` • Provedor: `{pu['auth_provider']}` • Cadastro: {pu['created_at'][:10]}"
                        )
                    with col_actions:
                        col_btn1, col_btn2 = st.columns(2)
                        with col_btn1:
                            if st.button(
                                "✅ Aprovar",
                                key=f"btn_approve_{pu['id']}",
                                type="primary",
                            ):
                                res = UIService.approve_user(
                                    user_id=pu["id"], approve=True
                                )
                                st.success(f"Usuário '{pu['name']}' aprovado!")
                                st.rerun()
                        with col_btn2:
                            if st.button("❌ Rejeitar", key=f"btn_reject_{pu['id']}"):
                                res = UIService.approve_user(
                                    user_id=pu["id"], approve=False
                                )
                                st.info(f"Usuário '{pu['name']}' mantido bloqueado.")
                                st.rerun()

        st.divider()

        # Seção de Usuários Ativos / Aprovados
        st.subheader(f"✅ Usuários Aprovados ({len(approved_users)})")
        if approved_users:
            users_df = pd.DataFrame(
                [
                    {
                        "ID": u["id"],
                        "Nome": u["name"],
                        "Login": u["username"],
                        "E-mail": u["email"],
                        "Perfil": u.get("role", "user").upper(),
                        "Provedor": u.get("auth_provider", "local").upper(),
                        "Ativo": "Sim" if u.get("is_active") else "Não",
                    }
                    for u in approved_users
                ]
            )
            st.dataframe(users_df, use_container_width=True, hide_index=True)

        st.divider()

        # Redefinição de Senha de Usuário pelo Administrador
        st.subheader("🔑 Redefinir Senha de Usuário (Admin)")
        with st.container(border=True):
            user_options = {
                f"{u['name']} (@{u['username']} - {u['email']})": u["id"]
                for u in approved_users
            }
            if user_options:
                col_sel_u, col_new_p, col_btn_p = st.columns([2, 1.5, 1])
                with col_sel_u:
                    sel_user_label = st.selectbox(
                        "Selecione o Usuário",
                        list(user_options.keys()),
                        key="select_user_reset_pwd",
                    )
                with col_new_p:
                    admin_new_pwd = st.text_input(
                        "Nova Senha Provisória",
                        type="password",
                        key="input_admin_reset_pwd",
                    )
                with col_btn_p:
                    st.write("")
                    st.write("")
                    if st.button(
                        "Redefinir Senha", type="primary", key="btn_admin_reset_pwd"
                    ):
                        if len(admin_new_pwd) < 6:
                            st.error("A senha deve ter no mínimo 6 caracteres.")
                        else:
                            target_uid = user_options[sel_user_label]
                            try:
                                res = UIService.admin_reset_password(
                                    target_uid, admin_new_pwd
                                )
                                st.success(
                                    res.get("message", "Senha redefinida com sucesso!")
                                )
                            except Exception as exc:  # noqa: BLE001
                                st.error(f"Erro ao redefinir: {exc}")
            else:
                st.info("Nenhum usuário aprovado cadastrado.")


if __name__ == "__main__":
    main()
