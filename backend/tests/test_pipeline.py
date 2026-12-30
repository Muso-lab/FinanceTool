"""Unit and integration tests for IPO & Micro-Cap AI Scouter."""

from __future__ import annotations

import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import api  # noqa: E402
import scouter_pipeline  # noqa: E402
from services import autopilot  # noqa: E402
from services.alt_data import _classify_headline, check_broker_fractional_availability  # noqa: E402
from services.quant_screener import evaluate_screening_criteria  # noqa: E402
from services.storage import ScouterStorage  # noqa: E402


def _sample_quant_pass() -> dict:
    return {
        "ticker": "TEST",
        "company_name": "Test Space Corp",
        "sector": "Industrials",
        "industry": "Aerospace & Defense",
        "exchange": "NYSE",
        "currency": "USD",
        "website": "https://example.com",
        "business_summary": "Space infrastructure provider.",
        "current_price": 8.50,
        "ipo_date": "2024-06-15",
        "months_since_ipo": 14.0,
        "post_ipo_high": 18.00,
        "post_ipo_drawdown_pct": -52.78,
        "post_ipo_change_pct": -15.0,
        "market_cap": 420_000_000,
        "enterprise_value": 360_000_000,
        "cash_and_equivalents": 85_000_000,
        "total_debt": 25_000_000,
        "net_cash": 60_000_000,
        "revenue_ttm": 190_000_000,
        "revenue_growth_yoy_pct": 34.5,
        "gross_margin_pct": 31.2,
        "ev_to_sales": 1.89,
        "operating_cash_flow_ttm": -24_000_000,
        "free_cash_flow_ttm": -28_000_000,
        "monthly_burn_usd": 2_000_000,
        "is_cash_flow_positive": False,
        "runway_months": 42.5,
        "current_ratio": 2.1,
        "debt_to_equity": 38.0,
        "toxic_debt_flag": False,
        "toxic_debt_reasons": [],
        "is_micro_or_small_cap": True,
        "data_available": True,
    }


def test_quant_screener_passes_healthy_post_ipo() -> None:
    metrics = _sample_quant_pass()
    res = evaluate_screening_criteria(metrics)
    assert res["passed"] is True
    assert res["strict_ipo_window"] is True
    assert res["filter_breakdown"]["runway_ok"] is True
    assert res["filter_breakdown"]["revenue_growth_ok"] is True
    assert "Net Cash Positiva" in res["quant_tags"]


def test_quant_screener_rejects_positive_drawdown_and_short_runway() -> None:
    metrics = _sample_quant_pass()
    metrics["post_ipo_drawdown_pct"] = 20.0
    res_pos = evaluate_screening_criteria(metrics)
    assert res_pos["passed"] is False
    assert res_pos["filter_breakdown"]["drawdown_ok"] is False

    metrics2 = _sample_quant_pass()
    metrics2["runway_months"] = 6.5
    metrics2["toxic_debt_flag"] = True
    metrics2["current_ratio"] = 0.72
    res = evaluate_screening_criteria(metrics2)
    assert res["passed"] is False
    assert res["filter_breakdown"]["runway_ok"] is False
    assert res["filter_breakdown"]["liquidity_no_toxic_debt"] is False


def test_multi_agent_debate_and_auditor_cross_verification() -> None:
    quant = _sample_quant_pass()
    screening = evaluate_screening_criteria(quant)
    sec = {
        "cik": "0001819810",
        "filings_8k": [
            {
                "form": "8-K",
                "filing_date": "2026-10-15",
                "items": ["1.01", "8.01"],
                "item_descriptions": ["Item 1.01: Accordo / Contratto Materiale"],
                "description": "Item 1.01: Accordo / Contratto Materiale",
                "url": "https://www.sec.gov/Archives/edgar/data/1819810/test/test.htm",
            }
        ],
        "filings_s3_shelf": [],
        "shelf_dilution_risk": False,
        "open_market_buys_count": 2,
        "open_market_buys_usd": 245000.0,
        "open_market_sales_count": 0,
        "open_market_sales_usd": 0.0,
        "cluster_insider_buying": True,
        "form4_transactions": [
            {
                "filing_date": "2026-10-20",
                "transaction_date": "2026-10-18",
                "insider_name": "Jane Doe",
                "role": "CEO",
                "code": "P",
                "acquired_or_disposed": "A",
                "shares": 20000,
                "price_usd": 8.0,
                "value_usd": 160000.0,
                "url": "https://www.sec.gov/Archives/edgar/data/1819810/test/form4.xml",
            }
        ],
    }
    news = {
        "articles": [
            {
                "title": "Test Space Corp wins multi-year patent & defense contract",
                "url": "https://example.com/news",
                "published": "2026-10-22",
                "source": "MarketWire",
                "sentiment_hint": "CATALYST",
            }
        ],
        "catalyst_headlines_count": 1,
        "risk_headlines_count": 0,
    }
    hiring = {
        "open_roles_count": 26,
        "hiring_trend": "HIRING_SPIKE",
        "department_focus": "R&D / Engineering",
        "ats_source": "Greenhouse",
        "careers_url": "https://boards.greenhouse.io/test",
        "sample_roles": ["RF Systems Engineer", "Flight Software Engineer"],
        "evidence_note": "Rilevate 26 posizioni aperte via Greenhouse.",
    }

    payload = scouter_pipeline._build_ground_truth_payload(quant, screening, sec, news, hiring)
    bull = scouter_pipeline._fallback_bull(payload)
    bear = scouter_pipeline._fallback_bear(payload)
    auditor = scouter_pipeline._fallback_auditor(payload, bull, bear)
    judge = scouter_pipeline._enforce_judge_invariants(
        scouter_pipeline._fallback_judge(payload, bull, bear, auditor),
        payload,
        bull,
        bear,
        auditor,
    )

    assert len(judge["thesis_5_lines"]) == 5
    assert judge["asymmetry_score"] == sum(judge["sub_scores"].values())
    assert judge["asymmetry_score"] >= 75
    assert judge["verdict_label"] == "STRONG_ASYMMETRIC_BUY"
    assert auditor["verification_score"] >= 80
    assert "Insider Buying" in judge["signal_tags"]


def test_judge_invariants_sanitize_malformed_llm_output() -> None:
    quant = _sample_quant_pass()
    screening = evaluate_screening_criteria(quant)
    sec = {"cik": "0001819810", "filings_8k": [], "filings_s3_shelf": [], "shelf_dilution_risk": False}
    payload = scouter_pipeline._build_ground_truth_payload(
        quant, screening, sec, {"articles": []}, {}
    )
    malformed_judge = {
        "sub_scores": {
            "catalyst_strength": None,
            "financial_survival_runway": "18/25",
            "insider_alignment": "bad",
            "valuation_asymmetry": 0,
            "audit_confidence": 12,
        },
        "thesis_5_lines": "Riga uno test\nRiga due test",
        "micro_strategy": None,
    }
    res = scouter_pipeline._enforce_judge_invariants(
        malformed_judge, payload, {}, {}, {"verification_score": 85}
    )
    assert len(res["thesis_5_lines"]) == 5
    assert res["thesis_5_lines"][0] == "Riga uno test"
    assert res["asymmetry_score"] == sum(res["sub_scores"].values())
    assert isinstance(res["micro_strategy"], dict)


def test_auditor_challenges_unverified_insider_claim() -> None:
    quant = _sample_quant_pass()
    screening = evaluate_screening_criteria(quant)
    sec = {
        "cik": "0001819810",
        "filings_8k": [],
        "filings_s3_shelf": [],
        "shelf_dilution_risk": False,
        "open_market_buys_count": 0,
        "open_market_buys_usd": 0.0,
        "open_market_sales_count": 0,
        "open_market_sales_usd": 0.0,
        "cluster_insider_buying": False,
        "form4_transactions": [],
    }
    payload = scouter_pipeline._build_ground_truth_payload(
        quant, screening, sec, {"articles": [], "catalyst_headlines_count": 0, "risk_headlines_count": 0}, {}
    )
    fake_bull = {
        "core_catalysts": [
            {"title": "Massiccio Insider Buying", "detail": "Acquisti dei manager.", "source_tag": "[FORM-4]"}
        ]
    }
    fake_bear = {"dilution_risk_level": "ALTO"}
    auditor = scouter_pipeline._fallback_auditor(payload, fake_bull, fake_bear)
    agents_challenged = {c["agent"] for c in auditor["challenged_claims"]}
    assert "BULL" in agents_challenged
    assert "BEAR" in agents_challenged


def test_news_headline_classifier_uses_word_boundaries() -> None:
    assert _classify_headline("Company signs cutting-edge European space deal with executive team") == "CATALYST"
    assert _classify_headline("Firm announces 50M shelf offering and layoffs") == "RISK"


def test_broker_fractional_check_returns_italian_platforms() -> None:
    brokers = check_broker_fractional_availability("RDW", "NYSE", current_price=11.2, market_cap=750_000_000)
    names = {b["broker"] for b in brokers}
    assert "Trading 212" in names
    assert "Interactive Brokers (IBKR)" in names
    assert "Trade Republic" in names
    assert "Directa SIM" in names
    t212 = next(b for b in brokers if b["broker"] == "Trading 212")
    assert t212["fractional_supported"] is True
    assert t212["zero_commission"] is True


def test_journal_crud_and_monthly_limit_enforcement(tmp_path: Path, monkeypatch) -> None:
    temp_store = ScouterStorage(store_path=tmp_path / "test_store.json")
    temp_store.upsert_opportunity(
        {
            "ticker": "RDW",
            "asymmetry_score": 82,
            "verdict_label": "STRONG_ASYMMETRIC_BUY",
            "quant_metrics": {"current_price": 12.0},
            "sec_filings": {"shelf_dilution_risk": False},
        }
    )
    monkeypatch.setattr(api, "storage", temp_store)

    client = TestClient(api.app)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    created_ids = []
    for i in range(10):
        resp = client.post(
            "/api/journal",
            json={
                "ticker": "RDW",
                "order_date": today_str,
                "amount_eur": 35.0,
                "entry_price_usd": 10.0,
                "broker": "Trading 212",
                "fractional": True,
                "initial_thesis": f"Contratti difesa 8-K #{i}",
                "invalidation_rule": "Runway sotto 12 mesi",
                "initial_ai_score": 80,
            },
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["order"]["id"])

    # 11th order in same month must be rejected without override
    blocked = client.post(
        "/api/journal",
        json={
            "ticker": "RDW",
            "order_date": today_str,
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "broker": "Trading 212",
            "fractional": True,
            "initial_thesis": "Ordine extra non forzato",
        },
    )
    assert blocked.status_code == 400

    # Delete one and verify slots free up
    del_resp = client.delete(f"/api/journal/{created_ids[0]}")
    assert del_resp.status_code == 200
    assert del_resp.json()["journal"]["summary"]["monthly_orders_used"] == 9


def _seed_autopilot_opportunities(store: ScouterStorage) -> None:
    store.upsert_opportunity(
        {
            "ticker": "ALPHA",
            "asymmetry_score": 82,
            "verdict_label": "STRONG_ASYMMETRIC_BUY",
            "thesis_5_lines": ["1. Contratto 8-K.", "2. Cassa 30m.", "3. Insider buy.", "4. Ok.", "5. Ticket 35."],
            "quant_metrics": {"current_price": 10.0, "runway_months": 30.0, "is_cash_flow_positive": False},
            "sec_filings": {"shelf_dilution_risk": False},
            "debate": {"auditor": {"verification_score": 92}, "bear": {"dilution_risk_level": "BASSO"}},
            "micro_strategy": {"invalidation_trigger": "Runway < 12m"},
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "LOWAUD",
            "asymmetry_score": 78,
            "verdict_label": "STRONG_ASYMMETRIC_BUY",
            "thesis_5_lines": ["1. Tesi.", "2. Cassa.", "3. Insider.", "4. Audit basso.", "5. Plan."],
            "quant_metrics": {"current_price": 8.0, "runway_months": 20.0, "is_cash_flow_positive": False},
            "sec_filings": {"shelf_dilution_risk": False},
            "debate": {"auditor": {"verification_score": 60}, "bear": {"dilution_risk_level": "MODERATO"}},
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "WEAK",
            "asymmetry_score": 62,
            "verdict_label": "WATCHLIST_ACCUMULATE",
            "thesis_5_lines": ["1. Tesi.", "2. Cassa.", "3. Insider.", "4. Ok.", "5. Plan."],
            "quant_metrics": {"current_price": 5.0, "runway_months": 24.0, "is_cash_flow_positive": False},
            "sec_filings": {"shelf_dilution_risk": False},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )


def test_autopilot_auto_register_guardrails_and_dry_run(tmp_path: Path) -> None:
    store = ScouterStorage(store_path=tmp_path / "ap_store.json")
    _seed_autopilot_opportunities(store)

    # Dry-run must preview ALPHA and reject LOWAUD (audit < 80) and WEAK (score < 75) without persisting
    preview = autopilot.evaluate_and_auto_register(dry_run=True, store=store)
    assert len(preview["registered"]) == 1
    assert preview["registered"][0]["ticker"] == "ALPHA"
    assert len(preview["skipped"]) == 2
    assert len(store.list_micro_orders()["orders"]) == 0

    # Real auto-register creates PAPER_AUTO order and blocks duplicate on 2nd run
    exec_res = autopilot.evaluate_and_auto_register(dry_run=False, store=store)
    assert len(exec_res["registered"]) == 1
    assert exec_res["registered"][0]["mode"] == "PAPER_AUTO"
    assert exec_res["journal"]["summary"]["monthly_orders_used"] == 1

    second_run = autopilot.evaluate_and_auto_register(dry_run=False, store=store)
    assert len(second_run["registered"]) == 0
    alpha_skip = next(s for s in second_run["skipped"] if s["ticker"] == "ALPHA")
    assert any("già aperta" in r for r in alpha_skip["reasons"])


def test_autopilot_monitor_tp_sl_thesis_and_real_order_protection(tmp_path: Path) -> None:
    store = ScouterStorage(store_path=tmp_path / "mon_store.json")
    _seed_autopilot_opportunities(store)

    # 1) PAPER_AUTO hitting Take Profit (+70% >= +60%)
    tp_order = store.add_micro_order(
        {
            "ticker": "TP_TICK",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "take_profit_pct": 60.0,
            "stop_loss_pct": -35.0,
            "initial_thesis": "Test TP",
            "initial_ai_score": 80,
        }
    )
    # 2) PAPER_MANUAL hitting Stop Loss (-40% <= -35%)
    sl_order = store.add_micro_order(
        {
            "ticker": "SL_TICK",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_MANUAL",
            "take_profit_pct": 60.0,
            "stop_loss_pct": -35.0,
            "initial_thesis": "Test SL",
            "initial_ai_score": 80,
        }
    )
    # 3) PAPER_AUTO hitting Thesis Stop (score dropped from 82 to 50)
    store.upsert_opportunity(
        {
            "ticker": "THESIS_TICK",
            "asymmetry_score": 50,
            "verdict_label": "AVOID_DILUTION_TRAP",
            "quant_metrics": {"current_price": 9.8},
            "sec_filings": {"shelf_dilution_risk": True},
        }
    )
    th_order = store.add_micro_order(
        {
            "ticker": "THESIS_TICK",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "initial_thesis": "Test Thesis Drop",
            "initial_ai_score": 82,
        }
    )
    # 4) REAL order hitting TP -> MUST NOT auto-close; MUST only emit alert
    real_order = store.add_micro_order(
        {
            "ticker": "REAL_TICK",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "REAL",
            "initial_thesis": "Real order protection test",
            "initial_ai_score": 80,
        }
    )

    mock_prices = {
        "TP_TICK": 17.0,     # +70%
        "SL_TICK": 6.0,      # -40%
        "THESIS_TICK": 9.8,  # -2%, but score 50 < 55
        "REAL_TICK": 18.0,   # +80%, must NOT close
    }

    mon_res = autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=store,
        price_fetcher=lambda sym: mock_prices.get(sym),
    )

    assert mon_res["checked_count"] == 4
    closed_ids = {c["order_id"] for c in mon_res["auto_closed"]}
    alert_ids = {a["order_id"] for a in mon_res["alerts"]}

    assert tp_order["id"] in closed_ids
    assert sl_order["id"] in closed_ids
    assert th_order["id"] in closed_ids
    assert real_order["id"] not in closed_ids
    assert real_order["id"] in alert_ids

    orders_by_id = {o["id"]: o for o in mon_res["journal"]["orders"]}
    assert orders_by_id[tp_order["id"]]["status"] == "CHIUSO"
    assert "TAKE_PROFIT" in orders_by_id[tp_order["id"]]["close_reason"]
    assert orders_by_id[real_order["id"]]["status"] == "APERTO"
    assert len(orders_by_id[real_order["id"]]["price_history"]) >= 2


def test_autopilot_api_endpoints(tmp_path: Path, monkeypatch) -> None:
    temp_store = ScouterStorage(store_path=tmp_path / "api_ap_store.json")
    _seed_autopilot_opportunities(temp_store)
    monkeypatch.setattr(api, "storage", temp_store)
    monkeypatch.setattr(autopilot, "default_storage", temp_store)

    client = TestClient(api.app)

    st_resp = client.get("/api/autopilot/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["config"]["min_asymmetry_score"] == 75

    put_resp = client.put("/api/autopilot/config", json={"take_profit_pct": 75.0, "min_asymmetry_score": 78})
    assert put_resp.status_code == 200
    assert put_resp.json()["config"]["take_profit_pct"] == 75.0

    dry_resp = client.post("/api/autopilot/auto-register", json={"dry_run": True})
    assert dry_resp.status_code == 200
    assert len(dry_resp.json()["registered"]) == 1

    reg_resp = client.post("/api/autopilot/auto-register", json={"dry_run": False})
    assert reg_resp.status_code == 200
    assert len(reg_resp.json()["registered"]) == 1

    mon_resp = client.post("/api/autopilot/monitor", json={"refresh_live_prices": False, "rescan_ai": False})
    assert mon_resp.status_code == 200
    assert mon_resp.json()["checked_count"] == 1


def test_audit_fixes_close_price_lock_real_alert_dedup_and_config_validation(tmp_path: Path, monkeypatch) -> None:
    temp_store = ScouterStorage(store_path=tmp_path / "audit_ap_store.json")
    temp_store.upsert_opportunity(
        {
            "ticker": "LOCKTEST",
            "asymmetry_score": 80,
            "quant_metrics": {"current_price": 15.0},
            "sec_filings": {"shelf_dilution_risk": False},
        }
    )
    monkeypatch.setattr(api, "storage", temp_store)
    monkeypatch.setattr(autopilot, "default_storage", temp_store)

    client = TestClient(api.app)

    # 1. Cross-field validation: thesis_degrade_min_score >= min_asymmetry_score -> 400
    bad_cfg = client.put("/api/autopilot/config", json={"min_asymmetry_score": 60, "thesis_degrade_min_score": 65})
    assert bad_cfg.status_code == 400

    # 2. Manual close locks exit_price_usd; re-scanning opportunity price does NOT mutate realized PnL
    ord_resp = client.post(
        "/api/journal",
        json={
            "ticker": "LOCKTEST",
            "amount_eur": 40.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_MANUAL",
            "initial_thesis": "Test exit price locking",
        },
    )
    assert ord_resp.status_code == 201
    oid = ord_resp.json()["order"]["id"]

    temp_store.record_order_checkpoint(oid, 15.0, 80, 50.0)
    closed = client.patch(f"/api/journal/{oid}", json={"status": "CHIUSO"})
    assert closed.status_code == 200
    assert closed.json()["order"]["exit_price_usd"] == 15.0

    # Mutate opportunity price afterwards -> realized PnL must stay +50% (€20.0)
    temp_store.upsert_opportunity({"ticker": "LOCKTEST", "asymmetry_score": 80, "quant_metrics": {"current_price": 5.0}})
    j_after = client.get("/api/journal").json()
    assert j_after["summary"]["paper_realized_pnl_eur"] == 20.0

    # Reopening clears exit_price_usd
    reopened = client.patch(f"/api/journal/{oid}", json={"status": "APERTO"})
    assert reopened.status_code == 200
    assert reopened.json()["order"]["exit_price_usd"] is None

    # 3. REAL alert deduplication + no checkpoint pollution when refresh_live_prices=False
    real_o = temp_store.add_micro_order(
        {
            "ticker": "REALDUP",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "REAL",
            "initial_thesis": "Real alert cooldown check",
            "initial_ai_score": 80,
        }
    )
    autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=temp_store,
        price_fetcher=lambda s: 18.0 if s == "REALDUP" else 15.0,
    )
    autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=temp_store,
        price_fetcher=lambda s: 18.0 if s == "REALDUP" else 15.0,
    )
    alert_logs = [lg for lg in temp_store.list_autopilot_logs() if lg["action"] == "ALERT" and lg["ticker"] == "REALDUP"]
    assert len(alert_logs) == 1

    # refresh_live_prices=False does not inflate price_history
    before_len = len(next(o for o in temp_store.list_micro_orders()["orders"] if o["id"] == real_o["id"])["price_history"])
    autopilot.run_portfolio_monitor(refresh_live_prices=False, rescan_ai=False, store=temp_store)
    after_len = len(next(o for o in temp_store.list_micro_orders()["orders"] if o["id"] == real_o["id"])["price_history"])
    assert after_len == before_len


def test_snapshot_export_and_monitor_only(tmp_path: Path, monkeypatch) -> None:
    import json

    temp_store = ScouterStorage(store_path=tmp_path / "snap_store.json")
    temp_store.upsert_opportunity(
        {
            "ticker": "SNAPT",
            "asymmetry_score": 81,
            "verdict_label": "STRONG_ASYMMETRIC_BUY",
            "quant_metrics": {"current_price": 12.5, "runway_months": 30.0},
            "debate": {"auditor": {"verification_score": 90}},
        }
    )
    temp_store.add_micro_order(
        {
            "ticker": "SNAPT",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "initial_thesis": "Snapshot test",
        }
    )
    snap_out = tmp_path / "scouter_snapshot.json"
    monkeypatch.setattr(scouter_pipeline, "storage", temp_store)
    monkeypatch.setattr(autopilot, "default_storage", temp_store)
    monkeypatch.setattr(autopilot, "fetch_fast_live_price", lambda _s: 12.5)
    monkeypatch.setattr(temp_store, "export_frontend_snapshot", lambda output_path=None: ScouterStorage.export_frontend_snapshot(temp_store, snap_out))

    res = scouter_pipeline.run_monitor_only(export_snapshot=True)
    assert res["mode"] == "monitor_only"
    assert res["checked_count"] == 1
    assert snap_out.exists()

    snap = json.loads(snap_out.read_text(encoding="utf-8"))
    assert snap["health"]["static_readonly"] is True
    assert snap["opportunities"]["count"] == 1
    assert snap["journal"]["summary"]["monthly_orders_used"] == 1
    assert len(snap["autopilot"]["logs"]) >= 1


def test_virtual_budget_tp1_free_ride_and_trailing_stop(tmp_path: Path) -> None:
    store = ScouterStorage(store_path=tmp_path / "tp1_store.json")
    store.update_autopilot_config(
        {
            "virtual_budget_eur": 60.0,
            "default_ticket_eur": 40.0,
            "enable_dynamic_sizing": False,
            "enable_partial_tp1": True,
            "tp1_pct": 35.0,
            "tp1_sell_ratio_pct": 50.0,
            "take_profit_pct": 80.0,
            "stop_loss_pct": -30.0,
            "enable_trailing_stop": True,
            "trailing_activation_pct": 25.0,
            "trailing_stop_pct": 15.0,
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "OP1",
            "asymmetry_score": 85,
            "quant_metrics": {"current_price": 10.0, "runway_months": 30.0},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "OP2",
            "asymmetry_score": 82,
            "quant_metrics": {"current_price": 10.0, "runway_months": 30.0},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )

    # Budget is €60, ticket is €40 -> OP1 opens (€20 cash left), OP2 blocked by budget guardrail
    reg_res = autopilot.evaluate_and_auto_register(dry_run=False, store=store)
    assert [r["ticker"] for r in reg_res["registered"]] == ["OP1"]
    op2_skip = next(s for s in reg_res["skipped"] if s["ticker"] == "OP2")
    assert any("Cassa virtuale insufficiente" in r for r in op2_skip["reasons"])
    assert reg_res["journal"]["summary"]["paper_cash_available_eur"] == 20.0

    # Price surges +40% ($14.0) -> triggers TP1_PARZIALE (sells 50% €20 for €28 -> +€8 realized, SL moved to 0%)
    mon1 = autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=store,
        price_fetcher=lambda _s: 14.0,
    )
    assert len(mon1["partial_exits"]) == 1
    assert mon1["partial_exits"][0]["profit_eur"] == 8.0
    s1 = mon1["journal"]["summary"]
    o1 = mon1["journal"]["orders"][0]
    assert o1["status"] == "APERTO"
    assert o1["tp1_executed"] is True
    assert o1["amount_eur"] == 20.0
    assert o1["stop_loss_pct"] == 0.0
    assert s1["paper_realized_pnl_eur"] == 8.0
    assert s1["paper_unrealized_pnl_eur"] == 8.0
    assert s1["paper_cash_available_eur"] == 48.0  # 60 - 20 + 8 = 48
    assert s1["paper_total_equity_eur"] == 76.0    # 60 + 16 = 76

    # Price drops to $10.0 (0% vs entry) -> triggers BREAK_EVEN_STOP on remaining half, total order profit = +€8 (WIN)
    mon2 = autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=store,
        price_fetcher=lambda _s: 10.0,
    )
    assert len(mon2["auto_closed"]) == 1
    assert "BREAK_EVEN_STOP" in mon2["auto_closed"][0]["reason"]
    s2 = mon2["journal"]["summary"]
    assert s2["paper_cash_available_eur"] == 68.0
    assert s2["paper_total_equity_eur"] == 68.0
    assert s2["paper_win_rate_pct"] == 100.0

    # Trailing stop test: disable TP1, open TRAIL @ $10, peak at $13 (+30% >= 25%), then pull back to $10.80 (-16.9% >= 15%)
    store.update_autopilot_config({"enable_partial_tp1": False, "virtual_budget_eur": 200.0})
    tr_order = store.add_micro_order(
        {
            "ticker": "TRAIL",
            "amount_eur": 40.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "initial_thesis": "Trailing test",
            "initial_ai_score": 82,
        }
    )
    autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda s: 13.0 if s == "TRAIL" else 10.0)
    mon_trail = autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda s: 10.8 if s == "TRAIL" else 10.0)
    closed_trail = next(c for c in mon_trail["auto_closed"] if c["order_id"] == tr_order["id"])
    assert "TRAILING_STOP" in closed_trail["reason"]


def test_real_order_tp1_does_not_block_trailing_and_uses_canonical_cooldown(tmp_path: Path, monkeypatch) -> None:
    store = ScouterStorage(store_path=tmp_path / "real_tp1_store.json")
    monkeypatch.setattr(api, "storage", store)
    monkeypatch.setattr(autopilot, "default_storage", store)

    real_o = store.add_micro_order(
        {
            "ticker": "REALTP",
            "amount_eur": 35.0,
            "entry_price_usd": 10.0,
            "mode": "REAL",
            "initial_thesis": "Real TP1 + Trailing check",
            "initial_ai_score": 82,
        }
    )

    # Tick 1 at +40% -> TP1 alert logged once
    autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda _s: 14.0)
    # Tick 2 at +41% -> canonical key "TP1_PARZIALE" must suppress duplicate alert within 12h
    autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda _s: 14.1)
    tp1_alerts = [lg for lg in store.list_autopilot_logs() if lg["action"] == "ALERT" and lg["ticker"] == "REALTP"]
    assert len(tp1_alerts) == 1

    # Tick 3 drops to $11.50 (-18.4% from peak $14.10) -> must trigger TRAILING_STOP alert even while in TP1 zone!
    mon3 = autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda _s: 11.5)
    assert any("TRAILING_STOP" in a["reason"] for a in mon3["alerts"])
    assert next(o for o in mon3["journal"]["orders"] if o["id"] == real_o["id"])["status"] == "APERTO"

    # Explicit null fields in PUT /api/autopilot/config must not crash and must return updated journal
    client = TestClient(api.app)
    resp = client.put("/api/autopilot/config", json={"virtual_budget_eur": 2000.0, "tp1_pct": None})
    assert resp.status_code == 200
    assert resp.json()["journal"]["summary"]["virtual_budget_eur"] == 2000.0


def test_dynamic_position_sizing_and_sector_cap(tmp_path: Path) -> None:
    """Verify Dynamic Sizing scales tickets with AI Score and Sector Cap prevents over-concentration."""
    store = ScouterStorage(store_path=tmp_path / "advanced_store.json")
    store.update_autopilot_config(
        {
            "virtual_budget_eur": 1000.0,
            "default_ticket_eur": 35.0,
            "enable_dynamic_sizing": True,
            "dynamic_size_score_80_multiplier": 1.43,
            "dynamic_size_score_90_multiplier": 2.0,
            "max_positions_per_sector": 2,
        }
    )

    # Candidate 1: High conviction score 92 in Technology -> should size to 70.0€ (2.0x)
    store.upsert_opportunity(
        {
            "ticker": "TECH1",
            "sector": "Technology",
            "asymmetry_score": 92,
            "quant_metrics": {"current_price": 10.0, "runway_months": 24.0, "sector": "Technology"},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )
    # Candidate 2: Score 83 in Technology -> should size to 50.05€ (1.43x)
    store.upsert_opportunity(
        {
            "ticker": "TECH2",
            "sector": "Technology",
            "asymmetry_score": 83,
            "quant_metrics": {"current_price": 15.0, "runway_months": 20.0, "sector": "Technology"},
            "debate": {"auditor": {"verification_score": 85}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )
    # Candidate 3: Score 85 in Technology -> should be BLOCKED by sector cap (max 2)
    store.upsert_opportunity(
        {
            "ticker": "TECH3",
            "sector": "Technology",
            "asymmetry_score": 85,
            "quant_metrics": {"current_price": 12.0, "runway_months": 18.0, "sector": "Technology"},
            "debate": {"auditor": {"verification_score": 85}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )

    reg = autopilot.evaluate_and_auto_register(dry_run=False, store=store)
    reg_tickers = [r["ticker"] for r in reg["registered"]]
    assert "TECH1" in reg_tickers
    assert "TECH3" in reg_tickers
    assert "TECH2" not in reg_tickers

    orders = reg["journal"]["orders"]
    tech1_ord = next(o for o in orders if o["ticker"] == "TECH1")
    tech3_ord = next(o for o in orders if o["ticker"] == "TECH3")
    assert tech1_ord["amount_eur"] == 70.0
    assert tech3_ord["amount_eur"] == 50.05

    tech2_skip = next(s for s in reg["skipped"] if s["ticker"] == "TECH2")
    assert any("Tetto settoriale" in r for r in tech2_skip["reasons"])


def test_time_stop_catalyst_expiration(tmp_path: Path) -> None:
    """Verify positions older than time_stop_days with flat performance are closed to liberate cash."""
    store = ScouterStorage(store_path=tmp_path / "timestop_store.json")
    store.update_autopilot_config(
        {
            "virtual_budget_eur": 500.0,
            "default_ticket_eur": 50.0,
            "enable_time_stop": True,
            "time_stop_days": 60,
            "time_stop_max_pnl_pct": 10.0,
        }
    )

    old_date = (datetime.now(timezone.utc) - timedelta(days=65)).isoformat()
    ord_item = store.add_micro_order(
        {
            "ticker": "STAGNANT",
            "amount_eur": 50.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "created_at": old_date,
            "order_date": old_date[:10],
            "initial_thesis": "Catalyst expected within 45 days",
        }
    )

    # Monitor at $10.10 (+1.0% PnL, flat within +/- 10% band after 65 days) -> TIME_STOP_EXPIRED
    mon = autopilot.run_portfolio_monitor(True, False, store=store, price_fetcher=lambda _s: 10.10)
    assert any(c["ticker"] == "STAGNANT" and "TIME_STOP" in c["reason"] for c in mon["auto_closed"])

    st_ord = next(o for o in mon["journal"]["orders"] if o["id"] == ord_item["id"])
    assert st_ord["status"] == "CHIUSO"
    assert "TIME_STOP" in st_ord["close_reason"]
    # Proceeds must be refunded to available cash
    assert mon["journal"]["summary"]["paper_cash_available_eur"] == 500.50


def test_sec_live_atom_parser_and_ticker_filter() -> None:
    """Verify SEC Atom feed parser keeps only Issuer/Filer CIKs and filters SPAC warrants/units."""
    from services.sec_edgar import _is_valid_common_ticker, _parse_sec_atom_ciks

    sample_form4_xml = """
    <feed>
      <title>Latest Filings</title>
      <entry><title>4 - Doe John (0009999999) (Reporting)</title></entry>
      <entry><title>4 - ALPHA SPACE CORP (0001335105) (Issuer)</title></entry>
      <entry><title>4 - ALPHA SPACE CORP (0001335105) (Issuer)</title></entry>
      <entry><title>4 - BETA BIO INC (0000093314) (Issuer)</title></entry>
    </feed>
    """
    ciks = _parse_sec_atom_ciks(sample_form4_xml, "4")
    assert ciks == ["0001335105", "0000093314"]

    assert _is_valid_common_ticker("RDW") is True
    assert _is_valid_common_ticker("ASTS") is True
    assert _is_valid_common_ticker("SPACW") is False  # 5-letter warrant
    assert _is_valid_common_ticker("SPACU") is False  # 5-letter unit
    assert _is_valid_common_ticker("BRK.B") is False


def test_discovery_cooldown_rotation_deprioritizes_recent_and_open_tickers(monkeypatch) -> None:
    """Verify discover_candidate_tickers skips recently analyzed & open tickers in favor of unseen ones."""
    from services import quant_screener

    monkeypatch.setattr(quant_screener, "_is_configured", lambda _v: False)
    monkeypatch.setattr(
        quant_screener,
        "discover_recent_sec_filing_tickers",
        lambda forms=("4", "8-K"), max_per_form=18: [
            {"ticker": "SECNEW1", "source": "sec_live_form_4", "ipo_date_hint": None},
            {"ticker": "SECOLD", "source": "sec_live_form_8k", "ipo_date_hint": None},
        ],
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    old_iso = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()

    recent_map = {
        "SECOLD": now_iso,   # analyzed today -> cooldown
        "RDW": now_iso,      # analyzed today -> cooldown
        "PL": old_iso,       # analyzed 14 days ago -> fresh again!
    }
    open_set = {"ASTS", "RKLB"}

    picks = quant_screener.discover_candidate_tickers(
        max_candidates=6,
        recently_analyzed=recent_map,
        open_portfolio_tickers=open_set,
        cooldown_days=7,
        include_sec_radar=True,
        rotation_seed="2026-11-20",
    )
    picked_syms = [p["ticker"] for p in picks]

    assert len(picked_syms) == 6
    assert "SECNEW1" in picked_syms
    assert "SECOLD" not in picked_syms
    assert "RDW" not in picked_syms
    assert "ASTS" not in picked_syms
    assert "RKLB" not in picked_syms

    # Different date seed produces a different rotation order on curated pool
    picks_next_day = quant_screener.discover_candidate_tickers(
        max_candidates=6,
        recently_analyzed=recent_map,
        open_portfolio_tickers=open_set,
        cooldown_days=7,
        include_sec_radar=False,
        rotation_seed="2026-11-21",
    )
    picks_day1 = quant_screener.discover_candidate_tickers(
        max_candidates=6,
        recently_analyzed=recent_map,
        open_portfolio_tickers=open_set,
        cooldown_days=7,
        include_sec_radar=False,
        rotation_seed="2026-11-20",
    )
    assert [p["ticker"] for p in picks_day1] != [p["ticker"] for p in picks_next_day]


def test_two_stage_funnel_caps_deep_ai_analysis_to_top_finalists(monkeypatch, tmp_path: Path) -> None:
    """Verify Stage 1 screens all candidates and Stage 2 runs deep AI debate only on top max_deep_analyze."""
    store = ScouterStorage(store_path=tmp_path / "funnel_store.json")
    monkeypatch.setattr(scouter_pipeline, "storage", store)

    candidates = [
        {"ticker": f"C{i}", "source": "sec_live_form_4" if i == 4 else "curated_post_ipo_microcap", "ipo_date_hint": None}
        for i in range(1, 7)
    ]
    monkeypatch.setattr(scouter_pipeline, "discover_candidate_tickers", lambda **_kw: candidates)

    def _fake_quant(sym: str) -> dict:
        idx = int(sym[1:])
        q = _sample_quant_pass()
        q["ticker"] = sym
        q["revenue_growth_yoy_pct"] = 5.0 * idx  # C6 (30%) has highest growth, C4 has SEC Form 4 bonus
        return q

    deep_called: list[str] = []

    def _fake_analyze(sym: str, **_kw) -> dict:
        deep_called.append(sym)
        return {
            "ticker": sym,
            "asymmetry_score": 80,
            "verdict_label": "STRONG_ASYMMETRIC_BUY",
        }

    monkeypatch.setattr(scouter_pipeline, "fetch_quant_metrics", _fake_quant)
    monkeypatch.setattr(scouter_pipeline, "analyze_single_ticker", _fake_analyze)

    res = scouter_pipeline.run_daily_pipeline(
        max_candidates=6,
        max_deep_analyze=2,
        notify=False,
        export_snapshot=False,
    )
    assert res["candidates_scanned"] == 6
    assert res["stage1_passed_count"] == 6
    assert res["stage2_deep_analyzed_count"] == 2
    assert len(deep_called) == 2
    assert "C6" in deep_called
    assert "C4" in deep_called


def test_gemini_503_retry_uses_time_module_without_nameerror(monkeypatch) -> None:
    """Regression test: 503 retry in _call_gemini_agent must not raise NameError for `time`."""
    slept: list[float] = []
    monkeypatch.setattr(scouter_pipeline.time, "sleep", lambda s: slept.append(s))

    attempts = {"n": 0}

    class _FakeResp:
        text = '{"ok": true}'

    class _FakeModels:
        def generate_content(self, **_kw):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("503 UNAVAILABLE: high demand")
            return _FakeResp()

    class _FakeClient:
        models = _FakeModels()

    res = scouter_pipeline._call_gemini_agent(_FakeClient(), "sys", {"a": 1}, "gemini-3.8-flash")
    assert res == {"ok": True}
    assert slept == [2]


def test_api_autopilot_config_persists_advanced_balanced_fields(monkeypatch, tmp_path: Path) -> None:
    """Verify PUT /api/autopilot/config accepts and persists Balanced Dynamic Sizing & Sector Cap fields."""
    store = ScouterStorage(store_path=tmp_path / "api_balanced.json")
    monkeypatch.setattr(api, "storage", store)
    client = TestClient(api.app)

    payload = {
        "default_ticket_eur": 80.0,
        "enable_dynamic_sizing": True,
        "dynamic_size_score_80_multiplier": 1.4375,
        "dynamic_size_score_90_multiplier": 1.875,
        "max_positions_per_sector": 4,
        "enable_time_stop": True,
        "time_stop_days": 60,
    }
    resp = client.put("/api/autopilot/config", json=payload)
    assert resp.status_code == 200
    cfg = resp.json()["config"]
    assert cfg["default_ticket_eur"] == 80.0
    assert cfg["enable_dynamic_sizing"] is True
    assert cfg["dynamic_size_score_80_multiplier"] == 1.4375
    assert cfg["dynamic_size_score_90_multiplier"] == 1.875
    assert cfg["max_positions_per_sector"] == 4
    assert cfg["time_stop_days"] == 60


def test_profit_stall_exit_locks_stable_gain_and_liberates_cash(tmp_path: Path) -> None:
    """Verify Profit-Stall Exit locks gains after holding >= 21d with no new peak for >= 7d, while keeping fresh breakouts open."""
    store = ScouterStorage(store_path=tmp_path / "stall_store.json")
    store.update_autopilot_config(
        {
            "virtual_budget_eur": 500.0,
            "default_ticket_eur": 80.0,
            "enable_partial_tp1": True,
            "tp1_pct": 20.0,
            "enable_trailing_stop": True,
            "trailing_activation_pct": 15.0,
            "trailing_stop_pct": 8.0,
            "enable_profit_stall_exit": True,
            "profit_stall_days": 21,
            "profit_stall_min_pnl_pct": 8.0,
            "profit_stall_flat_days": 7,
        }
    )

    old_created = (datetime.now(timezone.utc) - timedelta(days=25)).isoformat()
    peak_9d_ago = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
    peak_1d_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    # STALL: 25d old, +12% gain, peak $11.50 reached 9 days ago -> should close via PROFIT_STALL_EXIT
    stall_ord = store.add_micro_order(
        {
            "ticker": "STALL",
            "amount_eur": 80.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "created_at": old_created,
            "order_date": old_created[:10],
            "initial_thesis": "Stable gain stall test",
        }
    )
    # FRESH: 25d old, +12% gain, peak $11.50 reached 1 day ago -> MUST stay open
    fresh_ord = store.add_micro_order(
        {
            "ticker": "FRESH",
            "amount_eur": 80.0,
            "entry_price_usd": 10.0,
            "mode": "PAPER_AUTO",
            "created_at": old_created,
            "order_date": old_created[:10],
            "initial_thesis": "Fresh peak momentum test",
        }
    )
    # Seed historical checkpoints directly in test store (update_micro_order whitelists user-editable fields)
    raw = store._read_local()
    for o in raw["micro_orders"]:
        if o["id"] == stall_ord["id"]:
            o["peak_price_usd"] = 11.50
            o["price_history"] = [
                {"ts": old_created, "price_usd": 10.0, "pnl_pct": 0.0},
                {"ts": peak_9d_ago, "price_usd": 11.50, "pnl_pct": 15.0},
            ]
        elif o["id"] == fresh_ord["id"]:
            o["peak_price_usd"] = 11.50
            o["price_history"] = [
                {"ts": old_created, "price_usd": 10.0, "pnl_pct": 0.0},
                {"ts": peak_1d_ago, "price_usd": 11.50, "pnl_pct": 15.0},
            ]
    store._write_local(raw)

    mon = autopilot.run_portfolio_monitor(
        refresh_live_prices=True,
        rescan_ai=False,
        store=store,
        price_fetcher=lambda _s: 11.20,  # +12.0%, -2.6% from peak (below 8% trailing)
    )
    closed_tickers = [c["ticker"] for c in mon["auto_closed"]]
    assert "STALL" in closed_tickers
    assert "FRESH" not in closed_tickers
    assert any("PROFIT_STALL_EXIT" in c["reason"] for c in mon["auto_closed"] if c["ticker"] == "STALL")

    orders_by_id = {o["id"]: o for o in mon["journal"]["orders"]}
    assert orders_by_id[stall_ord["id"]]["status"] == "CHIUSO"
    assert orders_by_id[fresh_ord["id"]]["status"] == "APERTO"
    # Cash = 500 - 80 (FRESH still open) + 9.60 (STALL realized profit: 80 * 12%) = 429.60
    assert mon["journal"]["summary"]["paper_cash_available_eur"] == 429.60


def test_reentry_cooldown_blocks_whipsaw_and_live_entry_price_refresh(tmp_path: Path) -> None:
    """Verify closed tickers are blocked during reentry_cooldown_days and live entry price overrides stale quote."""
    store = ScouterStorage(store_path=tmp_path / "cooldown_store.json")
    store.update_autopilot_config(
        {
            "virtual_budget_eur": 1000.0,
            "default_ticket_eur": 80.0,
            "reentry_cooldown_days": 14,
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "TMSX",
            "sector": "Industrials",
            "asymmetry_score": 85,
            "quant_metrics": {"current_price": 3.42, "runway_months": 24.0, "sector": "Industrials"},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )
    store.upsert_opportunity(
        {
            "ticker": "NEWX",
            "sector": "Technology",
            "asymmetry_score": 78,
            "quant_metrics": {"current_price": 10.00, "runway_months": 24.0, "sector": "Technology"},
            "debate": {"auditor": {"verification_score": 90}, "bear": {"dilution_risk_level": "BASSO"}},
        }
    )

    closed_recently = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    o = store.add_micro_order(
        {
            "ticker": "TMSX",
            "amount_eur": 80.0,
            "entry_price_usd": 3.42,
            "mode": "PAPER_AUTO",
            "initial_thesis": "Previously closed ticker",
        }
    )
    store.update_micro_order(
        o["id"],
        {
            "status": "CHIUSO",
            "exit_price_usd": 3.48,
            "closed_at": closed_recently,
            "close_reason": "TRAILING_STOP",
        },
    )

    reg = autopilot.evaluate_and_auto_register(
        dry_run=False,
        store=store,
        refresh_live_prices=True,
        price_fetcher=lambda sym: 10.55 if sym == "NEWX" else 3.10,
    )
    reg_tickers = [r["ticker"] for r in reg["registered"]]
    assert "TMSX" not in reg_tickers
    assert "NEWX" in reg_tickers

    tmsx_skip = next(s for s in reg["skipped"] if s["ticker"] == "TMSX")
    assert any("Cooldown post-chiusura" in r for r in tmsx_skip["reasons"])

    newx_ord = next(ord_i for ord_i in reg["journal"]["orders"] if ord_i["ticker"] == "NEWX")
    assert newx_ord["entry_price_usd"] == 10.55






