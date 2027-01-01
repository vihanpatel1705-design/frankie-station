import uuid

from django.db import transaction
from django.utils import timezone

from .catalog_data import sync_full_menu_into_pos_db
from .models import (
    CustomerFeedback,
    FrankieVariety,
    Ingredient,
    Order,
    OrderItem,
    RecipeItem,
    StationMeta,
    StockLog,
    format_num,
    round_half_up,
)


def build_deduction_text(deducted_pairs, prefix='Deducted'):
    parts = [f'{format_num(qty)}{ing.unit} {ing.name}' for ing, qty in deducted_pairs]
    return f'{prefix} ' + ', '.join(parts)


@transaction.atomic
def seed_demo_data(force=False):
    """Populate database with exact demo state matching Frankie Station POS screenshots."""
    if not force and Ingredient.objects.exists():
        return

    StockLog.objects.all().delete()
    CustomerFeedback.objects.all().delete()
    OrderItem.objects.all().delete()
    Order.objects.all().delete()
    RecipeItem.objects.all().delete()
    FrankieVariety.objects.all().delete()
    Ingredient.objects.all().delete()
    StationMeta.objects.all().delete()

    StationMeta.objects.create(
        wastage_loss=338.0,
        next_order_number=114,
        base_revenue=3581,
        base_orders=5,
        base_frankies=25,
        base_bestseller_name='Franki Station Special',
        base_bestseller_qty=13,
        sync_epoch=uuid.uuid4().hex[:12],
    )

    ing_specs = [
        ('Frankie Roti / Wrap', 'Roti', 'pcs', 169, 120, 20, 4.50, 'Shree Bakery', 1),
        ('Spiced Aloo Masala', 'Fillings & Protein', 'g', 4465, 6000, 1000, 0.12, 'In-House Kitchen', 2),
        ('Malai Paneer Cubes', 'Fillings & Protein', 'pcs', 1904, 3500, 500, 0.42, 'Amul Dairy Depot', 3),
        ('Processed Cheese (Grated)', 'Dairy & Cheese', 'ml', 1184, 2000, 300, 0.55, 'Amul Dairy Depot', 4),
        ('Eggless Garlic Mayo', 'Sauces & Chutneys', 'kg', 1.335, 2.5, 0.3, 280.0, 'Metro Wholesale', 5),
        ('Mint Coriander Chutney', 'Sauces & Chutneys', 'kg', 1.1, 1.6, 0.2, 200.0, 'In-House Kitchen', 6),
        ('Spicy Schezwan Sauce', 'Sauces & Chutneys', 'kg', 1.41, 2.0, 0.3, 240.0, 'Metro Wholesale', 7),
        ('Shredded Cabbage & Onion', 'Veggies & Produce', 'pcs', 3560, 5000, 500, 0.06, 'Local Mandi', 8),
        ('Signature Frankie Masala', 'Spices & Butter', 'g', 685, 1000, 150, 0.45, 'Spice Bazaar', 9),
        ('Salted Butter', 'Dairy & Cheese', 'g', 922, 2000, 200, 0.44, 'Amul Dairy Depot', 10),
    ]

    ings = {}
    for name, cat, unit, cur, tgt, min_al, cost, sup, order_idx in ing_specs:
        ings[name] = Ingredient.objects.create(
            name=name,
            category=cat,
            unit=unit,
            current_stock=cur,
            target_stock=tgt,
            min_alert=min_al,
            cost_per_unit=cost,
            supplier=sup,
            display_order=order_idx,
        )

    varieties_spec = [
        (
            'Classic Veg Aloo Frankie',
            'Veg',
            70,
            [
                ('Frankie Roti / Wrap', 1),
                ('Spiced Aloo Masala', 112),
                ('Shredded Cabbage & Onion', 45),
                ('Mint Coriander Chutney', 0.02),
                ('Signature Frankie Masala', 3),
                ('Salted Butter', 5),
                ('Eggless Garlic Mayo', 0.015),
            ],
        ),
        (
            'Schezwan Paneer Frankie',
            'Paneer & Cheese',
            120,
            [
                ('Frankie Roti / Wrap', 1),
                ('Malai Paneer Cubes', 82),
                ('Spicy Schezwan Sauce', 0.044),
                ('Shredded Cabbage & Onion', 45),
                ('Mint Coriander Chutney', 0.02),
                ('Signature Frankie Masala', 5),
                ('Salted Butter', 5),
            ],
        ),
        (
            'Cheese Mayo Veg Frankie',
            'Paneer & Cheese',
            100,
            [
                ('Frankie Roti / Wrap', 1),
                ('Spiced Aloo Masala', 111),
                ('Processed Cheese (Grated)', 30),
                ('Eggless Garlic Mayo', 0.025),
                ('Shredded Cabbage & Onion', 35),
                ('Mint Coriander Chutney', 0.025),
                ('Signature Frankie Masala', 5),
                ('Salted Butter', 5),
            ],
        ),
        (
            'Tandoori Aloo Tikki Frankie',
            'Veg',
            85,
            [
                ('Frankie Roti / Wrap', 1),
                ('Spiced Aloo Masala', 120),
                ('Eggless Garlic Mayo', 0.025),
                ('Mint Coriander Chutney', 0.02),
                ('Shredded Cabbage & Onion', 40),
                ('Signature Frankie Masala', 4),
                ('Salted Butter', 5),
                ('Spicy Schezwan Sauce', 0.015),
            ],
        ),
        (
            'Classic Chesse Overload Frankie',
            'Paneer & Cheese',
            110,
            [
                ('Frankie Roti / Wrap', 1),
                ('Processed Cheese (Grated)', 16),
                ('Shredded Cabbage & Onion', 40),
                ('Signature Frankie Masala', 5),
            ],
        ),
        (
            'Franki Station Special',
            'Special',
            150,
            [
                ('Frankie Roti / Wrap', 1),
                ('Malai Paneer Cubes', 18),
                ('Processed Cheese (Grated)', 16),
                ('Shredded Cabbage & Onion', 45),
                ('Signature Frankie Masala', 7),
            ],
        ),
        (
            'Classic Veg Frankie',
            'Veg',
            110,
            [
                ('Spiced Aloo Masala', 1),
                ('Signature Frankie Masala', 2),
                ('Salted Butter', 1),
            ],
        ),
    ]

    varieties = {}
    for v_idx, (v_name, v_cat, v_price, bom_list) in enumerate(varieties_spec, start=1):
        v = FrankieVariety.objects.create(
            name=v_name,
            category=v_cat,
            selling_price=v_price,
            display_order=v_idx,
        )
        varieties[v_name] = v
        for r_idx, (ing_name, qty) in enumerate(bom_list, start=1):
            RecipeItem.objects.create(
                frankie=v,
                ingredient=ings[ing_name],
                quantity=qty,
                display_order=r_idx,
            )

    def create_seeded_order(num, otype, time_lbl, status, items_list, note=''):
        subtotal = sum(varieties[n].selling_price * q for n, q in items_list)
        gst = round_half_up(subtotal * 0.05)
        total = subtotal + gst

        deducted_ordered = []
        deducted_by_id = {}
        for v_name, q in items_list:
            v = varieties[v_name]
            for ri in v.recipe_items.select_related('ingredient').order_by('display_order', 'id'):
                amt = ri.quantity * q
                iid = str(ri.ingredient_id)
                if iid not in deducted_by_id:
                    deducted_by_id[iid] = 0.0
                    deducted_ordered.append(ri.ingredient)
                deducted_by_id[iid] += amt

        tracker_step = 5 if status == 'Completed' else 1
        order = Order.objects.create(
            order_number=num,
            order_type=otype,
            customer_note=note,
            order_date=timezone.localdate(),
            time_label=time_lbl,
            subtotal=subtotal,
            gst=gst,
            total=total,
            status=status,
            tracker_step=tracker_step,
            deducted_payload=deducted_by_id,
        )
        for v_name, q in items_list:
            v = varieties[v_name]
            OrderItem.objects.create(
                order=order,
                frankie=v,
                frankie_name=v.name,
                unit_price=v.selling_price,
                quantity=q,
                line_total=v.selling_price * q,
            )
        pairs = [(ing, deducted_by_id[str(ing.id)]) for ing in deducted_ordered]
        StockLog.objects.create(
            log_type='Order',
            title=f'Order #{num} Placed',
            description=build_deduction_text(pairs, 'Deducted'),
            time_label=time_lbl,
            order_number=num,
            customer_label=order.customer_display_name,
        )
        return order

    # Seed chronological orders #107 .. #113 + 1 wastage log matching screenshots 1, 2, 12
    create_seeded_order(
        107,
        'Takeaway / Parcel',
        '10:46 am',
        'Completed',
        [('Classic Veg Frankie', 1)],
    )
    StockLog.objects.create(
        log_type='Waste',
        title='Daily Prep Wastage Logged',
        description='Logged spoilage & variance across kitchen prep (Loss: ₹338)',
        time_label='10:18 am',
        cost_impact=338.0,
    )
    create_seeded_order(
        108,
        'Takeaway / Parcel',
        '5:15 pm',
        'Completed',
        [('Classic Veg Aloo Frankie', 2)],
    )
    create_seeded_order(
        109,
        'Takeaway / Parcel',
        '5:28 pm',
        'Completed',
        [('Classic Veg Aloo Frankie', 2)],
    )
    create_seeded_order(
        110,
        'Takeaway / Parcel',
        '5:53 pm',
        'Completed',
        [('Tandoori Aloo Tikki Frankie', 3), ('Classic Veg Aloo Frankie', 2)],
    )
    create_seeded_order(
        111,
        'Takeaway / Parcel',
        '10:01 am',
        'Completed',
        [('Classic Veg Frankie', 1)],
    )
    create_seeded_order(
        112,
        'Takeaway / Parcel',
        '12:22 pm',
        'Completed',
        [('Classic Veg Frankie', 1)],
        note='Aarav Patel',
    )
    create_seeded_order(
        113,
        'Takeaway / Parcel',
        '12:39 pm',
        'Preparing',
        [('Classic Chesse Overload Frankie', 1)],
    )

    sync_full_menu_into_pos_db()
