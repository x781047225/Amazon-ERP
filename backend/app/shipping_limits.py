"""Shared shipping-plan and packing limits for API and Excel imports."""
MAX_PLAN_ITEMS = 400
MAX_PACKING_BOXES = 400

MAX_BOX_WEIGHT_KG = 22.5


def overweight_error(boxes):
    invalid = []
    for index, box in enumerate(boxes, 1):
        weight = float(box.get('weight_kg') or 0)
        if weight > MAX_BOX_WEIGHT_KG:
            invalid.append(f"第{box.get('number', index)}箱 {weight} kg")
    if invalid:
        return '装箱单超重：' + '、'.join(invalid) + f'。单箱实重不能超过 {MAX_BOX_WEIGHT_KG} kg，请核对重量。'
