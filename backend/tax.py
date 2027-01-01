"""Tax on realized trades and dividends, one calculation for the overview, the yearly view and the sale calculator. The rules are
data: tax-profiles/<country>/<year>.json, see docs/tax-profiles.md. `cfg` holds the user's answers (tax_settings.load()).
Every amount comes in the currency of the profile, converted by whoever calls (tax_settings.bookings); a sale or dividend marked
`no_rate` could not be, it is named and counts for nothing.
The phone's side is frontend/src/local/taxRules.js, keep both in sync; both are checked against tests/tax_cases.json."""
import calendar
import math
import os
import re

import tax_profiles
from tax_profiles import DIR, _read
from trade_history import parse_date

OTHER = "other"   # the pot whose losses count against everything, and the kind of a paper nothing is known about


def r2(v):
    """Cents, half a cent upwards. Not round(): the phone has to come to the same cent."""
    return v if v != v else math.floor(v * 100 + 0.5 + 1e-7) / 100


# ---------------------------------------------------------------- profiles

PAPERS = _read(os.path.join(DIR, "papers.json"))


def countries():
    return sorted(tax_profiles.in_use())


def profiles(country):
    """All profiles of a country, oldest first."""
    return [p for _, p in tax_profiles.in_use()[country].values()]


def profile(country, year):
    """The rules of a year. Before the first profile the first one counts."""
    known = profiles(country)
    return next((p for p in reversed(known) if p["from_year"] <= year), known[0])


def rules_of(p, year):
    """The year whose rules are really used: another one than `year` where no profile was checked for it."""
    return min(max(year, p["from_year"]), p["checked_until"])


def rate(p, cfg):
    """The whole rate as a share, or None while the user has not named a personal one. Not for a scale."""
    rules = p["rate"]
    income = cfg.get("rate") if rules["income"].get("ask") else rules["income"]["value"]
    if income is None:
        return None
    state = rules.get("church", {}).get(cfg.get("church"))
    church = state["value"] / 100 if state else 0
    income = income / 100
    if church and rules["church_lowers_income_tax"]["value"]:
        income = income / (1 + income * church)
    return income * (1 + rules.get("surcharge", {}).get("value", 0) / 100 + church)


def percent(share):
    return None if share is None else math.floor(share * 1e6 + 0.5) / 1e4


def scale(p):
    """[(from this amount, percent)] of a country whose rate rises with the amount, else None."""
    steps = p["rate"].get("scale")
    return steps and sorted((int(k), v["value"]) for k, v in steps.items())


def tax_on(p, cfg, amount):
    """The tax on a year's taxable amount, or None without a rate."""
    steps = scale(p)
    if not steps:
        share = rate(p, cfg)
        return None if share is None else r2(amount * share)
    total = 0.0
    for (start, pct), (end, _) in zip(steps, [*steps[1:], (math.inf, 0)]):
        total += max(0.0, min(amount, end) - start) * pct / 100
    return r2(total)


def rate_percent(p, cfg, amount=0.0, tax=0.0):
    """The rate in percent. Of a scale the share really paid on the amount, for nothing its first step."""
    steps = scale(p)
    if not steps:
        return percent(rate(p, cfg))
    return percent(tax / amount) if amount > 0 else steps[0][1]


def basis(p):
    """How the country calculates, in a form the interface can put into words."""
    steps = scale(p)
    return {"order": p["sale_order"]["value"], "fees": p.get("fees_count", {}).get("value", True), "loss_years": p.get("loss_years", {}).get("value"),
            "bank_pots": p.get("bank_pots", {}).get("value", False), "allowance": "allowance" in p, "rate_to": steps[-1][1] if steps else None,
            "gains_free": all(k.get("gains_free", {}).get("value") == 100 for k in p["kinds"].values())}


def allowance(p, cfg):
    """What the user set, but in years with a lower legal amount not more than that. Without a setting the amount for one person."""
    legal, own, newest = p.get("allowance"), cfg.get("allowance"), profiles(p["country"])[-1].get("allowance")
    if not legal:
        return 0.0
    if own is None:
        return legal["single"]["value"]
    who = "single" if not newest or own <= newest["single"]["value"] else "joint"
    return min(own, legal[who]["value"]) if newest and legal[who]["value"] < newest[who]["value"] else own


# ---------------------------------------------------------------- kinds of papers

def kind_of(isin, name, chosen=None):
    """(kind, who says so): "user", "name" for a suggestion, or "unclear", which is calculated without any exemption."""
    if (chosen or {}).get(isin):
        return chosen[isin], "user"
    text = f" {re.sub('[^A-Z0-9&]+', ' ', str(name or '').upper()).strip()} "

    def has(group):
        return any(w in text for w in PAPERS["words"][group])

    if isin in PAPERS["private_sale"]:
        return "private_sale", "name"
    for kind in (OTHER, "real_estate_fund", "mixed_fund"):
        if has(kind):
            return kind, "name"
    if has("unclear"):
        return OTHER, "unclear"
    if has("fund"):
        return (OTHER, "name") if has("other_fund") else ("equity_fund", "name") if has("equity_fund") else (OTHER, "unclear")
    if str(isin or "").upper().startswith(("IE", "LU")) and not has("company"):
        return OTHER, "unclear"     # most funds come from there, but also a few companies
    return "stock", "name"


# ---------------------------------------------------------------- calculation

def _held_longer(bought, sold, years):
    last = calendar.monthrange(bought.year + years, bought.month)[1]
    return sold > bought.replace(year=bought.year + years, day=min(bought.day, last))


def _alike(p):
    """Whether the kind of a paper makes no difference in this country: then an unclear one is no problem."""
    kinds = [{k: v["value"] for k, v in kind.items()} for kind in p["kinds"].values()]
    return all(k == kinds[0] for k in kinds)


def kind_in(p, cfg, isin, name):
    """(kind, who says so) by the rules of the profile."""
    kind, by = kind_of(isin, (cfg.get("names") or {}).get(isin) or name, cfg.get("kinds"))
    if kind not in p["kinds"]:
        return OTHER, "unclear"
    return kind, "name" if by == "unclear" and _alike(p) else by


def old_until(p, cfg, item):
    """The day before which a purchase of this paper is tax-free, or None."""
    before = p["kinds"][kind_in(p, cfg, item.get("isin"), item.get("name"))[0]].get("free_if_bought_before")
    return before and parse_date(before["value"])


def _taxed(cfg, item, amount, dividend=False):
    """(pot, the part of the amount that counts for tax, kind, who says so). Pot None: a private sale, not in this calculation."""
    day = parse_date(item.get("date" if dividend else "sell_date") or "")
    p = profile(cfg["country"], day.year)
    kind, by = kind_in(p, cfg, item.get("isin"), item.get("name"))
    rules = p["kinds"][kind]
    if dividend:
        return p["dividends"]["pot"]["value"], r2(amount * (100 - rules["dividends_free"]["value"]) / 100), kind, by
    if rules["pot"]["value"] is None:
        return None, 0.0, kind, by
    free, before = rules["gains_free"]["value"], rules.get("free_if_bought_before")
    bought = parse_date(item.get("buy_date") or "")
    if before and 1 < bought.year and bought < parse_date(before["value"]):
        free = 100
    return rules["pot"]["value"], r2(amount * (100 - free) / 100), kind, by


def _usable(p, year, carry):
    """The losses {pot: [(year, amount)]} that still count in `year`."""
    keep = p.get("loss_years", {}).get("value")
    return {k: [(y, v) for y, v in losses if v > 0 and (keep is None or year - y <= keep)] for k, losses in carry.items()}


def _sums(carry):
    return {k: r2(sum(v for _, v in losses)) for k, losses in carry.items()}


def _settle(p, year, now, carry):
    """One year's pots in the order of the tax office: this year's losses first, then those of earlier years, each time every pot against
    itself before it goes against the others. `now` {pot: (gains, losses)}, losses positive; `carry` {pot: [(year, loss)]}, oldest first.
    Gives what is left to tax and the pots as they go into the next year."""
    pots = p["pots"]
    left = {k: r2(max(0.0, now[k][0] - now[k][1])) if k in now else 0.0 for k in pots}
    new = {k: [(year, r2(max(0.0, now[k][1] - now[k][0])))] if k in now else [] for k in pots}
    old = _usable(p, year, {**{k: [] for k in pots}, **carry})
    before = r2(sum(_sums(old).values()))
    limit = {k: {own: r2(left[k] * pots[own]["others_percent"]["value"] / 100) if "others_percent" in pots[own] else left[k] for own in pots} for k in pots}

    def use(losses, own, pot):
        for i, (y, loss) in enumerate(losses[own]):
            used = min(loss, left[pot]) if own == pot else min(loss, left[pot], limit[pot][own])
            losses[own][i] = (y, r2(loss - used))
            left[pot] = r2(left[pot] - used)
            if own != pot:
                limit[pot][own] = r2(limit[pot][own] - used)

    everywhere = [OTHER, *(k for k in pots if k != OTHER)]
    for losses in (new, old):
        for pot in everywhere:
            use(losses, pot, pot)
        for own in everywhere:
            for pot in everywhere:
                if own != pot and pots[own]["losses_against"]["value"] == "all":
                    use(losses, own, pot)
    after = _usable(p, year + 1, {k: [*old[k], *new.get(k, [])] for k in old})
    return {"left": r2(sum(left.values())), "new": _sums(new), "carry": after, "before": before, "used": r2(before - sum(_sums(old).values()))}


def _add(pots, pot, taxed):
    gains, losses = pots.get(pot, (0.0, 0.0))
    pots[pot] = (gains + taxed, losses) if taxed > 0 else (gains, losses - taxed)


def yearly(closed, cfg, paid=None, dividends=(), include=None):
    """Per year, oldest first: gains and losses of the sales as they were, the pots over all brokers with the loss carried from year
    to year, allowance and estimated tax. Each bank only knows its own pots (`bank_pots`: what it still holds at the end of the year).
    `include` is a year that gets a row even without a booking in it. `dividends`: [{date, isin, name, broker, amount}] before tax."""
    years = {}

    def year(y):
        return years.setdefault(y, {"brokers": {}, "banks": {}, "pots": {}, "taxed": 0.0, "dividends": 0.0, "private": 0.0, "early": 0,
                                    "unclear": set(), "no_cost": 0, "no_rate": []})

    def broker(y, c):
        return y["brokers"].setdefault(c.get("broker") or "?", {"gains": 0.0, "losses": 0.0, "trades": 0, "dividends": 0.0})

    def book(y, c, amount, dividend):
        pot, taxed, kind, by = _taxed(cfg, c, amount, dividend)
        if by == "unclear":
            y["unclear"].add(c.get("isin") or c.get("name"))
        if pot is not None:
            y["taxed"] += taxed
            _add(y["pots"], pot, taxed)
            _add(y["banks"].setdefault(c.get("broker") or "?", {}), pot, taxed)
        return pot, kind

    if include:
        year(int(include))
    for c in closed:
        sold = parse_date(c.get("sell_date", ""))
        if c.get("no_rate"):
            year(sold.year)["no_rate"].append({"name": c.get("name"), "date": c.get("sell_date")})
            continue
        if c.get("realized_profit") is None:
            year(sold.year)["no_cost"] += 1
            continue
        y = year(sold.year)
        b = broker(y, c)
        b["trades"] += 1
        profit = r2(c["realized_profit"] + (c.get("taxes") or 0.0))      # a sale pays out less by the tax, but that is no loss
        pot, kind = book(y, c, profit, False)
        if pot is None:
            y["private"] += profit
            after = profile(cfg["country"], sold.year)["kinds"][kind]["free_after_years"]["value"]
            bought = parse_date(c.get("buy_date") or "")
            y["early"] += bought.year == 1 or not _held_longer(bought, sold, after)
        else:
            b["gains" if profit > 0 else "losses"] += profit
    for d in dividends:
        y = year(parse_date(d["date"]).year)
        if d.get("no_rate"):
            y["no_rate"].append({"name": d.get("name"), "date": d["date"]})
            continue
        broker(y, d)["dividends"] += d["amount"]
        y["dividends"] += d["amount"]
        book(y, d, d["amount"], True)

    out, carry, banks = [], {}, {}
    for n in sorted(years):
        y, p = years[n], profile(cfg["country"], n)
        brokers = {k: {"gains": r2(v["gains"]), "losses": r2(v["losses"]), "net": r2(v["gains"] + v["losses"]), "trades": v["trades"],
                       "dividends": r2(v["dividends"])} for k, v in y["brokers"].items()}
        gains, losses = sum(v["gains"] for v in brokers.values()), sum(v["losses"] for v in brokers.values())
        done = _settle(p, n, y["pots"], carry)
        for bank in {**banks, **y["banks"]} if p.get("bank_pots", {}).get("value") else ():
            banks[bank] = _settle(p, n, y["banks"].get(bank, {}), banks.get(bank, {}))["carry"]
        carry, pots, bank_pots = done["carry"], _sums(done["carry"]), {k: _sums(v) for k, v in banks.items()}
        full, kept = allowance(p, cfg), (paid or {}).get(str(n), 0.0)
        used = r2(min(full, done["left"]))
        taxable = r2(done["left"] - used)
        due = tax_on(p, cfg, taxable)
        out.append({"year": str(n), "brokers": brokers, "gains": r2(gains), "losses": r2(losses), "net": r2(gains + losses),
                    "dividends": r2(y["dividends"]), "exempt": r2(gains + losses + y["dividends"] - y["taxed"]),
                    "offset": r2(sum(v[1] for v in y["pots"].values()) - sum(done["new"].values())),
                    "carry_in": done["before"], "carry_used": done["used"], "carry_out": r2(sum(pots.values())), "pots": pots,
                    "bank_pots": {k: v for k, v in bank_pots.items() if any(v.values())},
                    "allowance": full, "allowance_used": used, "taxable": taxable, "tax_due": due,
                    "tax_paid": None if kept is None else r2(kept), "rate_percent": rate_percent(p, cfg, taxable, due),
                    "rules_year": rules_of(p, n), "private_sales": r2(y["private"]), "private_early": y["early"],
                    "unclear": len(y["unclear"]), "no_cost": y["no_cost"], **({"no_rate": y["no_rate"]} if y["no_rate"] else {})})
    return out


def summary(closed, cfg, year, dividends=()):
    """One year as the overview shows it, with the losses of earlier years taken into account."""
    row = next(y for y in yearly(closed, cfg, None, dividends, year) if y["year"] == str(year))
    total, used = row["allowance"], row["allowance_used"]
    sales = [c for c in closed if parse_date(c.get("sell_date", "")).year == year]
    return {
        "year": year,
        "allowance_total": total,
        "allowance_used": used,
        "allowance_remaining": r2(total - used),
        "allowance_percent": r2(used / total * 100) if total > 0 else 0.0,
        "realized_gains_ytd": row["gains"],
        "realized_losses_ytd": abs(row["losses"]),
        "net_realized_ytd": row["net"],
        "dividends_ytd": row["dividends"],
        "exempt_ytd": row["exempt"],
        "taxable_ytd": row["taxable"],
        "tax_rate_percent": row["rate_percent"],
        "estimated_tax_paid": row["tax_due"],
        "loss_carry_in": row["carry_in"],
        "loss_carry_used": row["carry_used"],
        "loss_carryforward": row["carry_out"],
        "loss_pots": row["pots"],
        "rules_year": row["rules_year"],
        "unclear": row["unclear"],
        "no_cost": row["no_cost"],
        **({"no_rate": row["no_rate"]} if "no_rate" in row else {}),
        "private_early": row["private_early"],
        "missing": profile(cfg["country"], year)["missing"],
        "trades_count_ytd": len(sales),
        "closed_trades_ytd": sales,
    }


def sale(closed, cfg, day, paper, lots, shares, price, dividends=()):
    """What selling `shares` of a paper on `day` changes in that year's tax. `lots` [(bought, shares, cost per share)], oldest first.
    A cost or price of None has no rate of its day: then there is no gain and no tax to name, only `no_rate`."""
    rest, new, used = shares, [], []
    for lot in lots:
        if rest > 1e-9 and lot[1] > 0:
            used.append(lot)
            rest -= lot[1]
    if price is None or any(cost is None for _, _, cost in used):
        p = profile(cfg["country"], parse_date(day).year)
        kind, by = kind_in(p, cfg, paper.get("isin"), paper.get("name"))
        return {"proceeds": None if price is None else r2(shares * price), "kind": kind, "kind_by": by, "missing": p["missing"],
                "no_rate": [{"name": paper.get("name"), "date": bought} for bought, _, cost in used if cost is None] or [{"name": paper.get("name"), "date": day}]}
    rest = shares
    for bought, held, cost in lots:
        n = min(held, rest)
        if n > 0:
            new.append({**paper, "buy_date": bought, "sell_date": day, "realized_profit": r2(r2(n * price) - r2(n * cost))})
            rest -= n
    year = parse_date(day).year
    was, now = (next(y for y in yearly(c, cfg, None, dividends, year) if y["year"] == str(year)) for c in (closed, [*closed, *new]))
    gain = r2(sum(c["realized_profit"] for c in new))
    parts = [_taxed(cfg, c, c["realized_profit"]) for c in new]
    counts = r2(sum(taxed for _, taxed, _, _ in parts))
    p = profile(cfg["country"], year)
    kind, by = kind_in(p, cfg, paper.get("isin"), paper.get("name"))
    taxable = r2(max(0.0, now["taxable"] - was["taxable"]))
    allowed = r2(max(0.0, now["allowance_used"] - was["allowance_used"]))
    tax, proceeds = tax_on(p, cfg, taxable), r2(shares * price)
    if scale(p):                        # the next euros are taxed at the end of the scale, not from its beginning
        tax = r2(max(0.0, now["tax_due"] - was["tax_due"]))
    return {
        "proceeds": proceeds,
        "cost_basis": r2(proceeds - gain),
        "capital_gain": gain,
        "exempt": r2(gain - counts),
        "allowance_remaining_before": r2(was["allowance"] - was["allowance_used"]),
        "loss_applied": r2(max(0.0, counts - allowed - taxable)) if counts > 0 else 0.0,
        "allowance_applied": allowed,
        "taxable_gain": taxable,
        "estimated_tax": tax,
        "net_proceeds": None if tax is None else r2(proceeds - tax),
        "effective_tax_percent": None if tax is None else r2(tax / gain * 100) if gain > 0 else 0.0,
        "allowance_remaining_after": r2(now["allowance"] - now["allowance_used"]),
        "tax_rate_percent": rate_percent(p, cfg, taxable, tax),
        "kind": kind,
        "kind_by": by,
        "private_sale": bool(parts) and parts[0][0] is None,
        "private_early": now["private_early"] - was["private_early"],
        "missing": p["missing"],
    }
