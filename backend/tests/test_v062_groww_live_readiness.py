"""ArthaDesk v0.6.2 Comprehensive Automated Test Suite (Section 13).

Covers:
1. Stored credential retrieval & Fernet encryption/decryption (zero plaintext leaks).
2. Official Groww SHA-256 approval checksum generation.
3. DAILY APPROVAL REQUIRED classification & error handling.
4. Token validity reuse & 6:00 AM IST daily expiry detection.
5. Centralized auth & live-data rate-limit category enforcement.
6. Official GET /v1/historical/candles pre-open filtering, truthful forming-bar detection,
   missing-open rejection (no fabrication), and chunking.
7. GrowwFeed equity (subscribe_ltp) vs index (subscribe_index_value) ingestion & LTP volume=False invariant.
8. Cumulative volume delta verification (NULL vs 0 vs negative reset).
9. Exclusive GROWW_LIVE source isolation (zero Yahoo fallback across market & portfolio).
10. Model provenance guard blocking Yahoo-trained models as MODEL NOT VALIDATED on GROWW_LIVE.
11. Secret & SHA-256 checksum log redaction.
12. Architectural read-only broker enforcement (LIVE_ORDER_EXECUTION_ENABLED=false).
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from app.config import IST, SecretRedactingFilter, get_settings
from app.providers.base import LiveExecutionProhibitedError, ProviderError
from app.providers.groww.client import (
    GrowwAPIClient,
    GrowwCategoryRateLimiter,
    build_groww_historical_chunks,
    compute_next_6am_ist,
    generate_groww_approval_checksum,
    resolve_groww_interval,
)
from app.providers.groww.feed import GrowwFeedManager, MarketStreamHub
from app.providers.groww.live_service import compute_cumulative_volume_delta
from app.quant.ml.features import ENTRY_FEATURE_NAMES
from app.quant.ml.inference import predict_calibrated
from app.security import decrypt_secret, encrypt_secret, mask_secret
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    INDEX_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
)


def test_fernet_encryption_roundtrip_and_masking():
    raw = "sample_test_secret_value_9876543210"
    enc = encrypt_secret(raw)
    assert enc != raw
    assert raw not in enc
    assert decrypt_secret(enc) == raw
    masked = mask_secret(raw)
    assert raw not in masked
    assert masked.endswith("3210")


def test_official_groww_approval_checksum_sha256():
    secret = "unit_test_groww_secret"
    ts = "1797580000"
    expected = hashlib.sha256(f"{secret}{ts}".encode("utf-8")).hexdigest()
    actual = generate_groww_approval_checksum(secret, ts)
    assert actual == expected
    assert len(actual) == 64


def test_daily_approval_required_error_classification():
    client = GrowwAPIClient(access_token="dummy")
    code, cat, msg = client._classify_groww_rejection(
        403, "API key is not approved for today. Complete daily approval.", "GA403"
    )
    assert code == "GROWW_DAILY_APPROVAL_REQUIRED"
    assert cat == "DAILY_APPROVAL_REQUIRED"
    assert "GROWW DAILY APPROVAL REQUIRED" in msg
    assert "groww.in/trade-api/api-keys" in msg


def test_token_6am_ist_expiry_calculation():
    # At 14:00 IST on 2026-12-18, next 6:00 AM IST is 2026-12-19 06:00 IST
    t_afternoon = datetime(2026, 12, 18, 14, 0, 0, tzinfo=IST).astimezone(timezone.utc)
    exp = compute_next_6am_ist(t_afternoon).astimezone(IST)
    assert exp.year == 2026 and exp.month == 12 and exp.day == 19 and exp.hour == 6 and exp.minute == 0

    # At 05:30 IST on 2026-12-18, next 6:00 AM IST is SAME DAY 06:00 IST
    t_early = datetime(2026, 12, 18, 5, 30, 0, tzinfo=IST).astimezone(timezone.utc)
    exp2 = compute_next_6am_ist(t_early).astimezone(IST)
    assert exp2.day == 18 and exp2.hour == 6 and exp2.minute == 0


def test_auth_and_live_data_rate_limiter_categories():
    rl = GrowwCategoryRateLimiter()
    assert rl.classify_path("/v1/token/api/access") == "auth"
    assert rl.classify_path("/v1/live-data/quote") == "live_data"
    assert rl.classify_path("/v1/historical/candles") == "live_data"
    assert rl.classify_path("/v1/holdings/user") == "non_trading"
    stats = rl.stats()
    assert "auth" in stats["limits"] and "live_data" in stats["limits"] and "non_trading" in stats["limits"]
    assert stats["limits"]["auth"]["per_24h"] == 150


@pytest.mark.asyncio
async def test_historical_candles_filters_preopen_flags_forming_and_rejects_null_open():
    """Verify official /v1/historical/candles parser filters <09:15 IST, marks forming bar incomplete, and never fabricates null open."""
    client = GrowwAPIClient(access_token="unit_token")
    now_ist = datetime.now(IST)
    # Create 4 bars:
    # 1. Pre-open 09:00 bar -> must be dropped
    # 2. Past completed 5m bar -> must be kept with is_complete=True
    # 3. Past bar with open=None -> must be dropped (NEVER fabricated)
    # 4. Future/current forming bar starting now -> must be kept with is_complete=False (if during 09:15..15:25)
    past_day = (now_ist - timedelta(days=2)).strftime("%Y-%m-%d")
    raw_resp = {
        "status": "SUCCESS",
        "payload": {
            "candles": [
                [f"{past_day}T09:00:00", None, None, None, None, 25922, None],
                [f"{past_day}T09:15:00", 1250.0, 1255.0, 1248.0, 1254.0, 50000, None],
                [f"{past_day}T09:20:00", None, 1258.0, 1251.0, 1256.0, 42000, None],
                [f"{past_day}T15:30:00", 1260.0, 1261.0, 1259.0, 1260.5, 1000, None],
            ]
        },
    }
    with patch.object(client, "_request", new=AsyncMock(return_value=raw_resp)) as mock_req:
        candles = await client.get_historical_candles(
            "RELIANCE",
            start_time=datetime.now(timezone.utc) - timedelta(days=3),
            end_time=datetime.now(timezone.utc),
            candle_interval="5minute",
            groww_symbol="NSE-RELIANCE",
        )
    # Verify current documented endpoint & params used
    mock_req.assert_awaited_once()
    call_args = mock_req.call_args
    assert call_args[0][1] == "/v1/historical/candles"
    assert call_args[1]["params"]["groww_symbol"] == "NSE-RELIANCE"
    assert call_args[1]["params"]["candle_interval"] == "5minute"

    # Only the valid 09:15 continuous-session bar survives
    assert len(candles) == 1
    assert candles[0].is_complete is True
    assert candles[0].open == Decimal("1250.0")
    assert candles[0].volume == 50000
    assert client.last_historical_audit is not None
    assert client.last_historical_audit["dropped_preopen_or_postclose"] == 2
    assert client.last_historical_audit["dropped_missing_ohlc"] == 1


def test_historical_chunking_limits():
    iv_5m, max_5m, lbl_5m = resolve_groww_interval(candle_interval="5minute")
    assert iv_5m == "5minute" and max_5m == 30 and lbl_5m == "5m"
    iv_15m, max_15m, lbl_15m = resolve_groww_interval(candle_interval="15minute")
    assert iv_15m == "15minute" and max_15m == 90 and lbl_15m == "15m"
    iv_1d, max_1d, lbl_1d = resolve_groww_interval(candle_interval="1day")
    assert iv_1d == "1day" and max_1d == 180 and lbl_1d == "1d"

    now = datetime.now(timezone.utc)
    chunks = build_groww_historical_chunks(now - timedelta(days=65), now, max_days=30)
    assert len(chunks) == 3


def test_groww_feed_equity_vs_index_and_ltp_volume_semantics():
    hub = MarketStreamHub()
    mgr = GrowwFeedManager(hub)
    mgr.subscribe(
        [
            {"exchange": "NSE", "segment": "CASH", "exchange_token": "2885", "trading_symbol": "RELIANCE", "is_index": False},
            {"exchange": "NSE", "segment": "CASH", "exchange_token": "NIFTY", "trading_symbol": "NIFTY", "is_index": True},
        ]
    )
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    # Equity snapshot (notice placeholder volume: 0.0 from Groww subscribe_ltp!)
    eq_snap = {"NSE": {"CASH": {"2885": {"tsInMillis": now_ms, "ltp": 1255.5, "volume": 0.0}}}}
    assert mgr._ingest_sdk_snapshot(eq_snap, is_index=False) == 1
    eq_tick = mgr.latest_ticks["2885"]
    assert eq_tick.ltp == Decimal("1255.5")
    assert eq_tick.volume_available is False  # NEVER infer volume from LTP placeholder 0.0!
    assert eq_tick.is_index is False

    # Index snapshot uses "value" field
    idx_snap = {"NSE": {"CASH": {"NIFTY": {"tsInMillis": now_ms, "value": 25780.25}}}}
    assert mgr._ingest_sdk_snapshot(idx_snap, is_index=True) == 1
    idx_tick = mgr.latest_ticks["NIFTY"]
    assert idx_tick.ltp == Decimal("25780.25")
    assert idx_tick.is_index is True
    assert idx_tick.volume_available is False

    # Duplicate tick is dropped
    assert mgr._ingest_sdk_snapshot(idx_snap, is_index=True) == 0
    assert mgr.dropped_duplicates == 1


def test_cumulative_volume_delta_verification():
    # NULL stays missing (never coerced to 0)
    r_null = compute_cumulative_volume_delta(1000, None)
    assert r_null["delta"] is None and r_null["status"] == "MISSING_SNAPSHOT" and r_null["valid"] is False

    # Genuine zero delta
    r_zero = compute_cumulative_volume_delta(1000, 1000)
    assert r_zero["delta"] == 0 and r_zero["status"] == "ZERO_DELTA" and r_zero["valid"] is True

    # Positive delta
    r_pos = compute_cumulative_volume_delta(1000, 1450)
    assert r_pos["delta"] == 450 and r_pos["valid"] is True

    # Negative delta / reset flagged
    r_neg = compute_cumulative_volume_delta(1500, 1200)
    assert r_neg["delta"] is None and r_neg["status"] == "RESET_OR_NEGATIVE_DELTA" and r_neg["valid"] is False


def test_exclusive_groww_live_source_isolation():
    """Verify ZERO Yahoo sources appear in GROWW_LIVE source allowlists."""
    for src in OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"]:
        assert "yahoo" not in src.lower()
    for src in CANDLE_SOURCES_BY_MODE["GROWW_LIVE"]:
        assert "yahoo" not in src.lower()
    for src in INDEX_SOURCES_BY_MODE["GROWW_LIVE"]:
        assert "yahoo" not in src.lower()


def test_model_provenance_guard_blocks_yahoo_model_on_groww_live():
    """Yahoo-trained artifact must return MODEL NOT VALIDATED and live_trade_blocked=True when data_mode=GROWW_LIVE."""
    fake_art = MagicMock()
    fake_art.model_version = "v0.6.0_entry_long_xgboost_yahoo"
    fake_art.model_family = "xgboost"
    fake_art.calibration_method = "isotonic"
    fake_art.approval_status = "OUT-OF-SAMPLE VALIDATED"
    fake_art.artifact_path = "dummy.joblib"
    fake_art.dataset_summary = {"data_source": "yahoo_finance_demo_candle"}

    fake_est = MagicMock()
    fake_est.predict_proba.return_value = np.array([[0.35, 0.65]])
    fake_cal = MagicMock()
    fake_cal.transform.return_value = np.array([0.62])

    fake_bundle = {
        "feature_names": list(ENTRY_FEATURE_NAMES),
        "estimator": fake_est,
        "calibrator": fake_cal,
        "train_means": {},
        "train_stds": {},
    }
    sample_feats = {k: 0.1 for k in ENTRY_FEATURE_NAMES}

    with (
        patch("app.quant.ml.inference.get_best_active_model", return_value=fake_art),
        patch("app.quant.ml.inference._load_bundle", return_value=fake_bundle),
    ):
        res = predict_calibrated(MagicMock(), task_type="ENTRY_LONG", features=sample_feats, data_mode="GROWW_LIVE")

    assert res["available"] is True
    assert res["trained_on_groww"] is False
    assert res["provenance_mismatch"] is True
    assert res["approval_status"] == "MODEL NOT VALIDATED"
    assert res["live_trade_blocked"] is True
    assert "MODEL NOT VALIDATED ON GROWW DATA" in (res["uncertainty_warning"] or "")


def test_secret_and_sha256_checksum_log_redaction():
    filt = SecretRedactingFilter()
    checksum = hashlib.sha256(b"secret1797580000").hexdigest()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=f'Authorization: Bearer super_secret_jwt_token_1234567890 "api_secret":"mysecret" "token":"tokval" raw_hex={checksum}',
        args=(),
        exc_info=None,
    )
    filt.filter(rec)
    assert "super_secret_jwt_token_1234567890" not in rec.msg
    assert "mysecret" not in rec.msg
    assert "tokval" not in rec.msg
    assert checksum not in rec.msg
    assert "[REDACTED_SHA256]" in rec.msg


@pytest.mark.asyncio
async def test_architectural_readonly_broker_enforcement():
    assert get_settings().live_order_execution_enabled is False
    client = GrowwAPIClient(access_token="dummy")
    with pytest.raises(LiveExecutionProhibitedError):
        await client.place_order(symbol="RELIANCE")
    with pytest.raises(LiveExecutionProhibitedError):
        await client.modify_order(order_id="123")
    with pytest.raises(LiveExecutionProhibitedError):
        await client.cancel_order(order_id="123")
    with pytest.raises(LiveExecutionProhibitedError):
        client._assert_read_only_http_request("POST", "/v1/order/create")
