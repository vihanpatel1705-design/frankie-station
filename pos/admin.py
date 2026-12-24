from django.contrib import admin, messages

from .models import (
    FrankieVariety,
    Ingredient,
    Order,
    OrderItem,
    RecipeItem,
    StaffProfile,
    StationMeta,
    StockLog,
)


class RecipeItemInline(admin.TabularInline):
    model = RecipeItem
    extra = 1


@admin.register(FrankieVariety)
class FrankieVarietyAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'selling_price', 'display_order')
    inlines = [RecipeItemInline]


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'current_stock', 'target_stock', 'unit', 'min_alert', 'cost_per_unit', 'supplier')
    list_filter = ('category',)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'order_date', 'order_type', 'customer_note', 'total', 'status', 'tracker_step', 'time_label')
    list_filter = ('status', 'order_type', 'order_date')
    inlines = [OrderItemInline]


@admin.register(StockLog)
class StockLogAdmin(admin.ModelAdmin):
    list_display = ('log_type', 'title', 'time_label', 'order_number', 'cost_impact')
    list_filter = ('log_type',)


@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = (
        'display_name',
        'email',
        'role',
        'email_verified',
        'is_approved',
        'firebase_uid',
        'updated_at',
    )
    list_filter = ('role', 'is_approved', 'email_verified')
    search_fields = ('full_name', 'email', 'firebase_uid', 'user__username')
    readonly_fields = ('firebase_uid', 'created_at', 'updated_at')
    list_editable = ('role', 'is_approved')
    actions = ('approve_as_cashier', 'approve_as_admin', 'revoke_approval')

    @admin.action(description='Approve selected staff as Cashier')
    def approve_as_cashier(self, request, queryset):
        approved = 0
        skipped = 0
        for profile in queryset.select_related('user'):
            if not profile.email_verified:
                skipped += 1
                continue
            profile.role = StaffProfile.ROLE_CASHIER
            profile.is_approved = True
            profile.save()
            approved += 1
        self.message_user(
            request,
            f'Approved {approved} account(s) as Cashier.'
            + (f' Skipped {skipped} unverified email account(s).' if skipped else ''),
            level=messages.WARNING if skipped else messages.SUCCESS,
        )

    @admin.action(description='Approve selected staff as Admin')
    def approve_as_admin(self, request, queryset):
        approved = 0
        skipped = 0
        for profile in queryset.select_related('user'):
            if not profile.email_verified:
                skipped += 1
                continue
            profile.role = StaffProfile.ROLE_ADMIN
            profile.is_approved = True
            profile.save()
            approved += 1
        self.message_user(
            request,
            f'Approved {approved} account(s) as Admin.'
            + (f' Skipped {skipped} unverified email account(s).' if skipped else ''),
            level=messages.WARNING if skipped else messages.SUCCESS,
        )

    @admin.action(description='Revoke approval & deactivate selected accounts')
    def revoke_approval(self, request, queryset):
        count = 0
        for profile in queryset.select_related('user'):
            if profile.user.is_superuser:
                continue
            profile.is_approved = False
            profile.save()
            count += 1
        self.message_user(request, f'Deactivated {count} staff account(s).', level=messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        if obj.is_approved and not obj.email_verified:
            self.message_user(
                request,
                f'Note: {obj.display_name} is marked Approved, but their email is not yet verified so the Django account will stay inactive until they verify their email.',
                level=messages.WARNING,
            )
        super().save_model(request, obj, form, change)


admin.site.register(StationMeta)
