def run(input):
    item_id = input.get("itemId") or input.get("item_id") or "ITEM-01"
    row = domain.inventory.read(item_id=item_id)
    empty = int(row.units) == 0
    return {"empty": empty, "units": int(row.units), "itemIds": [item_id] if empty else []}
