import streamlit as st

from account_reconciliation_page import render as render_account_reconciliation
from dashboard_data import (
    load_amount_quality_summary,
    load_gold,
    load_reconciliation_exceptions,
)

st.set_page_config(
    page_title="Banking Transaction Lakehouse",
    page_icon="🏦",
    layout="wide",
)

st.markdown(
    """
    <style>
    .block-container {
        max-width: 1500px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }
    [data-testid="stMetric"] {
        background: linear-gradient(135deg, #211630, #2b1d3d);
        border: 1px solid rgba(55, 216, 242, 0.25);
        border-radius: 14px;
        padding: 16px 18px;
    }
    [data-testid="stMetricLabel"] {
        color: #c8bfd5;
    }
    h1, h2, h3 {
        letter-spacing: -0.02em;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def format_number(value, decimals=0):
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", " ").replace(".", ",")


gold = load_gold()
all_types = sorted(gold["transaction_type"].unique())
min_step = int(gold["step"].min())
max_step = int(gold["step"].max())

with st.sidebar:
    st.markdown("## 🏦 Banking Lakehouse")
    st.caption("PaySim · Analyse des transactions")
    st.divider()

    selected_types = st.multiselect(
        "Types de transaction",
        options=all_types,
        default=all_types,
        key="filter_transaction_types",
    )
    if min_step < max_step:
        selected_steps = st.slider(
            "Plage de steps",
            min_value=min_step,
            max_value=max_step,
            value=(min_step, max_step),
            key="filter_step_range",
        )
    else:  # a slider needs two different bounds (small test datasets have one step)
        st.caption(f"Un seul step dans les données : {min_step}.")

    st.caption(
        "Les filtres s’appliquent aux pages d’analyse. "
        "`step` est un compteur relatif, pas une date."
    )


def get_filtered_gold():
    selected_types = st.session_state.get(
        "filter_transaction_types", all_types
    )
    selected_steps = st.session_state.get(
        "filter_step_range", (min_step, max_step)
    )
    return gold[
        gold["transaction_type"].isin(selected_types)
        & gold["step"].between(selected_steps[0], selected_steps[1])
    ]


def page_overview():
    data = get_filtered_gold()
    st.title("Vue générale")
    st.caption("Vue synthétique des transactions conservées dans la couche Gold.")

    if data.empty:
        st.info("Aucune donnée ne correspond aux filtres sélectionnés.")
        return

    transactions = int(data["transaction_count"].sum())
    total_amount = float(data["total_transaction_amount"].sum())
    frauds = int(data["fraud_transaction_count"].sum())
    exceptions = int(data["balance_exception_count"].sum())
    fraud_rate = frauds / transactions * 100 if transactions else 0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Transactions", format_number(transactions))
    k2.metric("Montant total", format_number(total_amount, 2))
    k3.metric(
        "Fraudes étiquetées",
        format_number(frauds),
        f"{format_number(fraud_rate, 3)} %",
    )
    k4.metric("Écarts de solde", format_number(exceptions))

    st.info(
        "Les montants sont exprimés dans les unités du jeu PaySim. "
        "Les montants associés aux fraudes étiquetées ne représentent "
        "pas nécessairement des pertes financières."
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Volume des transactions par step")
        volume = (
            data.groupby("step", as_index=False)["transaction_count"]
            .sum()
            .sort_values("step")
            .set_index("step")
        )
        st.line_chart(volume)

    with right:
        st.subheader("Montant total par type")
        amounts = (
            data.groupby("transaction_type", as_index=False)[
                "total_transaction_amount"
            ]
            .sum()
            .sort_values("total_transaction_amount", ascending=False)
            .set_index("transaction_type")
        )
        st.bar_chart(amounts)

    st.subheader("Détail des indicateurs Gold")
    columns = [
        "step",
        "transaction_type",
        "transaction_count",
        "total_transaction_amount",
        "fraud_transaction_count",
        "flagged_transaction_count",
        "balance_exception_count",
        "zero_amount_count",
        "fraud_rate_pct",
    ]
    st.dataframe(
        data[columns].sort_values(["step", "transaction_type"]),
        hide_index=True,
        width="stretch",
    )

    st.download_button(
        "Télécharger les indicateurs filtrés (CSV)",
        data=data[columns].to_csv(index=False).encode("utf-8-sig"),
        file_name="gold_transaction_metrics.csv",
        mime="text/csv",
    )


def page_fraud():
    data = get_filtered_gold()
    st.title("Analyse des fraudes")
    st.caption(
        "Comparaison entre les transactions étiquetées fraude "
        "et celles signalées par le système source."
    )

    if data.empty:
        st.info("Aucune donnée ne correspond aux filtres sélectionnés.")
        return

    frauds = int(data["fraud_transaction_count"].sum())
    flagged = int(data["flagged_transaction_count"].sum())
    coverage = flagged / frauds * 100 if frauds else 0
    fraud_amount = float(data["fraud_labeled_amount"].sum())

    k1, k2, k3 = st.columns(3)
    k1.metric("Fraudes étiquetées", format_number(frauds))
    k2.metric("Transactions signalées", format_number(flagged))
    k3.metric("Part signalée parmi les fraudes", f"{coverage:.3f} %")

    st.warning(
        "Dans le jeu complet, le système source signale 16 transactions "
        "sur 8 213 étiquetées comme fraude. Ce résultat décrit PaySim "
        "et ne mesure pas les performances d’un modèle construit ici."
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Fraudes et alertes par type")
        by_type = (
            data.groupby("transaction_type", as_index=False)[
                ["fraud_transaction_count", "flagged_transaction_count"]
            ]
            .sum()
            .set_index("transaction_type")
        )
        by_type.columns = ["Fraudes étiquetées", "Signalées"]
        st.bar_chart(by_type)

    with right:
        st.subheader("Évolution par step")
        by_step = (
            data.groupby("step", as_index=False)[
                ["fraud_transaction_count", "flagged_transaction_count"]
            ]
            .sum()
            .sort_values("step")
            .set_index("step")
        )
        by_step.columns = ["Fraudes étiquetées", "Signalées"]
        st.line_chart(by_step)

    st.metric(
        "Montant associé aux fraudes étiquetées",
        format_number(fraud_amount, 2),
    )


def page_reconciliation():
    data = get_filtered_gold()
    exceptions = load_reconciliation_exceptions()

    selected_types = st.session_state.get(
        "filter_transaction_types", all_types
    )
    selected_steps = st.session_state.get(
        "filter_step_range", (min_step, max_step)
    )
    exceptions = exceptions[
        exceptions["transaction_type"].isin(selected_types)
        & exceptions["step"].between(selected_steps[0], selected_steps[1])
    ]

    st.title("Contrôle des soldes PaySim")
    st.caption(
        "Un écart de solde est un résultat du contrôle source ; "
        "il ne prouve pas à lui seul une fraude."
    )

    transaction_total = int(data["transaction_count"].sum()) if not data.empty else 0
    exception_count = len(exceptions)
    consistent_count = transaction_total - exception_count
    fraud_exceptions = int(exceptions["is_fraud"].sum()) if exception_count else 0
    flagged_exceptions = int(exceptions["is_flagged_fraud"].sum()) if exception_count else 0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Soldes conformes", format_number(consistent_count))
    k2.metric("Écarts de solde", format_number(exception_count))
    k3.metric("Écarts étiquetés fraude", format_number(fraud_exceptions))
    k4.metric("Écarts signalés", format_number(flagged_exceptions))

    if exceptions.empty:
        st.success("Aucun écart pour les filtres sélectionnés.")
        return

    left, right = st.columns(2)
    with left:
        st.subheader("Écarts par type")
        by_type = (
            exceptions.groupby("transaction_type", as_index=False)
            .size()
            .rename(columns={"size": "Nombre d’écarts"})
            .set_index("transaction_type")
        )
        st.bar_chart(by_type)

    with right:
        st.subheader("Écarts étiquetés fraude ou non")
        labels = {
            "Étiquetés fraude": fraud_exceptions,
            "Non étiquetés fraude": exception_count - fraud_exceptions,
        }
        st.bar_chart(labels)

    st.subheader("Détail des écarts")
    columns = [
        "step",
        "transaction_type",
        "origin_account_id",
        "destination_account_id",
        "amount",
        "origin_balance_before",
        "origin_balance_after",
        "expected_origin_balance_after",
        "origin_balance_variance",
        "is_fraud",
        "is_flagged_fraud",
    ]
    st.dataframe(
        exceptions[columns].rename(
            columns={
                "step": "step",
                "transaction_type": "type",
                "origin_account_id": "compte origine",
                "destination_account_id": "compte destination",
                "amount": "montant",
                "origin_balance_before": "solde origine avant",
                "origin_balance_after": "solde origine observé",
                "expected_origin_balance_after": "solde origine attendu",
                "origin_balance_variance": "écart signé",
                "is_fraud": "étiquetée fraude",
                "is_flagged_fraud": "signalée",
            }
        ),
        hide_index=True,
        width="stretch",
    )


def page_quality():
    data = get_filtered_gold()
    quality = load_amount_quality_summary()
    counts = dict(
        zip(quality["amount_quality_status"], quality["transaction_count"])
    )

    zero_count = int(counts.get("zero_amount", 0))
    negative_count = int(counts.get("negative_amount", 0))
    missing_count = int(counts.get("missing_amount", 0))
    exceptions = int(data["balance_exception_count"].sum()) if not data.empty else 0

    st.title("Qualité des données")
    st.caption(
        "Les contrôles identifient les anomalies et les conservent "
        "pour analyse."
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Montants nuls", format_number(zero_count))
    k2.metric("Montants négatifs", format_number(negative_count))
    k3.metric("Montants manquants", format_number(missing_count))
    k4.metric("Écarts de solde filtrés", format_number(exceptions))

    st.subheader("Statut de qualité des montants")
    amount_status = quality.set_index("amount_quality_status")[
        ["transaction_count"]
    ]
    st.bar_chart(amount_status)

    st.subheader("Écarts de solde et montants nuls par type")
    if not data.empty:
        by_type = (
            data.groupby("transaction_type", as_index=False)[
                ["balance_exception_count", "zero_amount_count"]
            ]
            .sum()
            .set_index("transaction_type")
        )
        by_type.columns = ["Écarts de solde", "Montants nuls"]
        st.bar_chart(by_type)

    st.dataframe(
        quality.rename(
            columns={
                "amount_quality_status": "statut du montant",
                "transaction_count": "transactions",
                "fraud_count": "étiquetées fraude",
                "flagged_count": "signalées",
            }
        ),
        hide_index=True,
        width="stretch",
    )

    st.info(
        "Les 16 montants nuls du jeu complet sont conservés dans Silver. "
        "Ils sont étiquetés comme fraude, mais ne sont pas signalés "
        "par le système source."
    )


def page_architecture():
    st.title("Architecture et règles")
    st.caption("Deux flux complémentaires sont démontrés dans ce projet.")

    st.subheader("Flux analytique PaySim")
    stages = st.columns(4)
    stage_content = [
        ("Source", "CSV PaySim\n6 362 620 lignes"),
        ("Bronze", "Table Iceberg\nSchéma imposé"),
        ("Silver", "Table Iceberg\nRègles de qualité et soldes"),
        ("Gold", "Table Iceberg\n2 729 agrégats par step et type"),
    ]
    for column, (title, description) in zip(stages, stage_content):
        with column, st.container(border=True):
            st.markdown(f"### {title}")
            st.write(description)

    st.subheader("Flux CDC et rapprochement de comptes")
    st.markdown(
        "`PostgreSQL` → `Publication logique` → `Debezium` → `Kafka` → "
        "`Rapprochement` → `Tables Iceberg`"
    )
    st.write(
        "Le workflow GitHub Actions vérifie le snapshot initial et la capture d’un "
        "nouvel insert, puis relit le topic Kafka et calcule le solde du compte : "
        "960,00 € attendus au 2 décembre."
    )

    st.warning(
        "Les deux flux utilisent des données différentes : le lot PaySim (6,4 millions "
        "de transactions de mobile money) et le scénario bancaire synthétique "
        "du rapprochement de comptes."
    )

    st.subheader("Règles importantes")
    st.markdown(
        """
        - Toutes les transactions sources sont conservées.
        - `step` est un compteur relatif, pas une date calendrier.
        - Les montants sont affichés dans les unités du jeu de données.
        - Un écart de solde n’est pas automatiquement une fraude.
        - `is_fraud` et `is_flagged_fraud` restent deux indicateurs séparés.
        """
    )


overview_page = st.Page(page_overview, title="Vue générale", icon="📊")
fraud_page = st.Page(page_fraud, title="Analyse des fraudes", icon="🔎")
reconciliation_page = st.Page(
    page_reconciliation, title="Soldes PaySim", icon="⚖️"
)
account_reconciliation_page = st.Page(
    render_account_reconciliation,
    title="Rapprochement de comptes",
    icon="🏦",
    url_path="rapprochement-de-comptes",
)
quality_page = st.Page(page_quality, title="Qualité des données", icon="🧹")
architecture_page = st.Page(
    page_architecture, title="Architecture & règles", icon="🏗️"
)

navigation = st.navigation(
    {
        "ANALYSE": [
            overview_page,
            fraud_page,
            reconciliation_page,
            account_reconciliation_page,
            quality_page,
        ],
        "PROJET": [architecture_page],
    }
)
navigation.run()
