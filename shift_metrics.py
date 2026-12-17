"""Derive owner figures consistently from current and historical shift records."""


def fuel_sales_amount(litres, rate):
    # Positive millilitres times paise per litre, rounded half up.
    return (litres * rate + 500) // 1000


def shift_testing_litres(report, fuel):
    recorded = report["fuels"][fuel].get("testing_fuel")
    if recorded is not None:
        return recorded
    return sum(n.get("testing_fuel", 0) for n in report["nozzles"] if n["fuel"] == fuel)


def owner_metrics(payload):
    """Keep litres as meter movement for inventory. Use sold_litres for revenue."""
    fuels = {}
    for fuel, item in payload["fuels"].items():
        testing = shift_testing_litres(payload, fuel)
        sold = max(0, item["litres"] - testing)
        fuels[fuel] = dict(item, sold_litres=sold, testing_fuel=testing,
                           sales=fuel_sales_amount(sold, item["rate"]))
    sales = sum(item["sales"] for item in fuels.values())
    result = dict(payload, fuels=fuels, sales=sales, collection_difference=payload["collection_total"] - sales)
    if any(t.get("cash_from_count") for t in payload.get("tills", [])):
        result.update(expected=None, cash_difference=None, tills=[
            dict(t, expected=None, cash_difference=None) if t.get("cash_from_count") else t
            for t in payload["tills"]])
    return result
