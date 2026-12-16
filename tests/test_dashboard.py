from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

import dashboard_data
from lakehouse.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]


def run_app():
    st.cache_data.clear()
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def test_the_dashboard_starts_on_the_demo_data_when_there_is_no_lake(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard_data, "LAKE_DIR", tmp_path / "no_lake")
    app = run_app()
    assert not app.exception
    assert app.metric[0].label == "Transactions"
    assert app.metric[0].value == "6 362 620"


def test_the_dashboard_reads_the_iceberg_lake_when_it_exists(tmp_path, monkeypatch):
    run_pipeline(ROOT / "tests" / "fixtures" / "paysim_smoke.csv", tmp_path / "lake")
    monkeypatch.setattr(dashboard_data, "LAKE_DIR", tmp_path / "lake")
    app = run_app()
    assert not app.exception
    assert app.metric[0].value == "4"  # the 4 transactions of the fixture, not the demo CSV


def test_the_account_reconciliation_page_shows_960_euros_matched(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard_data, "LAKE_DIR", tmp_path / "no_lake")

    def page():
        from account_reconciliation_page import render

        render()

    st.cache_data.clear()
    app = AppTest.from_function(page, default_timeout=60).run()
    assert not app.exception
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Solde calculé"] == "960,00 €"
    assert metrics["Solde de référence"] == "960,00 €"
    assert metrics["Écart"] == "0,00 €"
    assert metrics["Statut"] == "Rapproché"
