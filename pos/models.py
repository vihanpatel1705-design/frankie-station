from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.db import models
from django.utils import timezone


def round_half_up(value, decimals=0):
    """Round half-up cleanly to match POS currency and quantity display."""
    q = Decimal('1') if decimals == 0 else Decimal(f'1.{"0" * decimals}')
    rounded = Decimal(str(float(value))).quantize(q, rounding=ROUND_HALF_UP)
    return int(rounded) if decimals == 0 else float(rounded)


def format_num(value):
    """Format numeric quantities without trailing .0 when whole."""
    clean = round(float(value or 0), 4)
    if abs(clean - round(clean)) < 1e-6:
        return str(int(round(clean)))
    return f'{clean:g}'


def calc_can_make(stock, qty):
    """Compute exact whole producible Frankie count without binary-float // drift."""
    if qty is None or qty <= 0 or stock is None or stock <= 0:
        return 0
    d_stock = Decimal(str(round(float(stock), 4)))
    d_qty = Decimal(str(round(float(qty), 4)))
    if d_qty <= 0:
        return 0
    return int(d_stock // d_qty)


class StationMeta(models.Model):
    """Global counters and shift baseline state for Frankie Station."""

    wastage_loss = models.FloatField(default=338.0)
    next_order_number = models.IntegerField(default=114)
    base_revenue = models.IntegerField(default=3581)
    base_orders = models.IntegerField(default=5)
    base_frankies = models.IntegerField(default=25)
    base_bestseller_name = models.CharField(max_length=150, default='Franki Station Special')
    base_bestseller_qty = models.IntegerField(default=13)
    sync_epoch = models.CharField(max_length=40, blank=True, default='')

    class Meta:
        verbose_name_plural = 'Station Metadata'

    def __str__(self):
        return f'StationMeta (Wastage: ₹{self.wastage_loss}, Next: #{self.next_order_number})'


class Ingredient(models.Model):
    """Raw material and stock inventory item."""

    name = models.CharField(max_length=150)
    category = models.CharField(max_length=100)
    unit = models.CharField(max_length=20, default='pcs')
    current_stock = models.FloatField(default=0)
    target_stock = models.FloatField(default=100)
    min_alert = models.FloatField(default=10)
    cost_per_unit = models.FloatField(default=0)
    supplier = models.CharField(max_length=150, blank=True, default='')
    display_order = models.IntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'id']

    def __str__(self):
        return f'{self.name} ({format_num(self.current_stock)} {self.unit})'

    @property
    def stock_value(self):
        return self.current_stock * self.cost_per_unit

    @property
    def status(self):
        if self.current_stock <= 0:
            return 'Out of Stock'
        if self.current_stock <= self.min_alert:
            return 'Low Stock'
        return 'In Stock'

    @property
    def is_below_target(self):
        return self.current_stock < self.target_stock

    @property
    def shortfall(self):
        return max(0.0, self.target_stock - self.current_stock)

    @property
    def shortfall_cost(self):
        return self.shortfall * self.cost_per_unit


class FrankieVariety(models.Model):
    """Frankie menu item with category, selling price, and optional image."""

    CATEGORY_CHOICES = [
        ('Veg', 'Veg'),
        ('Paneer & Cheese', 'Paneer & Cheese'),
        ('Special', 'Special'),
        ('Jain Frankie', 'Jain Frankie'),
        ('Quesadillas', 'Quesadillas'),
        ('Fries', 'Fries'),
        ('Burgers', 'Burgers'),
    ]

    name = models.CharField(max_length=150)
    category = models.CharField(max_length=60, default='Veg')
    selling_price = models.IntegerField(default=110)
    image_url = models.TextField(blank=True, default='')
    image_file = models.FileField(upload_to='frankies/', blank=True, null=True)
    display_order = models.IntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'id']
        verbose_name_plural = 'Frankie Varieties'

    def __str__(self):
        return f'{self.name} (₹{self.selling_price})'

    @property
    def resolved_image(self):
        if self.image_file:
            try:
                return self.image_file.url
            except Exception:
                pass
        return self.image_url or ''


class RecipeItem(models.Model):
    """Bill of Materials (BOM) row mapping 1 Frankie unit to ingredient quantity."""

    frankie = models.ForeignKey(FrankieVariety, related_name='recipe_items', on_delete=models.CASCADE)
    ingredient = models.ForeignKey(Ingredient, related_name='recipe_usages', on_delete=models.CASCADE)
    quantity = models.FloatField(default=1)
    display_order = models.IntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'id']
        unique_together = ('frankie', 'ingredient')

    def __str__(self):
        return f'{self.frankie.name} -> {format_num(self.quantity)}{self.ingredient.unit} {self.ingredient.name}'


class Order(models.Model):
    """POS order record."""

    STATUS_CHOICES = [
        ('Preparing', 'Preparing'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    ]

    TRACKER_STEPS = [
        {
            'step': 1,
            'key': 'received',
            'label': 'Order Received',
            'subtitle': 'Confirmed at counter',
        },
        {
            'step': 2,
            'key': 'preparing',
            'label': 'Order Preparing',
            'subtitle': 'Rolling & grilling fresh',
        },
        {
            'step': 3,
            'key': 'ready',
            'label': 'Order Ready',
            'subtitle': 'Ready at pickup counter',
        },
        {
            'step': 4,
            'key': 'packed',
            'label': 'Packed & Quality Check',
            'subtitle': 'Wrapped hot with chutneys',
        },
        {
            'step': 5,
            'key': 'completed',
            'label': 'Completed / Served',
            'subtitle': 'Handed to customer',
        },
    ]

    order_number = models.IntegerField(unique=True)
    order_type = models.CharField(max_length=50, default='Takeaway / Parcel')
    customer_note = models.CharField(max_length=200, blank=True, default='')
    order_date = models.DateField(default=timezone.localdate, db_index=True)
    time_label = models.CharField(max_length=30, default='10:00 am')
    subtotal = models.IntegerField(default=0)
    gst = models.IntegerField(default=0)
    total = models.IntegerField(default=0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='Preparing')
    tracker_step = models.IntegerField(default=1)
    source = models.CharField(max_length=30, null=True, blank=True, default='Counter POS')
    external_ref = models.CharField(max_length=120, unique=True, null=True, blank=True)
    payment_method = models.CharField(max_length=80, blank=True, default='Counter POS')
    whatsapp_confirm_sent = models.BooleanField(default=False)
    whatsapp_receipt_sent = models.BooleanField(default=False)
    deducted_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-order_number']

    def __str__(self):
        return f'Order #{self.order_number} ({self.status}) - ₹{self.total}'

    @property
    def customer_display_name(self):
        return self.customer_note.strip() or self.order_type


class OrderItem(models.Model):
    """Line item inside a POS order."""

    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    frankie = models.ForeignKey(FrankieVariety, null=True, blank=True, on_delete=models.SET_NULL)
    frankie_name = models.CharField(max_length=150)
    unit_price = models.IntegerField(default=0)
    quantity = models.IntegerField(default=1)
    line_total = models.IntegerField(default=0)
    spice_level = models.CharField(max_length=30, blank=True, default='Medium')
    custom_note = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.quantity}x {self.frankie_name}'


class StockLog(models.Model):
    """Audit log entry for order deductions, restocks, wastage, and shelf counts."""

    LOG_TYPES = [
        ('Order', 'Order'),
        ('Restock', 'Restock'),
        ('Waste', 'Waste'),
        ('Count', 'Count'),
    ]

    log_type = models.CharField(max_length=30, choices=LOG_TYPES, default='Order')
    title = models.CharField(max_length=200)
    description = models.TextField()
    time_label = models.CharField(max_length=30, default='10:00 am')
    cost_impact = models.FloatField(default=0)
    order_number = models.IntegerField(null=True, blank=True)
    customer_label = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'[{self.log_type}] {self.title}'


class StaffProfile(models.Model):
    """Links a Django User to a Firebase UID with POS role and approval state."""

    ROLE_ADMIN = 'admin'
    ROLE_CASHIER = 'cashier'
    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_CASHIER, 'Cashier'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='staff_profile',
    )
    firebase_uid = models.CharField(max_length=128, unique=True, db_index=True)
    full_name = models.CharField(max_length=150, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    photo_url = models.URLField(max_length=500, blank=True, default='')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_CASHIER)
    email_verified = models.BooleanField(default=False)
    is_approved = models.BooleanField(
        default=True,
        help_text='Enabled automatically upon verified sign-in; Admins can uncheck to suspend an account.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['is_approved', '-created_at']
        verbose_name = 'Staff Profile'
        verbose_name_plural = 'Staff Profiles'

    def __str__(self):
        name = self.display_name
        state = 'Active' if self.is_approved else 'Disabled'
        return f'{name} ({self.get_role_display()} — {state})'

    @property
    def display_name(self):
        return self.full_name.strip() or self.user.get_full_name().strip() or self.email or self.user.username

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    def sync_user_active(self):
        """Keep Django User.is_active synced with email_verified & is_approved for non-superusers."""
        if self.user.is_superuser:
            return
        should_be_active = bool(self.is_approved and self.email_verified)
        if self.user.is_active != should_be_active:
            self.user.is_active = should_be_active
            self.user.save(update_fields=['is_active'])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.sync_user_active()


class CustomerFeedback(models.Model):
    """Customer rating and comment synced from Customer Web/Android App."""

    external_ref = models.CharField(max_length=120, unique=True, null=True, blank=True)
    customer_name = models.CharField(max_length=150, default='Customer')
    customer_phone = models.CharField(max_length=40, blank=True, default='')
    customer_email = models.EmailField(blank=True, default='')
    rating = models.IntegerField(default=5)
    comment = models.TextField(blank=True, default='')
    order_number = models.IntegerField(null=True, blank=True)
    source = models.CharField(max_length=40, blank=True, default='Customer App')
    date_label = models.CharField(max_length=40, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'{self.rating}★ by {self.customer_name}'
