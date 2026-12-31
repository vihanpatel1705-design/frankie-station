from django.db import migrations


def convert_sauces_and_chutneys_to_kg(apps, schema_editor):
    """Convert all Sauces & Chutneys stock, recipe BOMs, and active order payloads from ml to kg."""
    Ingredient = apps.get_model('pos', 'Ingredient')
    RecipeItem = apps.get_model('pos', 'RecipeItem')
    Order = apps.get_model('pos', 'Order')

    sauce_ings = list(
        Ingredient.objects.filter(category__iexact='Sauces & Chutneys')
    )
    converted_ids = set()

    for ing in sauce_ings:
        if (ing.unit or '').strip().lower() != 'ml':
            continue
        ing.unit = 'kg'
        ing.current_stock = round(float(ing.current_stock or 0.0) / 1000.0, 4)
        ing.target_stock = round(float(ing.target_stock or 0.0) / 1000.0, 4)
        ing.min_alert = round(float(ing.min_alert or 0.0) / 1000.0, 4)
        ing.cost_per_unit = round(float(ing.cost_per_unit or 0.0) * 1000.0, 4)
        ing.save(update_fields=['unit', 'current_stock', 'target_stock', 'min_alert', 'cost_per_unit'])
        converted_ids.add(ing.id)

    if not converted_ids:
        return

    for ri in RecipeItem.objects.filter(ingredient_id__in=converted_ids):
        ri.quantity = round(float(ri.quantity or 0.0) / 1000.0, 4)
        ri.save(update_fields=['quantity'])

    str_ids = {str(iid) for iid in converted_ids}
    for ord_obj in Order.objects.exclude(deducted_payload={}):
        payload = ord_obj.deducted_payload or {}
        if not isinstance(payload, dict):
            continue
        changed = False
        new_payload = dict(payload)
        for key in list(new_payload.keys()):
            if key in str_ids and new_payload[key] is not None:
                new_payload[key] = round(float(new_payload[key]) / 1000.0, 4)
                changed = True
        if changed:
            ord_obj.deducted_payload = new_payload
            ord_obj.save(update_fields=['deducted_payload'])


class Migration(migrations.Migration):

    dependencies = [
        ('pos', '0007_stationmeta_sync_epoch'),
    ]

    operations = [
        migrations.RunPython(
            convert_sauces_and_chutneys_to_kg,
            migrations.RunPython.noop,
        ),
    ]
