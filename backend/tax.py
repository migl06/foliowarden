"""German capital gains tax on realized trades, one calculation for the overview, the yearly view and the sale calculator.
The phone's side is frontend/src/local/tax.js; both are checked against tests/tax_cases.json."""
from trade_history import parse_date

RATE = 0.26375  # 25 % KapESt + 5.5 % Soli


def yearly(closed, allowance, paid=None, include=None):
    """Per year, oldest first: what was gained and lost, netted over all brokers, the loss carried from year to year,
    allowance and estimated tax. `include` is a year that gets a row even without a sale in it."""
    years = {str(include): {}} if include else {}
    for c in closed:
        if c.get("realized_profit") is None:
            continue
        y = str(parse_date(c.get("sell_date", "")).year)
        b = years.setdefault(y, {}).setdefault(c.get("broker") or "?", {"gains": 0.0, "losses": 0.0, "trades": 0})
        profit = c["realized_profit"]
        b["gains" if profit > 0 else "losses"] += profit
        b["trades"] += 1
    out, carry = [], 0.0
    for y in sorted(years):
        brokers = {k: {"gains": round(v["gains"], 2), "losses": round(v["losses"], 2),
                       "net": round(v["gains"] + v["losses"], 2), "trades": v["trades"]} for k, v in years[y].items()}
        gains = sum(v["gains"] for v in brokers.values())
        losses = sum(v["losses"] for v in brokers.values())
        net = gains + losses
        used_carry = min(carry, net) if net > 0 else 0.0   # earlier-year loss carryforward eats this year's gain
        taxable = max(0.0, net - used_carry - allowance)
        new_carry = carry - used_carry + (-net if net < 0 else 0.0)
        out.append({"year": y, "brokers": brokers, "gains": round(gains, 2), "losses": round(losses, 2), "net": round(net, 2),
                    "offset": round(min(gains, -losses), 2), "carry_in": round(carry, 2), "carry_used": round(used_carry, 2),
                    "carry_out": round(new_carry, 2), "allowance": allowance, "taxable": round(taxable, 2),
                    "tax_due": round(taxable * RATE, 2), "tax_paid": round((paid or {}).get(y, 0.0), 2)})
        carry = new_carry
    return out


def summary(closed, allowance, year):
    """One year as the overview shows it, with the losses of earlier years taken into account."""
    row = next(y for y in yearly(closed, allowance, include=year) if y["year"] == str(year))
    used = round(min(allowance, max(0.0, row["net"] - row["carry_used"])), 2)
    sales = [c for c in closed if parse_date(c.get("sell_date", "")).year == year]
    return {
        "year": year,
        "allowance_total": allowance,
        "allowance_used": used,
        "allowance_remaining": round(max(0.0, allowance - used), 2),
        "allowance_percent": round(used / allowance * 100, 2) if allowance > 0 else 0.0,
        "realized_gains_ytd": row["gains"],
        "realized_losses_ytd": abs(row["losses"]),
        "net_realized_ytd": row["net"],
        "tax_rate_percent": RATE * 100,
        "estimated_tax_paid": row["tax_due"],
        "loss_carry_in": row["carry_in"],
        "loss_carry_used": row["carry_used"],
        "loss_carryforward": row["carry_out"],
        "trades_count_ytd": len(sales),
        "closed_trades_ytd": sales,
    }
