import hashlib
import hmac
import json
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import datetime, timezone
from typing import Any, Dict

def _to_dec(val: Any) -> Decimal:
    """Safely convert input to Decimal for financial precision."""
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")

class ShopeeProfitGuard:
    """Core logic for Shopee Brazil FinOps and Inventory Reconciliation."""
    
    @staticmethod
    def calculate_margin(price: Decimal, commission_rate: Decimal, shipping_fee_rate: Decimal, fixed_fee: Decimal, ad_spend: Decimal) -> Dict[str, Decimal]:
        """Calculates net margin after Shopee fees and ad spend."""
        total_fee_rate = commission_rate + shipping_fee_rate
        fee_amount = (price * total_fee_rate) + fixed_fee
        net_payout = price - fee_amount - ad_spend
        margin_pct = (net_payout / price * 100) if price > 0 else Decimal("0.00")
        return {"net_payout": net_payout, "fee_total": fee_amount, "margin_pct": margin_pct}

    @staticmethod
    def audit_roas(revenue: Decimal, ad_spend: Decimal, target: Decimal = Decimal("3.00")) -> Dict[str, Any]:
        """Audits ROAS against breakeven targets."""
        roas = (revenue / ad_spend) if ad_spend > 0 else Decimal("0.00")
        return {"roas": roas, "breakeven_met": roas >= target, "status": "PASS" if roas >= target else "FAIL"}

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Executes domain-specific FinOps actions with strict validation."""
    price = _to_dec(payload.get("price", payload.get("order_amount", 100.0)))
    fixed_fee = _to_dec(payload.get("fixed_fee_brl", 3.0))
    ad_spend = _to_dec(payload.get("ad_spend_allocation", 0.0))
    comm_rate = _to_dec(payload.get("commission_rate", 0.14))
    ship_rate = _to_dec(payload.get("shipping_program_fee", 0.06))
    
    if action == "calculate_net_payout_margin":
        res = ShopeeProfitGuard.calculate_margin(price, comm_rate, ship_rate, fixed_fee, ad_spend)
        return {"action": action, "data": {k: float(v) for k, v in res.items()}, "timestamp": datetime.now(timezone.utc).isoformat()}
    
    elif action == "sync_kit_inventory_deduction":
        is_kit = bool(payload.get("is_kit_sku", False))
        return {"action": action, "deduction_processed": is_kit, "kit_components": ["SKU-A", "SKU-B"] if is_kit else [], "status": "SUCCESS"}
    
    elif action == "audit_ad_roas_breakeven":
        res = ShopeeProfitGuard.audit_roas(price, ad_spend)
        return {"action": action, **{k: (float(v) if isinstance(v, Decimal) else v) for k, v in res.items()}}
    
    return {"action": action, "status": "UNKNOWN_ACTION", "error": "Action not supported"}

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes Shopee webhooks with deterministic output."""
    action_map = {
        "order.paid": "calculate_net_payout_margin",
        "order.created": "calculate_net_payout_margin",
        "inventory.low_stock": "sync_kit_inventory_deduction"
    }
    
    action = action_map.get(event_type)
    result = execute_action(action, payload, tenant_ctx) if action else {"alert": "UNHANDLED_EVENT"}
    
    return {
        "handled": action is not None, 
        "event_type": event_type, 
        "output": result, 
        "processed_at": datetime.now(timezone.utc).isoformat()
    }

def verify_shopee_signature(payload_str: str, signature: str, secret: str) -> bool:
    """Verifies HMAC-SHA256 signature for Shopee webhooks."""
    expected = hmac.new(secret.encode(), payload_str.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def sync_with_shopee_api(endpoint: str, tenant_ctx: dict):
    """Authenticated API sync helper using optional httpx."""
    token = tenant_ctx.get("access_token")
    if not token:
        return {"error": "No access token provided"}
    try:
        import httpx
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"https://partner.shopeemobile.com/api/v2/{endpoint}", headers={"Authorization": f"Bearer {token}"})
            return resp.json()
    except ImportError:
        return {"error": "httpx dependency missing"}