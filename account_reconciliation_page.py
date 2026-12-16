import streamlit as st

from dashboard_data import load_account_balances, load_account_events

STATUS_LABELS = {
    "applied": "Appliqué au solde",
    "pending_original": "En attente (paiement d'origine absent)",
    "conflicting_duplicate": "Doublon conflictuel (à revoir)",
    "duplicate_reversal": "Annulation en double (à revoir)",
    "invalid_reversal": "Annulation invalide (à revoir)",
    "unknown_account": "Compte inconnu (à revoir)",
    "before_account_opening": "Avant l'ouverture du compte (à revoir)",
    "unsupported_event_type": "Type d'événement non géré (à revoir)",
}
RECONCILIATION_LABELS = {
    "matched": "Rapproché",
    "mismatch": "Écart",
    "no_reference": "Sans solde de référence",
    "currency_mismatch": "Devises différentes",
}
EVENT_TYPE_LABELS = {"payment": "Paiement", "reversal": "Annulation"}


def euros(cents) -> str:
    return f"{cents / 100:,.2f} €".replace(",", " ").replace(".", ",")


def render():
    balances = load_account_balances()
    events = load_account_events()

    st.title("Rapprochement de comptes")
    st.caption(
        "Le solde calculé à partir des événements est comparé au solde de référence fourni "
        "séparément. Règles : `docs/reconciliation-rules.md`."
    )

    referenced = balances[balances["reconciliation_status"] != "no_reference"]
    if referenced.empty:
        st.info("Aucun solde de référence disponible.")
        return
    row = referenced.sort_values("as_of").iloc[-1]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Solde calculé", euros(row["calculated_balance_cents"]))
    k2.metric("Solde de référence", euros(row["expected_balance_cents"]))
    k3.metric("Écart", euros(row["difference_cents"]))
    k4.metric("Statut", RECONCILIATION_LABELS.get(row["reconciliation_status"], "—"))
    st.caption(f"Compte {row['account_id']}, arrêté au {row['as_of']:%d/%m/%Y %H:%M:%S} UTC.")

    st.subheader("Événements reçus")
    shown = events.assign(
        type=events["event_type"].map(EVENT_TYPE_LABELS).fillna(events["event_type"]),
        montant=events["amount_cents"].map(euros),
        impact_sur_le_solde=events["signed_amount_cents"].map(euros),
        statut=events["status"].map(STATUS_LABELS).fillna(events["status"]),
    )[[
        "event_id", "type", "event_at", "delivery_count",
        "montant", "impact_sur_le_solde", "statut",
    ]]
    st.dataframe(
        shown.rename(
            columns={"event_id": "événement", "event_at": "date effective",
                     "delivery_count": "livraisons"}
        ),
        hide_index=True,
        width="stretch",
    )

    st.info(
        "Dans le scénario de référence, un paiement de 100 € est livré deux fois mais compté "
        "une seule fois, puis annulé. Un paiement tardif de 40 €, reçu le 2 décembre pour le "
        "1er décembre, est appliqué à sa date effective. Solde attendu : 960,00 €."
    )
