import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook

@pytest.fixture
def tenant_ctx():
    return {"tenant_id": "shopee_br_001", "access_token": "test_token_123"}

def test_sync_kit_inventory_deduction_logic(tenant_ctx):
    """Test inventory deduction logic with kit and non-kit SKUs."""
    payload = {
        "order_sn": "240512ABC12345",
        "item_id": 987654321,
        "is_kit_sku": True
    }
    result = execute_action("sync_kit_inventory_deduction", payload, tenant_ctx)
    
    assert result["action"] == "sync_kit_inventory_deduction"
    assert result["deduction_processed"] is True
    assert result["kit_components"] == ["SKU-A", "SKU-B"]
    
    # Test non-kit
    payload["is_kit_sku"] = False
    result_non_kit = execute_action("sync_kit_inventory_deduction", payload, tenant_ctx)
    assert result_non_kit["deduction_processed"] is False
    assert result_non_kit["kit_components"] == []

def test_financial_actions_edge_cases(tenant_ctx):
    """Test margin calculation and ROAS audit with B2B edge cases."""
    # Test Margin Calculation
    payload = {
        "price": 100.0,
        "commission_rate": 0.14,
        "shipping_program_fee": 0.06,
        "fixed_fee_brl": 3.0,
        "ad_spend_allocation": 10.0
    }
    margin = execute_action("calculate_net_payout_margin", payload, tenant_ctx)
    # 100 - (100 * 0.20) - 3 - 10 = 67.0
    assert margin["data"]["net_payout"] == 67.0
    assert margin["data"]["margin_pct"] == 67.0

    # Test ROAS Audit (Fail case)
    roas_fail = execute_action("audit_ad_roas_breakeven", {"price": 100.0, "ad_spend_allocation": 50.0}, tenant_ctx)
    assert roas_fail["roas"] == 2.0
    assert roas_fail["status"] == "FAIL"
    assert roas_fail["breakeven_met"] is False

def test_handle_webhook_integration(tenant_ctx):
    """Test webhook classification and routing."""
    payload = {"order_amount": 200.0, "commission_rate": 0.10}
    
    # Test valid event
    response = handle_webhook("order.paid", payload, tenant_ctx)
    assert response["handled"] is True
    assert response["event_type"] == "order.paid"
    assert "output" in response
    assert response["output"]["action"] == "calculate_net_payout_margin"
    
    # Test unhandled event
    unknown = handle_webhook("shop.update", {}, tenant_ctx)
    assert unknown["handled"] is False
    assert unknown["output"] == {"alert": "UNHANDLED_EVENT"}

def test_boundary_and_invalid_values(tenant_ctx):
    """Test resilience against zero, negative, and malformed inputs."""
    # Zero price handling
    zero_payload = {"price": 0.0, "ad_spend_allocation": 0.0}
    res = execute_action("calculate_net_payout_margin", zero_payload, tenant_ctx)
    assert res["data"]["net_payout"] == -3.0
    assert res["data"]["margin_pct"] == 0.0
    
    # Invalid action
    invalid = execute_action("invalid_action", {}, tenant_ctx)
    assert invalid["status"] == "UNKNOWN_ACTION"
    
    # Malformed numeric input (should default to 0.00 via _to_dec)
    malformed = {"price": "abc", "ad_spend_allocation": None}
    res_malformed = execute_action("audit_ad_roas_breakeven", malformed, tenant_ctx)
    assert res_malformed["roas"] == 0.0
    assert res_malformed["status"] == "FAIL"

def test_roas_success_boundary(tenant_ctx):
    """Test ROAS boundary condition (exactly 3.0)."""
    # 300 revenue / 100 spend = 3.0
    payload = {"price": 300.0, "ad_spend_allocation": 100.0}
    res = execute_action("audit_ad_roas_breakeven", payload, tenant_ctx)
    assert res["roas"] == 3.0
    assert res["breakeven_met"] is True
    assert res["status"] == "PASS"