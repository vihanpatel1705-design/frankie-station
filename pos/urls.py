from django.urls import path

from . import views

urlpatterns = [
    # Authentication pages & session endpoints
    path('login/', views.login_page, name='login'),
    path('signup/', views.signup_page, name='signup'),
    path('api/auth/session/', views.api_auth_session, name='api_auth_session'),
    path('api/auth/logout/', views.api_auth_logout, name='api_auth_logout'),

    # Protected pages
    path('', views.index, name='pos_index'),
    path('orders/<int:order_number>/track/', views.order_tracker, name='order_tracker'),

    # Protected APIs (Cashier + Admin)
    path('api/state/', views.api_state, name='api_state'),
    path('api/cloud/sync/', views.api_cloud_sync_now, name='api_cloud_sync_now'),
    path('api/orders/place/', views.api_place_order, name='api_place_order'),

    # Direct Customer App API (Firebase Bearer Auth + CORS)
    path('customer-api/menu/', views.customer_api_menu, name='customer_api_menu'),
    path('customer-api/orders/place/', views.customer_api_place_order, name='customer_api_place_order'),
    path('customer-api/orders/lookup/', views.customer_api_orders_lookup, name='customer_api_orders_lookup'),
    path('customer-api/orders/<int:order_number>/cancel/', views.customer_api_cancel_order, name='customer_api_cancel_order'),
    path('customer-api/orders/<int:order_number>/', views.customer_api_order_detail, name='customer_api_order_detail'),
    path('customer-api/feedback/', views.customer_api_feedback, name='customer_api_feedback'),
    path('api/orders/confirm-got-it/', views.api_confirm_got_it, name='api_confirm_got_it'),
    path('api/orders/<int:order_number>/receipt.pdf', views.api_order_receipt_pdf, name='api_order_receipt_pdf'),
    path('api/orders/<int:order_number>/send-receipt-whatsapp/', views.api_send_receipt_whatsapp, name='api_send_receipt_whatsapp'),
    path('api/orders/<int:order_number>/ready/', views.api_mark_order_ready, name='api_mark_order_ready'),
    path('api/orders/<int:order_number>/tracker/', views.api_update_tracker_step, name='api_update_tracker_step'),
    path('api/reports/sales/', views.api_sales_report, name='api_sales_report'),
    path('api/reports/sales/export/', views.api_export_sales_report_excel, name='api_export_sales_report_excel'),
    path('api/payments/', views.api_payments_report, name='api_payments_report'),
    path('api/payments/export/', views.api_export_payments_excel, name='api_export_payments_excel'),

    # Admin-only APIs
    path('api/orders/<int:order_number>/cancel/', views.api_cancel_order, name='api_cancel_order'),
    path('api/orders/export/', views.api_export_orders_csv, name='api_export_orders_csv'),
    path('api/varieties/save/', views.api_save_variety, name='api_save_variety'),
    path('api/varieties/<int:variety_id>/delete/', views.api_delete_variety, name='api_delete_variety'),
    path('api/recipes/<int:frankie_id>/update-item/', views.api_update_recipe_item, name='api_update_recipe_item'),
    path('api/recipes/<int:frankie_id>/remove-item/', views.api_remove_recipe_item, name='api_remove_recipe_item'),
    path('api/ingredients/create/', views.api_create_ingredient, name='api_create_ingredient'),
    path('api/ingredients/<int:ingredient_id>/adjust/', views.api_adjust_ingredient, name='api_adjust_ingredient'),
    path('api/ingredients/restock-all/', views.api_restock_all_below_target, name='api_restock_all_below_target'),
    path('api/demo/reset/', views.api_reset_demo, name='api_reset_demo'),
]
