import json
import os
import sys
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from pos.firebase_auth import FirebaseTokenError
from pos.models import CustomerFeedback, FrankieVariety, Ingredient, Order, RecipeItem, StaffProfile, StationMeta, StockLog
from pos.seed import seed_demo_data
from pos.views import build_state_payload


def _create_staff_client(uid, email, full_name, role=StaffProfile.ROLE_ADMIN, approved=True, verified=True):
    User = get_user_model()
    user = User.objects.create_user(
        username=f'fb_{uid}',
        email=email,
        first_name=full_name.split(' ', 1)[0],
        last_name=full_name.split(' ', 1)[1] if ' ' in full_name else '',
        is_active=bool(approved and verified),
    )
    user.set_unusable_password()
    user.save()
    StaffProfile.objects.create(
        user=user,
        firebase_uid=uid,
        full_name=full_name,
        email=email,
        role=role,
        email_verified=verified,
        is_approved=approved,
    )
    client = Client()
    client.force_login(user)
    return client, user


class FrankieStationTests(TestCase):
    def setUp(self):
        seed_demo_data(force=True)
        self.client, self.admin_user = _create_staff_client(
            uid='test-admin-uid',
            email='admin@frankiestation.com',
            full_name='Station Admin',
            role=StaffProfile.ROLE_ADMIN,
        )

    def test_initial_seeded_metrics_and_after_order_114_match_screenshots(self):
        state = build_state_payload(user=self.admin_user)
        stats = state['stats']
        self.assertEqual(stats['today_revenue'], 4754)
        self.assertEqual(stats['total_orders'], 12)
        self.assertEqual(stats['total_order_history'], 7)
        self.assertEqual(stats['frankies_rolled'], 38)
        self.assertEqual(stats['preparing_count'], 1)
        self.assertEqual(stats['low_out_of_stock_count'], 0)
        self.assertEqual(stats['bestseller_name'], 'Franki Station Special')
        self.assertEqual(stats['bestseller_qty'], 13)
        self.assertGreaterEqual(stats['pure_veg_count'], 14)
        self.assertGreaterEqual(stats['total_varieties'], 65)
        self.assertGreater(stats['total_stock_value'], 4607)
        self.assertGreaterEqual(stats['below_target_count'], 9)
        self.assertGreater(stats['below_target_est_cost'], 2574)
        self.assertEqual(stats['wastage_loss'], 338)
        self.assertEqual(stats['next_order_number'], 114)

        by_name = {v['name']: v for v in state['varieties']}
        self.assertEqual(by_name['Classic Veg Aloo Frankie']['can_make'], 39)
        self.assertEqual(by_name['Classic Veg Aloo Frankie']['recipe_cost'], 32.4)
        self.assertEqual(by_name['Schezwan Paneer Frankie']['can_make'], 23)
        self.assertEqual(by_name['Schezwan Paneer Frankie']['recipe_cost'], 60.7)
        self.assertEqual(by_name['Cheese Mayo Veg Frankie']['can_make'], 39)
        self.assertEqual(by_name['Cheese Mayo Veg Frankie']['recipe_cost'], 52.9)
        self.assertEqual(by_name['Tandoori Aloo Tikki Frankie']['can_make'], 37)
        self.assertEqual(by_name['Tandoori Aloo Tikki Frankie']['recipe_cost'], 39.9)
        self.assertEqual(by_name['Classic Chesse Overload Frankie']['can_make'], 74)
        self.assertEqual(by_name['Classic Chesse Overload Frankie']['recipe_cost'], 18.0)
        self.assertEqual(by_name['Franki Station Special']['can_make'], 74)
        self.assertEqual(by_name['Franki Station Special']['recipe_cost'], 26.7)
        self.assertEqual(by_name['Classic Veg Frankie']['can_make'], 342)
        self.assertEqual(by_name['Classic Veg Frankie']['recipe_cost'], 1.5)

        cvf = FrankieVariety.objects.get(name='Classic Veg Frankie')
        res = self.client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': cvf.id, 'quantity': 1}],
                'order_type': 'Takeaway / Parcel',
                'customer_note': '',
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload['order']['order_number'], 114)
        self.assertEqual(payload['order']['subtotal'], 110)
        self.assertEqual(payload['order']['gst'], 6)
        self.assertEqual(payload['order']['total'], 116)
        self.assertEqual(payload['order']['tracker_step'], 1)
        self.assertEqual(payload['order']['status'], 'Preparing')

        after_stats = payload['state']['stats']
        self.assertEqual(after_stats['today_revenue'], 4870)
        self.assertEqual(after_stats['total_orders'], 13)
        self.assertEqual(after_stats['total_order_history'], 8)
        self.assertEqual(after_stats['frankies_rolled'], 39)
        self.assertEqual(after_stats['preparing_count'], 2)
        self.assertEqual(after_stats['next_order_number'], 115)

        after_by_name = {v['name']: v for v in payload['state']['varieties']}
        self.assertEqual(after_by_name['Classic Veg Frankie']['can_make'], 341)

    def test_index_tracker_and_csv_export(self):
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Frankie Station')
        self.assertContains(resp, 'Classic Veg Aloo Frankie')
        self.assertContains(resp, 'Station Admin')
        self.assertContains(resp, 'Logout')

        track_resp = self.client.get('/orders/113/track/')
        self.assertEqual(track_resp.status_code, 200)

        csv_resp = self.client.get('/api/orders/export/')
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn('text/csv', csv_resp['Content-Type'])
        self.assertIn('#113', csv_resp.content.decode('utf-8'))

    def test_tracker_steps_mark_ready_and_cancel_records_wastage_loss(self):
        cvf = FrankieVariety.objects.get(name='Classic Veg Frankie')
        masala_before = Ingredient.objects.get(name='Signature Frankie Masala').current_stock
        butter_before = Ingredient.objects.get(name='Salted Butter').current_stock
        wastage_before = StationMeta.objects.get(pk=1).wastage_loss
        expected_recipe_cost = sum(ri.quantity * ri.ingredient.cost_per_unit for ri in cvf.recipe_items.select_related('ingredient'))

        res = self.client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': cvf.id, 'quantity': 2}],
                'order_type': 'Dine-In / Stall',
                'customer_note': 'Table 4',
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Ingredient.objects.get(name='Signature Frankie Masala').current_stock, masala_before - 4)
        self.assertEqual(Ingredient.objects.get(name='Salted Butter').current_stock, butter_before - 2)

        step_res = self.client.post(
            '/api/orders/114/tracker/',
            data=json.dumps({'tracker_step': 5}),
            content_type='application/json',
        )
        self.assertEqual(step_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=114).status, 'Completed')
        from pos.order_service import serialize_order_for_customer
        ser114 = serialize_order_for_customer(Order.objects.get(order_number=114))
        self.assertEqual([s['state'] for s in ser114['steps']], ['done', 'done', 'done', 'done', 'done'])

        back_res = self.client.post(
            '/api/orders/114/tracker/',
            data=json.dumps({'tracker_step': 2}),
            content_type='application/json',
        )
        self.assertEqual(back_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=114).status, 'Preparing')

        ready_res = self.client.post('/api/orders/114/ready/', data='{}', content_type='application/json')
        self.assertEqual(ready_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=114).status, 'Completed')

        cancel_res = self.client.post('/api/orders/114/cancel/', data='{}', content_type='application/json')
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=114).status, 'Cancelled')
        # Consumed ingredients remain deducted and transfer into Wastage & Variance Loss
        self.assertEqual(Ingredient.objects.get(name='Signature Frankie Masala').current_stock, masala_before - 4)
        self.assertEqual(Ingredient.objects.get(name='Salted Butter').current_stock, butter_before - 2)
        expected_loss = round(wastage_before + expected_recipe_cost * 2, 4)
        self.assertAlmostEqual(StationMeta.objects.get(pk=1).wastage_loss, expected_loss, places=2)
        waste_log = StockLog.objects.filter(order_number=114, log_type='Waste').first()
        self.assertIsNotNone(waste_log)
        self.assertAlmostEqual(waste_log.cost_impact, expected_recipe_cost * 2, places=2)
        self.assertEqual(cancel_res.json()['state']['stats']['wastage_loss'], round(expected_loss))

    def test_variety_crud_bom_stock_adjust_and_reset(self):
        roti = Ingredient.objects.get(name='Frankie Roti / Wrap')
        save_res = self.client.post(
            '/api/varieties/save/',
            data={
                'name': 'Peri Peri Paneer Frankie',
                'category': 'Paneer & Cheese',
                'selling_price': '130',
                'ingredient_ids': json.dumps([roti.id]),
            },
        )
        self.assertEqual(save_res.status_code, 200)
        vid = save_res.json()['variety_id']
        self.assertTrue(FrankieVariety.objects.filter(pk=vid, name='Peri Peri Paneer Frankie').exists())

        bom_res = self.client.post(
            f'/api/recipes/{vid}/update-item/',
            data=json.dumps({'ingredient_id': roti.id, 'quantity': 2}),
            content_type='application/json',
        )
        self.assertEqual(bom_res.status_code, 200)
        self.assertEqual(RecipeItem.objects.get(frankie_id=vid, ingredient=roti).quantity, 2)

        waste_res = self.client.post(
            f'/api/ingredients/{roti.id}/adjust/',
            data=json.dumps({'action': 'waste', 'quantity': 5, 'note': 'Torn'}),
            content_type='application/json',
        )
        self.assertEqual(waste_res.status_code, 200)
        self.assertEqual(Ingredient.objects.get(pk=roti.id).current_stock, 164)

        count_res = self.client.post(
            f'/api/ingredients/{roti.id}/adjust/',
            data=json.dumps({'action': 'count', 'quantity': 150, 'note': 'Physical count'}),
            content_type='application/json',
        )
        self.assertEqual(count_res.status_code, 200)
        self.assertEqual(Ingredient.objects.get(pk=roti.id).current_stock, 150)

        restock_all = self.client.post('/api/ingredients/restock-all/', data='{}', content_type='application/json')
        self.assertEqual(restock_all.status_code, 200)
        self.assertEqual(restock_all.json()['state']['stats']['below_target_count'], 0)

        reset_res = self.client.post('/api/demo/reset/', data='{}', content_type='application/json')
        self.assertEqual(reset_res.status_code, 200)
        self.assertEqual(reset_res.json()['state']['stats']['today_revenue'], 4754)


class FirebaseAuthAndRoleTests(TestCase):
    def setUp(self):
        seed_demo_data(force=True)
        self.anon = Client()

    def test_unauthenticated_pages_redirect_and_apis_return_401(self):
        self.assertEqual(self.anon.get('/login/').status_code, 200)
        self.assertEqual(self.anon.get('/signup/').status_code, 200)

        resp_home = self.anon.get('/')
        self.assertEqual(resp_home.status_code, 302)
        self.assertEqual(resp_home['Location'], '/login/')

        resp_track = self.anon.get('/orders/113/track/')
        self.assertEqual(resp_track.status_code, 302)
        self.assertIn('/login/?next=', resp_track['Location'])

        api_endpoints = [
            ('get', '/api/state/', None),
            ('get', '/api/reports/sales/', None),
            ('get', '/api/reports/sales/export/', None),
            ('get', '/api/payments/', None),
            ('get', '/api/payments/export/', None),
            ('post', '/api/orders/place/', {'items': []}),
            ('post', '/api/orders/113/ready/', {}),
            ('post', '/api/orders/113/tracker/', {'tracker_step': 2}),
            ('post', '/api/orders/113/cancel/', {}),
            ('get', '/api/orders/export/', None),
            ('post', '/api/varieties/save/', {}),
            ('post', '/api/varieties/1/delete/', {}),
            ('post', '/api/recipes/1/update-item/', {'ingredient_id': 1, 'quantity': 1}),
            ('post', '/api/recipes/1/remove-item/', {'ingredient_id': 1}),
            ('post', '/api/ingredients/create/', {'name': 'Test'}),
            ('post', '/api/ingredients/1/adjust/', {'action': 'add', 'quantity': 1}),
            ('post', '/api/ingredients/restock-all/', {}),
            ('post', '/api/demo/reset/', {}),
        ]
        for method, url, body in api_endpoints:
            if method == 'get':
                res = self.anon.get(url)
            else:
                res = self.anon.post(url, data=json.dumps(body or {}), content_type='application/json')
            self.assertEqual(res.status_code, 401, f'Expected 401 for {url}, got {res.status_code}')
            self.assertFalse(res.json()['ok'])

    @patch('pos.views.verify_firebase_token')
    def test_revoked_or_invalid_token_returns_401(self, mock_verify):
        mock_verify.side_effect = FirebaseTokenError('Your session has been revoked.', code='token_revoked')
        res = self.anon.post(
            '/api/auth/session/',
            data=json.dumps({'id_token': 'bad-token'}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['code'], 'token_revoked')
        self.assertFalse(StaffProfile.objects.exists())

    @patch('pos.views.verify_firebase_token')
    def test_instant_verified_login_and_first_admin_without_approval_wait(self, mock_verify):
        # 1. First verified login (when no Admin exists) -> auto-creates approved Admin immediately
        mock_verify.return_value = {
            'uid': 'uid-first-owner',
            'email': 'owner@frankiestation.com',
            'email_verified': True,
            'name': 'Vihan Patel',
        }
        first_res = self.anon.post(
            '/api/auth/session/',
            data=json.dumps({'id_token': 'tok-first-admin'}),
            content_type='application/json',
        )
        self.assertEqual(first_res.status_code, 200)
        self.assertTrue(first_res.json()['ok'])
        self.assertEqual(first_res.json()['user']['role'], 'admin')
        first_user = StaffProfile.objects.get(firebase_uid='uid-first-owner').user
        self.assertTrue(first_user.is_staff)
        self.assertTrue(first_user.is_superuser)
        self.anon.post('/api/auth/logout/', data='{}', content_type='application/json')

        # 2. Second user with unverified email -> Cashier, rejects with 403 email_not_verified (ignores spoofed client role)
        mock_verify.return_value = {
            'uid': 'uid-staff-1',
            'email': 'cashier1@frankiestation.com',
            'email_verified': False,
            'name': 'Riya Sharma',
        }
        res = self.anon.post(
            '/api/auth/session/',
            data=json.dumps({
                'id_token': 'tok-unverified',
                'uid': 'spoofed-admin-uid',
                'email': 'spoof@evil.com',
                'role': 'admin',
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()['code'], 'email_not_verified')

        profile = StaffProfile.objects.get(firebase_uid='uid-staff-1')
        self.assertEqual(profile.email, 'cashier1@frankiestation.com')
        self.assertEqual(profile.role, StaffProfile.ROLE_CASHIER)
        self.assertTrue(profile.is_approved)
        self.assertFalse(profile.user.is_active)

        # 3. Email becomes verified -> logs in immediately with ZERO waiting-for-approval screen
        mock_verify.return_value = {
            'uid': 'uid-staff-1',
            'email': 'cashier1@frankiestation.com',
            'email_verified': True,
            'name': 'Riya Sharma',
        }
        res2 = self.anon.post(
            '/api/auth/session/',
            data=json.dumps({'id_token': 'tok-verified-instant'}),
            content_type='application/json',
        )
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json()['ok'])
        self.assertEqual(res2.json()['user']['role'], 'cashier')
        profile.refresh_from_db()
        self.assertTrue(profile.email_verified)
        self.assertTrue(profile.is_approved)
        self.assertTrue(profile.user.is_active)

        # Authenticated session can load /
        self.assertEqual(self.anon.get('/').status_code, 200)

        # Logout clears Django session
        logout_res = self.anon.post('/api/auth/logout/', data='{}', content_type='application/json')
        self.assertEqual(logout_res.status_code, 200)
        self.assertEqual(self.anon.get('/api/state/').status_code, 401)

        # 4. Optional Admin suspension sets is_approved=False -> blocks with account_disabled
        profile.is_approved = False
        profile.save()
        res3 = self.anon.post(
            '/api/auth/session/',
            data=json.dumps({'id_token': 'tok-disabled'}),
            content_type='application/json',
        )
        self.assertEqual(res3.status_code, 403)
        self.assertEqual(res3.json()['code'], 'account_disabled')

    def test_cashier_role_permissions_and_ui_gating(self):
        cashier_client, _ = _create_staff_client(
            uid='uid-cashier',
            email='cashier@frankiestation.com',
            full_name='Counter Cashier',
            role=StaffProfile.ROLE_CASHIER,
        )

        # Cashier can view POS & Tracker pages and sees Cashier UI role class
        home_res = cashier_client.get('/')
        self.assertEqual(home_res.status_code, 200)
        self.assertContains(home_res, 'role-cashier')
        self.assertContains(home_res, 'Counter Cashier')
        self.assertContains(home_res, 'Cashier')
        self.assertContains(home_res, 'btn-pos-settings')
        self.assertContains(home_res, 'modal-pos-settings')
        self.assertContains(home_res, 'view-order-lists')
        self.assertContains(home_res, 'pos-search-dropdown')
        self.assertContains(home_res, 'pos-top-selling-card')
        self.assertContains(home_res, 'data-theme-opt="dark"')
        self.assertContains(home_res, 'data-theme-opt="beige"')
        self.assertEqual(cashier_client.get('/orders/113/track/').status_code, 200)

        # State payload includes Top 3 Selling ranking percentages summing nicely
        state_json = cashier_client.get('/api/state/').json()['state']
        self.assertIn('top_selling', state_json)
        self.assertEqual(len(state_json['top_selling']), 3)
        self.assertGreater(state_json['top_selling'][0]['percent'], 0)
        self.assertTrue(all(item.get('id') and item.get('name') for item in state_json['top_selling']))

        # Cashier can read state, place, track, and mark orders ready
        self.assertEqual(cashier_client.get('/api/state/').status_code, 200)
        cvf = FrankieVariety.objects.get(name='Classic Veg Frankie')
        place_res = cashier_client.post(
            '/api/orders/place/',
            data=json.dumps({'items': [{'variety_id': cvf.id, 'quantity': 1}]}),
            content_type='application/json',
        )
        self.assertEqual(place_res.status_code, 200)
        self.assertEqual(
            cashier_client.post(
                '/api/orders/114/tracker/',
                data=json.dumps({'tracker_step': 3}),
                content_type='application/json',
            ).status_code,
            200,
        )
        self.assertEqual(
            cashier_client.post('/api/orders/114/ready/', data='{}', content_type='application/json').status_code,
            200,
        )

        # Cashier is blocked (403) from all Admin-only endpoints
        roti = Ingredient.objects.get(name='Frankie Roti / Wrap')
        forbidden = [
            ('post', '/api/orders/114/cancel/', {}),
            ('get', '/api/orders/export/', None),
            ('post', f'/api/varieties/{cvf.id}/delete/', {}),
            ('post', f'/api/recipes/{cvf.id}/update-item/', {'ingredient_id': roti.id, 'quantity': 1}),
            ('post', f'/api/recipes/{cvf.id}/remove-item/', {'ingredient_id': roti.id}),
            ('post', '/api/ingredients/create/', {'name': 'Chaat Masala'}),
            ('post', f'/api/ingredients/{roti.id}/adjust/', {'action': 'add', 'quantity': 5}),
            ('post', '/api/ingredients/restock-all/', {}),
            ('post', '/api/demo/reset/', {}),
        ]
        for method, url, body in forbidden:
            if method == 'get':
                res = cashier_client.get(url)
            else:
                res = cashier_client.post(url, data=json.dumps(body), content_type='application/json')
            self.assertEqual(res.status_code, 403, f'Expected 403 for Cashier on {url}, got {res.status_code}')

        # Form-data variety save also blocked for Cashier
        save_var_res = cashier_client.post(
            '/api/varieties/save/',
            data={'name': 'Blocked Frankie', 'category': 'Veg', 'selling_price': '90'},
        )
        self.assertEqual(save_var_res.status_code, 403)

    def test_create_firebase_admin_management_command(self):
        call_command('create_firebase_admin', 'uid-first-admin', 'boss@frankiestation.com', '--name=Owner Admin')
        profile = StaffProfile.objects.get(firebase_uid='uid-first-admin')
        self.assertEqual(profile.role, StaffProfile.ROLE_ADMIN)
        self.assertTrue(profile.is_approved)
        self.assertTrue(profile.email_verified)
        self.assertTrue(profile.user.is_active)
        self.assertTrue(profile.user.is_staff)

    def test_verify_firebase_token_enforces_revocation_check(self):
        import sys
        import types
        from django.test import override_settings
        from pos.firebase_auth import get_firebase_setup_hint, is_firebase_web_configured, verify_firebase_token

        with override_settings(
            FIREBASE_WEB_CONFIG={
                'apiKey': 'your-firebase-web-api-key',
                'authDomain': 'your-project-id.firebaseapp.com',
                'projectId': 'your-project-id',
                'appId': '1:123456789012:web:abcdef1234567890',
            }
        ):
            self.assertFalse(is_firebase_web_configured())
            self.assertTrue(len(get_firebase_setup_hint()) > 0)

        with override_settings(
            FIREBASE_WEB_CONFIG={
                'apiKey': 'AIzaSyRealDemoKey123',
                'authDomain': 'my-real-pos.firebaseapp.com',
                'projectId': 'my-real-pos',
                'appId': '1:999888777:web:realappid123',
            }
        ):
            self.assertTrue(is_firebase_web_configured())
            self.assertEqual(get_firebase_setup_hint(), '')

        class FakeRevokedError(Exception):
            pass

        class FakeExpiredError(Exception):
            pass

        class FakeDisabledError(Exception):
            pass

        class FakeInvalidError(Exception):
            pass

        calls = []

        def fake_verify_id_token(token, app=None, check_revoked=False, clock_skew_seconds=0):
            calls.append((token, check_revoked, clock_skew_seconds))
            if token == 'revoked-token':
                raise FakeRevokedError('revoked')
            return {'uid': 'uid-verified', 'email': 'a@b.com', 'email_verified': True}

        fake_auth_mod = types.SimpleNamespace(
            verify_id_token=fake_verify_id_token,
            RevokedIdTokenError=FakeRevokedError,
            ExpiredIdTokenError=FakeExpiredError,
            UserDisabledError=FakeDisabledError,
            InvalidIdTokenError=FakeInvalidError,
        )
        fake_fb_mod = types.SimpleNamespace(auth=fake_auth_mod)

        with patch('pos.firebase_auth._get_firebase_app', return_value=object()), patch.dict(
            sys.modules, {'firebase_admin': fake_fb_mod, 'firebase_admin.auth': fake_auth_mod}
        ):
            decoded = verify_firebase_token('valid-token')
            self.assertEqual(decoded['uid'], 'uid-verified')
            self.assertEqual(calls[-1], ('valid-token', True, 60))

            with self.assertRaises(FirebaseTokenError) as ctx:
                verify_firebase_token('revoked-token')
            self.assertEqual(ctx.exception.code, 'token_revoked')
            self.assertEqual(calls[-1], ('revoked-token', True, 60))


class SalesReportTests(TestCase):
    def setUp(self):
        seed_demo_data(force=True)
        self.cashier_client, _ = _create_staff_client(
            uid='uid-rep-cashier',
            email='cashier_rep@frankiestation.com',
            full_name='Vihan Patel',
            role=StaffProfile.ROLE_CASHIER,
        )

    def test_cashier_sales_report_date_filters_search_and_totals(self):
        from datetime import timedelta
        from django.utils import timezone

        today = timezone.localdate()
        # Move #107 to 5 days ago (within Weekly), #108 to 20 days ago (within Monthly),
        # #109 to 120 days ago (within Yearly), and #110 to 400 days ago (outside Yearly)
        Order.objects.filter(order_number=107).update(order_date=today - timedelta(days=5))
        Order.objects.filter(order_number=108).update(order_date=today - timedelta(days=20))
        Order.objects.filter(order_number=109).update(order_date=today - timedelta(days=120))
        Order.objects.filter(order_number=110).update(order_date=today - timedelta(days=400))

        # Today: #111 (116), #112 (116), #113 (116) -> 348
        r_today = self.cashier_client.get('/api/reports/sales/?period=today').json()['report']
        self.assertEqual(r_today['summary']['order_count'], 3)
        self.assertEqual(r_today['summary']['total_sale'], 348)

        # Last 3 Days: moves #111 to 2 days ago and verifies it's included in 3days
        Order.objects.filter(order_number=111).update(order_date=today - timedelta(days=2))
        r_3days = self.cashier_client.get('/api/reports/sales/?period=3days').json()['report']
        self.assertEqual(r_3days['summary']['order_count'], 3)
        self.assertEqual(r_3days['summary']['total_sale'], 348)

        # Weekly: Last 3 Days + #107 (116) -> 464
        r_week = self.cashier_client.get('/api/reports/sales/?period=weekly').json()['report']
        self.assertEqual(r_week['summary']['order_count'], 4)
        self.assertEqual(r_week['summary']['total_sale'], 464)

        # Monthly: Weekly + #108 (147) -> 611
        r_month = self.cashier_client.get('/api/reports/sales/?period=monthly').json()['report']
        self.assertEqual(r_month['summary']['order_count'], 5)
        self.assertEqual(r_month['summary']['total_sale'], 611)

        # Yearly: Monthly + #109 (147) -> 758
        r_year = self.cashier_client.get('/api/reports/sales/?period=yearly').json()['report']
        self.assertEqual(r_year['summary']['order_count'], 6)
        self.assertEqual(r_year['summary']['total_sale'], 758)

        # All Dates: Yearly + #110 (415, split across 2 Frankie line items!) -> 1173
        r_all = self.cashier_client.get('/api/reports/sales/?period=all').json()['report']
        self.assertEqual(r_all['summary']['order_count'], 7)
        self.assertEqual(r_all['summary']['row_count'], 8)
        self.assertEqual(r_all['summary']['total_sale'], 1173)

        # Individual Date filter (120 days ago -> only #109)
        target_d = (today - timedelta(days=120)).isoformat()
        r_ind = self.cashier_client.get(f'/api/reports/sales/?period=date&date={target_d}').json()['report']
        self.assertEqual(r_ind['summary']['order_count'], 1)
        self.assertEqual(r_ind['rows'][0]['order_number'], 109)
        self.assertEqual(r_ind['summary']['total_sale'], 147)

        # Search by Customer Name ("Aarav Patel" -> #112)
        r_cust = self.cashier_client.get('/api/reports/sales/?period=all&q=Aarav%20Patel').json()['report']
        self.assertEqual(r_cust['summary']['row_count'], 1)
        self.assertEqual(r_cust['rows'][0]['customer_name'], 'Aarav Patel')
        self.assertEqual(r_cust['rows'][0]['frankie_name'], 'Classic Veg Frankie')
        self.assertEqual(r_cust['rows'][0]['unit_price'], 110)

        # Search by Frankie Name ("Tandoori")
        r_frk = self.cashier_client.get('/api/reports/sales/?period=all&q=Tandoori').json()['report']
        self.assertEqual(r_frk['summary']['row_count'], 1)
        self.assertEqual(r_frk['rows'][0]['frankie_name'], 'Tandoori Aloo Tikki Frankie')
        self.assertEqual(r_frk['rows'][0]['unit_price'], 85)

    def test_cashier_excel_export_is_valid_xlsx_with_total_sale(self):
        import io
        import xml.etree.ElementTree as ET
        import zipfile

        res = self.cashier_client.get('/api/reports/sales/export/?period=all')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertIn('.xlsx', res['Content-Disposition'])

        buf = io.BytesIO(res.content)
        with zipfile.ZipFile(buf, 'r') as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            self.assertTrue({'[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml'}.issubset(names))

            sheet_xml = zf.read('xl/worksheets/sheet1.xml').decode('utf-8')
            root = ET.fromstring(sheet_xml)
            ET.fromstring(zf.read('xl/styles.xml').decode('utf-8'))

            self.assertIn('TOTAL SALE', sheet_xml)
            self.assertIn('Aarav Patel', sheet_xml)
            self.assertIn('Classic Veg Aloo Frankie', sheet_xml)
            self.assertIn('SUM(K5:K12)', sheet_xml)

            # Verify cached Total Sale cell value in the final row equals 1173
            ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            rows = root.findall('.//s:sheetData/s:row', ns)
            last_row = rows[-1]
            k_cell = next(c for c in last_row.findall('s:c', ns) if c.attrib.get('r', '').startswith('K'))
            self.assertEqual(k_cell.find('s:v', ns).text, '1173')


class CustomerPosIntegrationTests(TestCase):
    def setUp(self):
        seed_demo_data(force=True)
        self.client, self.admin_user = _create_staff_client(
            uid='test-pos-admin',
            email='admin@frankiestation.com',
            full_name='POS Admin',
            role=StaffProfile.ROLE_ADMIN,
        )

    def test_direct_customer_api_places_and_cancels_orders_with_pos_sync(self):
        unauth = Client().get('/customer-api/menu/')
        self.assertEqual(unauth.status_code, 401)

        with patch('pos.views.verify_firebase_token') as mock_verify:
            mock_verify.return_value = {
                'uid': 'uid-customer-99',
                'email': 'riya@example.com',
                'name': 'Riya Patel',
            }
            c = Client()
            hdr = {'HTTP_AUTHORIZATION': 'Bearer fake-customer-token'}

            menu_res = c.get('/customer-api/menu/', **hdr)
            self.assertEqual(menu_res.status_code, 200)
            menu_items = menu_res.json()['menu']['items']
            self.assertGreaterEqual(len(menu_items), 65)

            aloo = FrankieVariety.objects.get(name='Classic Veg Aloo Frankie')
            masala = Ingredient.objects.get(name='Spiced Aloo Masala')
            before_stock = masala.current_stock

            place_res = c.post(
                '/customer-api/orders/place/',
                data=json.dumps({
                    'customer_name': 'Riya Patel',
                    'customer_phone': '9876500000',
                    'order_type': 'Takeaway / Parcel',
                    'table_or_note': 'Extra crisp',
                    'items': [{'menu_item_id': aloo.id, 'quantity': 2}],
                    'client_order_id': 'app_doc_991',
                }),
                content_type='application/json',
                **hdr,
            )
            self.assertEqual(place_res.status_code, 200)
            placed = place_res.json()['order']
            self.assertEqual(placed['order_number'], 114)
            self.assertEqual(placed['source'], 'Customer App')

            # POS Kitchen Queue now sees Order #114 cleanly
            state_res = self.client.get('/api/state/')
            self.assertEqual(state_res.status_code, 200)
            ord114 = next(o for o in state_res.json()['state']['orders'] if o['order_number'] == 114)
            self.assertEqual(ord114['source'], 'Customer App')
            self.assertIn('Riya Patel', ord114['customer_display'])

            masala.refresh_from_db()
            self.assertLess(masala.current_stock, before_stock)
            stock_after_place = masala.current_stock
            wastage_before_cancel = StationMeta.objects.get(pk=1).wastage_loss

            # Cancel while still at step 1 -> succeeds & records Frankie stock under Wastage & Variance Loss
            can1 = c.post('/customer-api/orders/114/cancel/', data='{}', content_type='application/json', **hdr)
            self.assertEqual(can1.status_code, 200)
            masala.refresh_from_db()
            self.assertEqual(masala.current_stock, stock_after_place)
            self.assertGreater(StationMeta.objects.get(pk=1).wastage_loss, wastage_before_cancel)
            self.assertTrue(StockLog.objects.filter(order_number=114, log_type='Waste').exists())

            # Place another order #115, advance POS tracker to step 2 -> Customer can STILL cancel; logs Wastage Loss
            place_res2 = c.post(
                '/customer-api/orders/place/',
                data=json.dumps({
                    'customer_name': 'Riya Patel',
                    'order_type': 'Dine-In',
                    'items': [{'menu_item_id': aloo.id, 'quantity': 1}],
                }),
                content_type='application/json',
                **hdr,
            )
            ord115_num = place_res2.json()['order']['order_number']
            self.client.post(
                f'/api/orders/{ord115_num}/tracker/',
                data=json.dumps({'tracker_step': 2}),
                content_type='application/json',
            )
            wastage_before_115 = StationMeta.objects.get(pk=1).wastage_loss
            stock_before_115_cancel = Ingredient.objects.get(pk=masala.id).current_stock
            can2 = c.post(f'/customer-api/orders/{ord115_num}/cancel/', data='{}', content_type='application/json', **hdr)
            self.assertEqual(can2.status_code, 200)
            self.assertEqual(can2.json()['order']['status'], 'Cancelled')
            masala.refresh_from_db()
            self.assertEqual(masala.current_stock, stock_before_115_cancel)
            self.assertGreater(StationMeta.objects.get(pk=1).wastage_loss, wastage_before_115)
            self.assertTrue(StockLog.objects.filter(order_number=ord115_num, log_type='Waste').exists())

            # Place order #116 and complete Step 5 -> Completed order cannot be cancelled by customer (409)
            place_res3 = c.post(
                '/customer-api/orders/place/',
                data=json.dumps({
                    'customer_name': 'Riya Patel',
                    'order_type': 'Dine-In',
                    'items': [{'menu_item_id': aloo.id, 'quantity': 1}],
                }),
                content_type='application/json',
                **hdr,
            )
            ord116_num = place_res3.json()['order']['order_number']
            self.client.post(
                f'/api/orders/{ord116_num}/tracker/',
                data=json.dumps({'tracker_step': 5}),
                content_type='application/json',
            )
            can3 = c.post(f'/customer-api/orders/{ord116_num}/cancel/', data='{}', content_type='application/json', **hdr)
            self.assertEqual(can3.status_code, 409)
            self.assertEqual(can3.json()['code'], 'order_completed')

    def test_cloud_sync_imports_idempotently_and_processes_cancels(self):
        from django.test import override_settings
        from pos import cloud_sync

        store_docs = {
            'customer_orders': {
                'app_cloud_1': {
                    'customer_uid': 'uid-1',
                    'customer_name': 'Karan Shah',
                    'customer_phone': '9000011111',
                    'order_type': 'Takeaway / Parcel',
                    'table_or_note': 'No onion',
                    'items': [{'menu_item_id': 999, 'frankie_name': 'Classic Veg Frankie', 'quantity': 1}],
                    'status': 'Preparing',
                    'tracker_step': 1,
                    'pos_synced': False,
                    'cancel_requested': False,
                    'created_at_iso': '2026-12-24T10:00:00+00:00',
                }
            },
            'station_config': {},
        }

        class FakeDocRef:
            def __init__(self, col_name, doc_id):
                self.col_name = col_name
                self.doc_id = doc_id

            def set(self, data, merge=False):
                col = store_docs.setdefault(self.col_name, {})
                if merge and self.doc_id in col:
                    col[self.doc_id] = {**col[self.doc_id], **data}
                else:
                    col[self.doc_id] = dict(data)

        class FakeSnap:
            def __init__(self, col_name, doc_id, data):
                self.id = doc_id
                self._data = data
                self.reference = FakeDocRef(col_name, doc_id)

            def to_dict(self):
                return dict(self._data)

        class FakeQuery:
            def __init__(self, col_name, field_name, target_val):
                self.col_name = col_name
                self.field_name = field_name
                self.target_val = target_val

            def limit(self, _n):
                return self

            def stream(self):
                col = store_docs.get(self.col_name, {})
                return [
                    FakeSnap(self.col_name, k, v)
                    for k, v in col.items()
                    if v.get(self.field_name) == self.target_val
                ]

        class FakeCollection:
            def __init__(self, name):
                self.name = name

            def where(self, filter=None):
                return FakeQuery(self.name, filter.field_path, filter.value)

            def document(self, doc_id):
                return FakeDocRef(self.name, doc_id)

        class FakeFirestore:
            def collection(self, name):
                return FakeCollection(name)

        fake_db = FakeFirestore()
        cloud_sync._LAST_POLL_TS = 0.0
        cloud_sync._MENU_PUSHED_ONCE = False
        cloud_sync._LAST_TRACKER_HASH = None

        with override_settings(
            ENABLE_CLOUD_SYNC=True,
            FIREBASE_WEB_CONFIG={
                'apiKey': 'AIzaSyTest123456',
                'authDomain': 'frankie-station-dc4a1.firebaseapp.com',
                'projectId': 'frankie-station-dc4a1',
                'appId': '1:12345:web:67890',
            },
        ), patch('pos.cloud_sync.get_firestore_client', return_value=fake_db):
            status = cloud_sync.sync_with_cloud(force=True)
            self.assertEqual(status['state'], 'active')
            self.assertTrue(store_docs['customer_orders']['app_cloud_1']['pos_synced'])
            ord_num = store_docs['customer_orders']['app_cloud_1']['order_number']
            self.assertEqual(ord_num, 114)
            self.assertEqual(Order.objects.filter(external_ref='app_cloud_1').count(), 1)
            self.assertIn('live_menu', store_docs['station_config'])
            self.assertIn('live_tracker', store_docs['station_config'])
            lt_orders = store_docs['station_config']['live_tracker']['orders']
            lt_114 = next(o for o in lt_orders if o['order_number'] == 114)
            self.assertEqual(lt_114['tracker_step'], 1)
            self.assertEqual(lt_114['status'], 'Preparing')

            # Advance POS order #114 to Step 3 and push tracker -> live_tracker reflects Step 3 immediately
            ord_step = Order.objects.get(order_number=114)
            ord_step.tracker_step = 3
            ord_step.save(update_fields=['tracker_step'])
            cloud_sync.push_order_to_cloud(ord_step)
            lt_114_after = next(
                o for o in store_docs['station_config']['live_tracker']['orders'] if o['order_number'] == 114
            )
            self.assertEqual(lt_114_after['tracker_step'], 3)
            self.assertEqual(store_docs['customer_orders']['app_cloud_1']['tracker_step'], 3)

            # Stale order from previous station_epoch is expired instead of colliding
            store_docs['customer_orders']['app_stale_epoch'] = {
                'customer_uid': 'uid-old',
                'customer_name': 'Old User',
                'station_epoch': 'old_epoch_000',
                'items': [{'menu_item_id': 999, 'frankie_name': 'Classic Veg Frankie', 'quantity': 1}],
                'status': 'Preparing',
                'tracker_step': 1,
                'pos_synced': False,
                'created_at_iso': '2026-12-23T10:00:00+00:00',
            }
            cloud_sync.sync_with_cloud(force=True)
            self.assertFalse(Order.objects.filter(external_ref='app_stale_epoch').exists())
            self.assertEqual(store_docs['customer_orders']['app_stale_epoch']['status'], 'Cancelled')

            # Second pass cannot duplicate the order
            store_docs['customer_orders']['app_cloud_1']['pos_synced'] = False
            cloud_sync.sync_with_cloud(force=True)
            self.assertEqual(Order.objects.filter(external_ref='app_cloud_1').count(), 1)

            # Advance synced order to step 2, then customer requests cancel -> cancelled & Wastage Loss logged
            ord_obj = Order.objects.get(order_number=ord_num)
            ord_obj.tracker_step = 2
            ord_obj.save(update_fields=['tracker_step'])
            wastage_before = StationMeta.objects.get(pk=1).wastage_loss
            store_docs['customer_orders']['app_cloud_1']['tracker_step'] = 2
            store_docs['customer_orders']['app_cloud_1']['status'] = 'Cancelled'
            store_docs['customer_orders']['app_cloud_1']['cancel_requested'] = True
            cloud_sync.sync_with_cloud(force=True)
            self.assertEqual(Order.objects.get(order_number=ord_num).status, 'Cancelled')
            self.assertEqual(store_docs['customer_orders']['app_cloud_1']['status'], 'Cancelled')
            self.assertGreater(StationMeta.objects.get(pk=1).wastage_loss, wastage_before)
            self.assertTrue(StockLog.objects.filter(order_number=ord_num, log_type='Waste').exists())

            # Un-synced order already cancelled by customer app before POS poll -> imports, marks Cancelled & logs Wastage
            wastage_before_pre = StationMeta.objects.get(pk=1).wastage_loss
            store_docs['customer_orders']['app_cloud_precancel'] = {
                'customer_uid': 'uid-2',
                'customer_name': 'Neha Shah',
                'customer_phone': '9000022222',
                'order_type': 'Takeaway / Parcel',
                'table_or_note': '',
                'items': [{'menu_item_id': 999, 'frankie_name': 'Classic Veg Frankie', 'quantity': 1}],
                'status': 'Cancelled',
                'tracker_step': 1,
                'pos_synced': False,
                'cancel_requested': False,
                'created_at_iso': '2026-12-24T10:05:00+00:00',
            }
            cloud_sync.sync_with_cloud(force=True)
            pre_ord = Order.objects.get(external_ref='app_cloud_precancel')
            self.assertEqual(pre_ord.status, 'Cancelled')
            self.assertTrue(store_docs['customer_orders']['app_cloud_precancel']['pos_synced'])
            self.assertGreater(StationMeta.objects.get(pk=1).wastage_loss, wastage_before_pre)
            self.assertTrue(StockLog.objects.filter(order_number=pre_ord.order_number, log_type='Waste').exists())

    def test_customer_api_orders_lookup_isolates_unfiltered_requests_by_email(self):
        with patch('pos.views.verify_firebase_token') as mock_verify:
            mock_verify.return_value = {
                'uid': 'uid-cust-b',
                'email': 'neha.other@example.com',
                'name': 'Neha Shah',
            }
            res = Client().get(
                '/customer-api/orders/lookup/',
                HTTP_AUTHORIZATION='Bearer fake-token-b',
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()['orders'], [])

    def test_cloud_sync_preserves_customizations(self):
        from pos import cloud_sync

        aloo = FrankieVariety.objects.get(name='Classic Veg Aloo Frankie')
        store_docs = {
            'customer_orders': {
                'app_custom_1': {
                    'customer_uid': 'uid-custom-1',
                    'customer_name': 'Ridham Patel',
                    'customer_phone': '9876543210',
                    'order_type': 'Takeaway / Parcel',
                    'payment_method': 'UPI (GPay)',
                    'table_or_note': 'Extra napkins',
                    'items': [
                        {
                            'menu_item_id': aloo.id,
                            'frankie_name': aloo.name,
                            'quantity': 1,
                            'spice_level': 'Extra Spicy',
                            'custom_note': 'No Onion, Extra Crispy',
                        }
                    ],
                    'status': 'Preparing',
                    'tracker_step': 1,
                    'pos_synced': False,
                    'cancel_requested': False,
                    'created_at_iso': '2026-12-28T10:00:00+00:00',
                }
            },
            'station_config': {},
        }

        class FakeDocRef:
            def __init__(self, col_name, doc_id):
                self.col_name = col_name
                self.doc_id = doc_id

            def set(self, data, merge=False):
                col = store_docs.setdefault(self.col_name, {})
                if merge and self.doc_id in col:
                    col[self.doc_id] = {**col[self.doc_id], **data}
                else:
                    col[self.doc_id] = dict(data)

        class FakeSnap:
            def __init__(self, col_name, doc_id, data):
                self.id = doc_id
                self._data = data
                self.reference = FakeDocRef(col_name, doc_id)

            def to_dict(self):
                return dict(self._data)

        class FakeQuery:
            def __init__(self, col_name, field_name, target_val):
                self.col_name = col_name
                self.field_name = field_name
                self.target_val = target_val

            def limit(self, _n):
                return self

            def stream(self):
                col = store_docs.get(self.col_name, {})
                return [
                    FakeSnap(self.col_name, k, v)
                    for k, v in col.items()
                    if v.get(self.field_name) == self.target_val
                ]

        class FakeCollection:
            def __init__(self, name):
                self.name = name

            def where(self, filter=None):
                return FakeQuery(self.name, filter.field_path, filter.value)

            def document(self, doc_id):
                return FakeDocRef(self.name, doc_id)

        class FakeFirestore:
            def collection(self, name):
                return FakeCollection(name)

        cloud_sync._LAST_POLL_TS = 0.0
        cloud_sync._MENU_PUSHED_ONCE = False
        cloud_sync._LAST_TRACKER_HASH = None

        with override_settings(
            ENABLE_CLOUD_SYNC=True,
            FIREBASE_WEB_CONFIG={
                'apiKey': 'AIzaSyTest123456',
                'authDomain': 'frankie-station-dc4a1.firebaseapp.com',
                'projectId': 'frankie-station-dc4a1',
                'appId': '1:12345:web:67890',
            },
        ), patch('pos.cloud_sync.get_firestore_client', return_value=FakeFirestore()):
            cloud_sync.sync_with_cloud(force=True)

            doc = store_docs['customer_orders']['app_custom_1']
            self.assertTrue(doc['pos_synced'])
            self.assertEqual(doc['items'][0]['spice_level'], 'Extra Spicy')
            self.assertEqual(doc['items'][0]['custom_note'], 'No Onion, Extra Crispy')
            self.assertIn('Extra Spicy • No Onion, Extra Crispy', doc['customizations_summary'])

            pos_ord = Order.objects.get(external_ref='app_custom_1')
            self.assertEqual(pos_ord.payment_method, 'UPI (GPay)')
            pos_item = pos_ord.items.first()
            self.assertEqual(pos_item.spice_level, 'Extra Spicy')
            self.assertEqual(pos_item.custom_note, 'No Onion, Extra Crispy')

        state = build_state_payload(sync_cloud=False)
        matching = next(o for o in state['orders'] if o['order_number'] == pos_ord.order_number)
        self.assertEqual(matching['items'][0]['spice_level'], 'Extra Spicy')
        self.assertEqual(matching['items'][0]['custom_note'], 'No Onion, Extra Crispy')
        self.assertIn('No Onion, Extra Crispy', matching['customizations_summary'])


class PaymentsReportTests(TestCase):
    def setUp(self):
        seed_demo_data(force=True)
        self.admin_client, self.admin_user = _create_staff_client(
            uid='pay-admin-uid',
            email='payadmin@frankiestation.com',
            full_name='Vihan Patel',
            role=StaffProfile.ROLE_ADMIN,
        )
        self.cashier_client, self.cashier_user = _create_staff_client(
            uid='pay-cashier-uid',
            email='paycashier@frankiestation.com',
            full_name='Riya Sharma',
            role=StaffProfile.ROLE_CASHIER,
        )

    def test_payments_accessible_for_both_admin_and_cashier_with_all_methods(self):
        for cl, role_name in ((self.admin_client, 'admin'), (self.cashier_client, 'cashier')):
            page_res = cl.get('/')
            self.assertEqual(page_res.status_code, 200, f'Index failed for {role_name}')
            self.assertContains(page_res, 'data-tab="payments"')
            self.assertContains(page_res, 'id="view-payments"')
            self.assertContains(page_res, 'id="tray-payment-pills"')
            self.assertContains(page_res, 'Cash on Delivery')
            self.assertContains(page_res, 'Online Payments')
            self.assertContains(page_res, 'id="tray-online-apps-panel"')
            self.assertContains(page_res, 'Google Pay')
            self.assertContains(page_res, 'Paytm')
            self.assertContains(page_res, 'PhonePe')
            self.assertContains(page_res, 'Other UPI App')
            self.assertNotContains(page_res, 'data-pos-app-method="Razorpay (Online)"')
            self.assertNotContains(page_res, 'data-pos-pay="Card (POS)"')
            self.assertContains(page_res, 'id="var-search-dropdown"')
            self.assertContains(page_res, 'id="inv-search-dropdown"')
            self.assertContains(page_res, 'id="btn-var-search-clear"')
            self.assertContains(page_res, 'id="btn-inv-search-clear"')

        css_path = os.path.join(os.path.dirname(__file__), 'static', 'pos', 'css', 'styles.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css_src = f.read()
        self.assertIn('body > :not(#modal-receipt)', css_src)
        self.assertIn('page-break-inside: avoid', css_src)
        self.assertIn('max-width: 100% !important', css_src)
        self.assertIn('min-height: 230mm !important', css_src)
        self.assertIn('#1e293b !important', css_src)
        self.assertIn("html[data-theme='beige'] .order-type-btn.active", css_src)
        self.assertIn('.receipt-type-tag', css_src)
        self.assertIn('receipt-logo-badge', css_src)
        self.assertNotIn('visibility: hidden;\n  }\n\n  #modal-receipt', css_src)

        for cli in (self.admin_client, self.cashier_client):
            p = cli.get('/').content.decode('utf-8')
            self.assertIn('id="modal-low-stock-alert"', p)
            self.assertIn('id="low-stock-popup-body"', p)
            self.assertIn('id="btn-low-stock-ok"', p)
            self.assertIn('id="tray-customer-phone"', p)
            self.assertIn('Customer Name *', p)
            self.assertIn('Phone Number *', p)
            self.assertIn('id="tray-table-note"', p)
            self.assertIn('Table # / Pickup Number *', p)
            self.assertIn('id="modal-tray-customize"', p)
            self.assertIn('id="tray-upi-qr-card"', p)
            self.assertIn('id="tray-upi-qr-svg"', p)
            self.assertIn('id="btn-expand-upi-qr"', p)
            self.assertIn('id="modal-pos-upi-qr"', p)
            self.assertIn('upi_qr.js', p)

        with patch.dict(os.environ, {'SHOP_UPI_ID': 'frankie@okicici', 'SHOP_UPI_NAME': 'Frankie Station'}):
            st_upi = self.cashier_client.get('/api/state/').json()['state']
        self.assertEqual(st_upi.get('upi_config'), {'upi_id': 'frankie@okicici', 'upi_name': 'Frankie Station'})

        js_path = os.path.join(os.path.dirname(__file__), 'static', 'pos', 'js', 'app.js')
        with open(js_path, 'r', encoding='utf-8') as f:
            js_src = f.read()
        self.assertNotIn('receipt-status-tag', js_src)
        self.assertNotIn('receipt-source-tag', js_src)
        self.assertIn('receipt-type-tag', js_src)
        self.assertIn('Please enter the customer name!', js_src)
        self.assertIn('Please enter the table or pickup number!', js_src)
        self.assertIn('syncAutoTableNote', js_src)
        self.assertIn('renderPosUpiQr', js_src)

        cvf = FrankieVariety.objects.get(name='Classic Veg Aloo Frankie')
        spf = FrankieVariety.objects.get(name='Schezwan Paneer Frankie')

        # 1) Counter POS Card order
        res_card = self.cashier_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': spf.id, 'quantity': 1}],
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Aarav Card',
                'payment_method': 'Card (RuPay Card)',
            }),
            content_type='application/json',
        )
        self.assertEqual(res_card.status_code, 200)
        card_total = res_card.json()['order']['total']

        # 2) App Online UPI order
        res_online = self.admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': cvf.id, 'quantity': 2}],
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Meera GPay',
                'payment_method': 'UPI (Google Pay)',
            }),
            content_type='application/json',
        )
        self.assertEqual(res_online.status_code, 200)
        online_total = res_online.json()['order']['total']

        # 3) Cash on Delivery order
        res_cod = self.cashier_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': cvf.id, 'quantity': 1}],
                'order_type': 'Dine-In / Stall',
                'customer_note': 'Kabir COD',
                'payment_method': 'Cash on Delivery',
            }),
            content_type='application/json',
        )
        self.assertEqual(res_cod.status_code, 200)
        cod_total = res_cod.json()['order']['total']

        # Cashier & Admin both get identical live Payments breakdown & method filters
        p_all = self.cashier_client.get('/api/payments/?period=today').json()['payments']
        self.assertGreaterEqual(p_all['summary']['card_amount'], card_total)
        self.assertGreaterEqual(p_all['summary']['online_amount'], online_total)
        self.assertGreaterEqual(p_all['summary']['cod_amount'], cod_total)
        self.assertEqual(
            p_all['summary']['total_collected'],
            p_all['summary']['online_amount'] + p_all['summary']['cod_amount'] + p_all['summary']['card_amount'],
        )

        # Card filter returns Aarav Card & excludes Meera GPay / Kabir COD
        p_card = self.admin_client.get('/api/payments/?period=today&method=card').json()['payments']
        card_names = [r['customer_name'] for r in p_card['rows']]
        self.assertIn('Aarav Card', card_names)
        self.assertNotIn('Meera GPay', card_names)
        self.assertNotIn('Kabir COD', card_names)

        # Online filter returns Meera GPay
        p_online = self.cashier_client.get('/api/payments/?period=today&method=online').json()['payments']
        online_names = [r['customer_name'] for r in p_online['rows']]
        self.assertIn('Meera GPay', online_names)
        self.assertNotIn('Aarav Card', online_names)

        # Search by customer name + method filter
        p_cod_search = self.cashier_client.get('/api/payments/?period=today&method=cod&q=Kabir').json()['payments']
        self.assertEqual([r['customer_name'] for r in p_cod_search['rows']], ['Kabir COD'])

        # Excel export succeeds for Cashier and Admin and returns valid OOXML zip
        import io
        import zipfile
        xlsx_res = self.cashier_client.get('/api/payments/export/?period=all')
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertIn('spreadsheetml', xlsx_res['Content-Type'])
        with zipfile.ZipFile(io.BytesIO(xlsx_res.content), 'r') as zf:
            self.assertIn('xl/worksheets/sheet1.xml', zf.namelist())
            xml_txt = zf.read('xl/worksheets/sheet1.xml').decode('utf-8')
            self.assertIn('Aarav Card', xml_txt)
            self.assertIn('Meera GPay', xml_txt)
            self.assertIn('Kabir COD', xml_txt)

    def test_sauces_and_chutneys_use_kg_and_deduct_cleanly(self):
        sauces = list(Ingredient.objects.filter(category='Sauces & Chutneys').order_by('display_order'))
        self.assertEqual(
            [(s.name, s.unit) for s in sauces],
            [
                ('Eggless Garlic Mayo', 'kg'),
                ('Mint Coriander Chutney', 'kg'),
                ('Spicy Schezwan Sauce', 'kg'),
                ('Pizza & Mexicana Sauce', 'kg'),
                ('Smoky BBQ & Chipotle Sauce', 'kg'),
            ],
        )
        mayo = Ingredient.objects.get(name='Eggless Garlic Mayo')
        chutney = Ingredient.objects.get(name='Mint Coriander Chutney')
        schezwan = Ingredient.objects.get(name='Spicy Schezwan Sauce')
        self.assertAlmostEqual(mayo.current_stock, 1.335, places=4)
        self.assertAlmostEqual(mayo.cost_per_unit, 280.0, places=2)
        self.assertAlmostEqual(chutney.target_stock, 1.6, places=4)
        self.assertAlmostEqual(schezwan.min_alert, 0.3, places=4)

        aloo = FrankieVariety.objects.get(name='Classic Veg Aloo Frankie')
        aloo_bom = {ri.ingredient.name: ri.quantity for ri in aloo.recipe_items.all()}
        self.assertAlmostEqual(aloo_bom['Eggless Garlic Mayo'], 0.015, places=4)
        self.assertAlmostEqual(aloo_bom['Mint Coriander Chutney'], 0.02, places=4)

        # Verify exact Decimal capacity (0.045 // 0.015 == 3, avoiding binary-float // 2 bug)
        from pos.models import calc_can_make
        self.assertEqual(calc_can_make(0.045, 0.015), 3)

        # Place 2 Classic Veg Aloo Frankies -> deducts 0.03 kg mayo and 0.04 kg chutney
        res = self.admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'items': [{'variety_id': aloo.id, 'quantity': 2}],
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Sauce KG Check',
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        mayo.refresh_from_db()
        chutney.refresh_from_db()
        self.assertAlmostEqual(mayo.current_stock, 1.305, places=4)
        self.assertAlmostEqual(chutney.current_stock, 1.06, places=4)

        # Verify migration converts legacy ml sauces, recipes, and deducted_payload to kg
        import importlib
        mig_mod = importlib.import_module('pos.migrations.0008_sauces_chutneys_kg')
        from django.apps import apps
        mayo.unit = 'ml'
        mayo.current_stock = 2259.0
        mayo.target_stock = 2500.0
        mayo.min_alert = 300.0
        mayo.cost_per_unit = 0.28
        mayo.save()
        ri = RecipeItem.objects.get(frankie=aloo, ingredient=mayo)
        ri.quantity = 15.0
        ri.save()
        ord_obj = Order.objects.get(order_number=res.json()['order']['order_number'])
        ord_obj.deducted_payload = {str(mayo.id): 30.0}
        ord_obj.save()

        # Simulate only mayo in ml by skipping chutney/schezwan (already kg)
        mig_mod.convert_sauces_and_chutneys_to_kg(apps, None)
        mayo.refresh_from_db()
        ri.refresh_from_db()
        ord_obj.refresh_from_db()
        self.assertEqual(mayo.unit, 'kg')
        self.assertAlmostEqual(mayo.current_stock, 2.259, places=4)
        self.assertAlmostEqual(mayo.target_stock, 2.5, places=4)
        self.assertAlmostEqual(mayo.min_alert, 0.3, places=4)
        self.assertAlmostEqual(mayo.cost_per_unit, 280.0, places=2)
        self.assertAlmostEqual(ri.quantity, 0.015, places=4)
        self.assertAlmostEqual(ord_obj.deducted_payload[str(mayo.id)], 0.03, places=4)

    def test_got_it_whatsapp_confirmation_for_admin_and_cashier(self):
        from .whatsapp_service import build_track_url, build_wa_me_url, extract_indian_mobile

        self.assertEqual(extract_indian_mobile('Vihan Patel • 8780943448'), '918780943448')
        self.assertEqual(build_track_url(123), 'https://frankie-station-dc4a1.web.app/orders/123/track/')

        sample = {
            'order_number': 123,
            'order_type': 'Takeaway / Parcel',
            'customer_note': 'Vihan Patel • 8780943448',
            'total': 116,
            'items': [{'quantity': 1, 'frankie_name': 'Classic Veg Frankie', 'spice_level': 'Medium', 'custom_note': ''}],
        }
        wa_url = build_wa_me_url(sample)
        self.assertTrue(wa_url.startswith('https://wa.me/918780943448?text='))
        self.assertIn('assures%20you%20that%20you%20will%20get%20the%20best', wa_url)
        self.assertNotIn('Track', wa_url)
        self.assertNotIn('%2Ftrack%2F', wa_url)

        admin_client, _ = _create_staff_client('gotit_admin', 'ga@frankiestation.com', 'Vihan Patel', role=StaffProfile.ROLE_ADMIN)
        cashier_client, _ = _create_staff_client('gotit_cashier', 'gc@frankiestation.com', 'Raj Cashier', role=StaffProfile.ROLE_CASHIER)
        classic = FrankieVariety.objects.get(name='Classic Veg Frankie')

        p1 = admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Vihan Patel • 8780943448',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']
        p2 = cashier_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Meera Shah • 9898989898',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']

        # Both Admin and Cashier clicking Got It keep order at Step 1 (Order Received) without Track button in wa_url
        with patch.dict(os.environ, {'WHATSAPP_PHONE_NUMBER_ID': '', 'WHATSAPP_ACCESS_TOKEN': ''}):
            r_adm = admin_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p1['order_number']]}),
                content_type='application/json',
            )
            r_csh = cashier_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p2['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_adm.status_code, 200)
        self.assertEqual(r_csh.status_code, 200)
        self.assertFalse(r_adm.json()['any_auto_sent'])
        self.assertEqual(r_adm.json()['results'][0]['phone'], '918780943448')
        self.assertNotIn('Track', r_adm.json()['results'][0]['wa_url'])
        self.assertEqual(Order.objects.get(order_number=p1['order_number']).tracker_step, 1)
        self.assertEqual(Order.objects.get(order_number=p2['order_number']).tracker_step, 1)

        # With Meta Cloud API credentials configured -> sends clean text confirmation WITHOUT Track Order button
        class _DummyResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"messages":[{"id":"wamid.gotit123"}]}'

        captured = []

        def _fake_open(req, timeout=6):
            captured.append({'url': req.full_url, 'body': json.loads(req.data.decode('utf-8'))})
            return _DummyResp()

        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': '',
                'WHATSAPP_TEMPLATE_NAME': 'frankie_order_confirmed',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_open):
            r_auto = cashier_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p2['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_auto.status_code, 200)
        self.assertTrue(r_auto.json()['any_auto_sent'])
        self.assertEqual(captured[0]['body']['type'], 'text')
        self.assertIn('received & confirmed', captured[0]['body']['text']['body'])
        self.assertNotIn('Track Order', json.dumps(captured[0]['body']))
        self.assertNotIn('/track/', json.dumps(captured[0]['body']))

        # Optional buttonless WHATSAPP_CONFIRM_TEMPLATE_NAME sends body-only template (NO button component)
        captured.clear()
        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': 'frankie_order_received_only',
                'WHATSAPP_TEMPLATE_LANG': 'en',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_open):
            r_tpl = admin_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p1['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_tpl.status_code, 200)
        self.assertTrue(r_tpl.json()['any_auto_sent'])
        self.assertEqual(captured[0]['body']['to'], '918780943448')
        self.assertEqual(captured[0]['body']['type'], 'template')
        self.assertEqual(captured[0]['body']['template']['name'], 'frankie_order_received_only')
        self.assertEqual(len(captured[0]['body']['template']['components']), 1)
        self.assertNotIn('Track Order', json.dumps(captured[0]['body']))
        self.assertNotIn('/track/', json.dumps(captured[0]['body']))

        # Calling Got It a second time (e.g. second open tab) MUST NOT send a duplicate WhatsApp message!
        captured.clear()
        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': '',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_open):
            r_dup = cashier_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p1['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_dup.status_code, 200)
        self.assertTrue(r_dup.json()['any_auto_sent'])
        self.assertTrue(r_dup.json()['results'][0].get('already_sent'))
        self.assertEqual(len(captured), 0)

        # Auto-dispatch on Customer App order arrival sends once without Track button, and Got It skips duplicate!
        from .whatsapp_service import dispatch_customer_app_confirmation_sync

        p_app = admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Karan • 8780943448',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']
        captured.clear()
        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': '',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_open):
            auto_res = dispatch_customer_app_confirmation_sync(p_app['order_number'])
            r_gotit_after_auto = admin_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p_app['order_number']]}),
                content_type='application/json',
            )
        self.assertTrue(auto_res['sent'])
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]['body']['type'], 'text')
        self.assertNotIn('Track Order', json.dumps(captured[0]['body']))
        self.assertTrue(r_gotit_after_auto.json()['results'][0].get('already_sent'))

        from pos.cloud_sync import _is_web_server_process, start_cloud_watcher_if_enabled

        with patch.object(sys, 'argv', ['manage.py', 'runserver']), patch.dict(os.environ, {'RUN_MAIN': 'true', 'POS_ENABLE_CLOUD_SYNC': 'false'}):
            self.assertTrue(_is_web_server_process())
            self.assertFalse(start_cloud_watcher_if_enabled())

        p3 = admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Error Check • 8780943448',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']

        # Meta API error surfaces non-crashing detail without leaking token
        import io
        import urllib.error

        fake_http_err = urllib.error.HTTPError(
            'https://graph.facebook.com',
            400,
            'Bad Request',
            {},
            io.BytesIO(b'{"error":{"message":"Template name does not exist in English"}}'),
        )
        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': 'missing_tpl',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=fake_http_err):
            r_err = admin_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p3['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_err.status_code, 200)
        self.assertFalse(r_err.json()['any_auto_sent'])
        self.assertIn('Template name does not exist', r_err.json()['results'][0]['detail'])

        # Pending template falls back cleanly to plain text confirmation (NO Track button)
        fallback_calls = []

        def _fake_pending_then_ok(req, timeout=6):
            fallback_calls.append(json.loads(req.data.decode('utf-8')))
            if len(fallback_calls) == 1:
                raise urllib.error.HTTPError(
                    'https://graph.facebook.com',
                    400,
                    'Bad Request',
                    {},
                    io.BytesIO(b'{"error":{"message":"Template name does not exist yet"}}'),
                )
            return _DummyResp()

        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_CONFIRM_TEMPLATE_NAME': 'frankie_order_received_only',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_pending_then_ok):
            r_fb = cashier_client.post(
                '/api/orders/confirm-got-it/',
                data=json.dumps({'order_numbers': [p3['order_number']]}),
                content_type='application/json',
            )
        self.assertEqual(r_fb.status_code, 200)
        self.assertTrue(r_fb.json()['any_auto_sent'])
        self.assertEqual(len(fallback_calls), 2)
        self.assertEqual(fallback_calls[0]['type'], 'template')
        self.assertEqual(fallback_calls[1]['type'], 'text')
        self.assertNotIn('Track Order', json.dumps(fallback_calls[1]))

    def test_cancelled_order_popup_markup_and_got_it_skips_cancelled(self):
        admin_client, _ = _create_staff_client('can_pop_adm', 'cpa@frankiestation.com', 'Admin', role=StaffProfile.ROLE_ADMIN)
        cashier_client, _ = _create_staff_client('can_pop_csh', 'cpc@frankiestation.com', 'Cashier', role=StaffProfile.ROLE_CASHIER)

        for cli in (admin_client, cashier_client):
            page = cli.get('/')
            self.assertEqual(page.status_code, 200)
            html = page.content.decode('utf-8')
            self.assertIn('id="modal-cancelled-order-alert"', html)
            self.assertIn('id="btn-cancelled-order-ok"', html)
            self.assertIn('Order Cancelled!', html)

        # Cancelled order is ignored by confirm-got-it (never sends confirmation WhatsApp)
        classic = FrankieVariety.objects.get(name='Classic Veg Frankie')
        ord_res = admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Ria • 9898989898',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']
        admin_client.post(f"/api/orders/{ord_res['order_number']}/cancel/", data='{}', content_type='application/json')
        got_res = admin_client.post(
            '/api/orders/confirm-got-it/',
            data=json.dumps({'order_numbers': [ord_res['order_number']]}),
            content_type='application/json',
        )
        self.assertEqual(got_res.status_code, 200)
        self.assertEqual(got_res.json()['results'], [])

    def test_counter_receipt_done_whatsapp_pdf_and_no_track_button(self):
        from unittest.mock import patch
        from .whatsapp_service import build_wa_me_receipt_url, build_whatsapp_receipt_caption

        admin_client, _ = _create_staff_client('rcpt_adm', 'ra@frankiestation.com', 'Admin', role=StaffProfile.ROLE_ADMIN)
        cashier_client, _ = _create_staff_client('rcpt_csh', 'rc@frankiestation.com', 'Cashier', role=StaffProfile.ROLE_CASHIER)

        # Verify receipt Done button markup & frontend trigger
        page = cashier_client.get('/')
        self.assertEqual(page.status_code, 200)
        html = page.content.decode('utf-8')
        self.assertIn('id="btn-receipt-done"', html)
        self.assertNotIn('id="btn-receipt-done" data-close', html)

        app_js_path = os.path.join(os.path.dirname(__file__), 'static', 'pos', 'js', 'app.js')
        with open(app_js_path, 'r', encoding='utf-8') as f:
            js_src = f.read()
        self.assertIn('/send-receipt-whatsapp/', js_src)
        self.assertIn('sendWhatsappOnDone: true', js_src)

        classic = FrankieVariety.objects.get(name='Classic Veg Frankie')
        placed = cashier_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'Hi • 8780943448 • Table 3',
                'payment_method': 'UPI (PhonePe)',
                'items': [{'variety_id': classic.id, 'quantity': 1, 'spice_level': 'Extra Spicy', 'custom_note': 'No Onion'}],
            }),
            content_type='application/json',
        ).json()['order']
        ord_num = placed['order_number']

        # PDF endpoint returns valid single-page PDF for both Cashier and Admin
        for cli in (cashier_client, admin_client):
            pdf_res = cli.get(f'/api/orders/{ord_num}/receipt.pdf')
            self.assertEqual(pdf_res.status_code, 200)
            self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
            self.assertTrue(pdf_res.content.startswith(b'%PDF-'))

        # Anonymous requests cannot fetch PDF or trigger WhatsApp
        anon = Client()
        self.assertEqual(anon.get(f'/api/orders/{ord_num}/receipt.pdf').status_code, 401)
        self.assertEqual(anon.post(f'/api/orders/{ord_num}/send-receipt-whatsapp/', data='{}', content_type='application/json').status_code, 401)

        # Caption and wa.me fallback contain order confirmation & NO Track Order link
        caption = build_whatsapp_receipt_caption(placed)
        self.assertIn(f'#{ord_num}', caption)
        self.assertIn('received & confirmed', caption)
        self.assertNotIn('Track Order', caption)
        self.assertNotIn('/track/', caption)
        self.assertNotIn('track', build_wa_me_receipt_url(placed).lower())

        # Unconfigured Meta API reports clean skipped reason without crashing
        with patch.dict(os.environ, {'WHATSAPP_PHONE_NUMBER_ID': '', 'WHATSAPP_ACCESS_TOKEN': ''}):
            r_unconf = cashier_client.post(f'/api/orders/{ord_num}/send-receipt-whatsapp/', data='{}', content_type='application/json')
        self.assertEqual(r_unconf.status_code, 200)
        self.assertFalse(r_unconf.json()['result']['sent'])
        self.assertEqual(r_unconf.json()['result']['reason'], 'whatsapp_api_not_configured')

        # Configured Meta API (even when WHATSAPP_TEMPLATE_NAME='frankie_order_confirmed' is set!):
        # must upload PDF to /media and send document message WITHOUT Track Order button
        calls = []

        class _MediaOrMsgResp:
            def __init__(self, body_dict):
                self._raw = json.dumps(body_dict).encode('utf-8')

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return self._raw

        def _fake_meta(req, timeout=10):
            calls.append({'url': req.full_url, 'data': req.data, 'ctype': req.get_header('Content-type') or ''})
            if req.full_url.endswith('/media'):
                return _MediaOrMsgResp({'id': 'media-pdf-999'})
            return _MediaOrMsgResp({'messaging_product': 'whatsapp', 'messages': [{'id': 'wamid.receipt.1'}]})

        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_TEMPLATE_NAME': 'frankie_order_confirmed',
                'WHATSAPP_RECEIPT_TEMPLATE_NAME': '',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_meta):
            r_sent = cashier_client.post(f'/api/orders/{ord_num}/send-receipt-whatsapp/', data='{}', content_type='application/json')

        self.assertEqual(r_sent.status_code, 200)
        self.assertTrue(r_sent.json()['result']['sent'])
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0]['url'].endswith('/5551234/media'))
        self.assertIn('multipart/form-data', calls[0]['ctype'])
        self.assertIn(b'%PDF-', calls[0]['data'])
        self.assertIn(f'Frankie_Station_Receipt_{ord_num}.pdf'.encode('ascii'), calls[0]['data'])

        msg_body = json.loads(calls[1]['data'].decode('utf-8'))
        self.assertEqual(msg_body['to'], '918780943448')
        self.assertEqual(msg_body['type'], 'document')
        self.assertEqual(msg_body['document']['id'], 'media-pdf-999')
        self.assertEqual(msg_body['document']['filename'], f'Frankie_Station_Receipt_{ord_num}.pdf')
        self.assertIn(f'#{ord_num}', msg_body['document']['caption'])
        self.assertNotIn('Track Order', json.dumps(msg_body))
        self.assertNotIn('/track/', json.dumps(msg_body))

        # Second call for the same order (e.g. another tab) sends ZERO duplicate WhatsApp PDF!
        ord2 = admin_client.post(
            '/api/orders/place/',
            data=json.dumps({
                'order_type': 'Takeaway / Parcel',
                'customer_note': 'TplCheck • 8780943448 • Table 5',
                'payment_method': 'UPI (GPay)',
                'items': [{'variety_id': classic.id, 'quantity': 1}],
            }),
            content_type='application/json',
        ).json()['order']
        ord2_num = ord2['order_number']

        calls.clear()
        with patch.dict(
            os.environ,
            {
                'WHATSAPP_PHONE_NUMBER_ID': '5551234',
                'WHATSAPP_ACCESS_TOKEN': 'tok-xyz',
                'WHATSAPP_TEMPLATE_NAME': 'frankie_order_confirmed',
                'WHATSAPP_RECEIPT_TEMPLATE_NAME': 'frankie_order_receipt',
                'WHATSAPP_TEMPLATE_LANG': 'en',
            },
        ), patch('pos.whatsapp_service.urllib.request.urlopen', side_effect=_fake_meta):
            r_tpl = cashier_client.post(f'/api/orders/{ord2_num}/send-receipt-whatsapp/', data='{}', content_type='application/json')
            r_tpl_dup = admin_client.post(f'/api/orders/{ord2_num}/send-receipt-whatsapp/', data='{}', content_type='application/json')

        self.assertEqual(r_tpl.status_code, 200)
        self.assertTrue(r_tpl.json()['result']['sent'])
        self.assertEqual(len(calls), 2)
        self.assertTrue(r_tpl_dup.json()['result'].get('already_sent'))
        tpl_body = json.loads(calls[1]['data'].decode('utf-8'))
        self.assertEqual(tpl_body['type'], 'template')
        self.assertEqual(tpl_body['template']['name'], 'frankie_order_receipt')
        self.assertEqual(tpl_body['template']['components'][0]['type'], 'header')
        self.assertEqual(tpl_body['template']['components'][0]['parameters'][0]['document']['id'], 'media-pdf-999')
        self.assertEqual(tpl_body['template']['components'][1]['type'], 'body')
        self.assertEqual(len(tpl_body['template']['components']), 2)
        self.assertNotIn('Track Order', json.dumps(tpl_body))

        # Cancelled order returns 400 on send-receipt-whatsapp
        admin_client.post(f'/api/orders/{ord_num}/cancel/', data='{}', content_type='application/json')
        r_can = admin_client.post(f'/api/orders/{ord_num}/send-receipt-whatsapp/', data='{}', content_type='application/json')
        self.assertEqual(r_can.status_code, 400)

    def test_pos_new_order_bell_chime_controls_and_script_present(self):
        admin_client, _ = _create_staff_client('bell_adm', 'ba@frankiestation.com', 'Admin', role=StaffProfile.ROLE_ADMIN)
        cashier_client, _ = _create_staff_client('bell_csh', 'bc@frankiestation.com', 'Cashier', role=StaffProfile.ROLE_CASHIER)

        for cli in (admin_client, cashier_client):
            page = cli.get('/')
            self.assertEqual(page.status_code, 200)
            html = page.content.decode('utf-8')
            self.assertIn('id="row-pos-sound-toggle"', html)
            self.assertIn('id="pill-pos-sound"', html)
            self.assertIn('id="pos-sound-val"', html)
            self.assertIn('id="btn-pos-test-sound"', html)
            self.assertIn('New Order Bell Chime', html)

        app_js_path = os.path.join(os.path.dirname(__file__), 'static', 'pos', 'js', 'app.js')
        with open(app_js_path, 'r', encoding='utf-8') as f:
            js_src = f.read()
        self.assertIn('POS_CHIME_PATTERNS', js_src)
        self.assertIn('playPosAlertSound', js_src)
        self.assertIn("playPosAlertSound('new-order')", js_src)
        self.assertIn("playPosAlertSound('cancelled')", js_src)

    def test_customer_feedback_api_cloud_sync_and_pos_view(self):
        from pos.cloud_sync import FIRESTORE_RULES_SNIPPET, _pull_pending_feedback

        self.assertIn('customer_feedback', FIRESTORE_RULES_SNIPPET)
        admin_client, _ = _create_staff_client('fb_adm', 'fba@frankiestation.com', 'Admin', role=StaffProfile.ROLE_ADMIN)
        cashier_client, _ = _create_staff_client('fb_csh', 'fbc@frankiestation.com', 'Cashier', role=StaffProfile.ROLE_CASHIER)

        # Direct Customer API feedback creation + idempotency
        with patch('pos.views.verify_firebase_token', return_value={'uid': 'cust-1', 'email': 'vihan@example.com', 'name': 'Vihan Patel'}):
            res1 = Client().post(
                '/customer-api/feedback/',
                data=json.dumps({
                    'client_feedback_id': 'fb_ext_101',
                    'rating': 5,
                    'comment': 'Hot cheese frankie arrived super fast!',
                    'customer_name': 'Vihan Patel',
                    'customer_phone': '8780943448',
                    'order_number': 142,
                    'source': 'Android App',
                }),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer fake-cust-token',
            )
            res2 = Client().post(
                '/customer-api/feedback/',
                data=json.dumps({
                    'client_feedback_id': 'fb_ext_101',
                    'rating': 5,
                    'comment': 'Duplicate retry',
                    'customer_name': 'Vihan Patel',
                }),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer fake-cust-token',
            )
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(CustomerFeedback.objects.filter(external_ref='fb_ext_101').count(), 1)

        # Cloud sync pulls pending customer_feedback docs and stamps pos_synced=True
        class _Snap:
            def __init__(self, doc_id, data):
                self.id = doc_id
                self._data = data
                self.stamped = None
                self.reference = self

            def to_dict(self):
                return dict(self._data)

            def set(self, patch_data, merge=False):
                self.stamped = patch_data

        snap = _Snap('fb_cloud_202', {
            'customer_name': 'Meet Patel',
            'customer_phone': '9876543210',
            'rating': 3,
            'comment': 'Could use extra green chutney',
            'order_number': 143,
            'source': 'Customer Web App',
            'pos_synced': False,
        })

        class _Query:
            def where(self, filter=None):
                return self

            def limit(self, n):
                return self

            def stream(self):
                return [snap]

        class _Db:
            def collection(self, name):
                assert name == 'customer_feedback'
                return _Query()

        self.assertTrue(_pull_pending_feedback(_Db()))
        self.assertIsNotNone(snap.stamped)
        self.assertTrue(snap.stamped['pos_synced'])

        state_payload = build_state_payload(user=self.admin_user)
        self.assertEqual(state_payload['feedback_stats']['total'], 2)
        self.assertEqual(state_payload['feedback_stats']['avg_rating'], 4.0)
        self.assertEqual(state_payload['feedback_stats']['five_star_count'], 1)
        self.assertEqual(state_payload['feedback_stats']['low_rating_count'], 1)

        for cli in (admin_client, cashier_client):
            page = cli.get('/')
            self.assertEqual(page.status_code, 200)
            html = page.content.decode('utf-8')
            self.assertIn('id="view-feedback"', html)
            self.assertIn('id="nav-feedback-badge"', html)
            self.assertIn('id="dash-feedback-list"', html)

    def test_order_lists_kanban_board_no_website_tracker_and_direct_upi_qr(self):
        from pathlib import Path

        static_root = Path(__file__).resolve().parent / 'static' / 'pos'
        tmpl_root = Path(__file__).resolve().parent / 'templates' / 'pos'
        js_src = (static_root / 'js' / 'app.js').read_text(encoding='utf-8')
        css_src = (static_root / 'css' / 'styles.css').read_text(encoding='utf-8')
        html_src = (tmpl_root / 'index.html').read_text(encoding='utf-8')

        # Order Lists sidebar nav right under POS & Orders; Kitchen Queue & Kanban Board live in Order Lists (NOT in POS & Orders)
        self.assertIn('data-tab="order-lists"', html_src)
        self.assertIn('id="view-order-lists"', html_src)
        self.assertIn('id="kanban-board"', html_src)
        self.assertIn('id="order-lists-kitchen-card"', html_src)
        self.assertLess(html_src.index('data-tab="pos"'), html_src.index('data-tab="order-lists"'))
        self.assertLess(html_src.index('data-tab="order-lists"'), html_src.index('data-tab="dashboard"'))
        pos_section = html_src[html_src.index('id="view-pos"') : html_src.index('id="view-dashboard"')]
        ol_section = html_src[html_src.index('id="view-order-lists"') :]
        pos_left = pos_section[: pos_section.index('<aside class="pos-tray-wrap">')]
        pos_right = pos_section[pos_section.index('<aside class="pos-tray-wrap">') :]
        self.assertNotIn('id="pos-menu-tbody"', pos_section)
        self.assertNotIn('id="kitchen-queue-list"', pos_section)
        self.assertIn('id="pos-top-selling-card"', pos_left)
        self.assertNotIn('id="pos-top-selling-card"', pos_right)
        self.assertIn('id="kitchen-queue-list"', ol_section)
        self.assertIn('id="kanban-board"', ol_section)
        self.assertNotIn('Kanban board synced live with Customer App Track Order', ol_section)
        self.assertIn('id="kanban-source-stats"', ol_section)
        self.assertIn('id="kanban-count-app"', ol_section)
        self.assertIn('id="kanban-count-pos"', ol_section)
        self.assertIn('id="kanban-count-total"', ol_section)
        self.assertIn('frankie-logo', html_src)
        self.assertIn('frankie-logo', js_src)
        self.assertNotIn('id="view-tracker"', html_src)
        self.assertNotIn('js-track-order', js_src)
        self.assertIn('function renderOrderListsBoard(', js_src)
        self.assertIn('Advance Step', js_src)

        # Cancel Order works across Kitchen Queue, Logs, Kanban Order Lists & Payments
        self.assertIn('function renderAdminCancelBtn(', js_src)
        self.assertIn("renderAdminCancelBtn(o.order_number, 'btn-cancel-soft', 'Cancel Order', o.status)", js_src)
        self.assertIn("renderAdminCancelBtn(lg.order_number, 'btn-cancel-order-pill', 'Cancel Order', logOrder.status)", js_src)
        self.assertIn("renderAdminCancelBtn(o.order_number, 'btn-kb-cancel', 'Cancel Order', o.status)", js_src)
        self.assertIn("renderAdminCancelBtn(r.order_number, 'link-action-crimson', 'Cancel Order', r.status)", js_src)
        self.assertIn("const canCancel = isAdmin() || (ord && ord.status === 'Preparing');", js_src)

        # Clicking Google Pay / Paytm / PhonePe / Other UPI App directly pops up QR modal
        panel_idx = js_src.index("trayOnlinePanel.addEventListener('click'")
        panel_block = js_src[panel_idx : panel_idx + 350]
        self.assertIn('openPosQrExpandModal()', panel_block)

        self.assertIn('.btn-cancel-soft', css_src)
        self.assertIn('.btn-cancel-order-pill', css_src)
        self.assertIn('.kanban-board', css_src)
        self.assertIn('.btn-kb-advance', css_src)
        self.assertIn('.dish-group-pill', css_src)

    def test_full_menu_categories_inventory_filters_and_cashier_preparing_cancel(self):
        seed_demo_data(force=True)
        cashier_cli, _ = _create_staff_client(
            uid='uid-multi-cashier',
            email='multicashier@frankiestation.com',
            full_name='Cashier Counter',
            role=StaffProfile.ROLE_CASHIER,
        )
        page = cashier_cli.get('/')
        self.assertEqual(page.status_code, 200)
        html = page.content.decode('utf-8')
        for token in (
            'Search Frankie, Jain Frankie, Quesadillas, Fries &amp; Burgers...',
            'data-cat="Jain Frankie"',
            'data-cat="Quesadillas"',
            'data-cat="Fries"',
            'data-cat="Burgers"',
            'id="inv-dish-pills"',
            'data-dish="Frankie"',
            'data-dish="Quesadillas"',
            'data-dish="Burgers"',
            'data-dish="Fries"',
            'id="var-dish-pills"',
            'id="bom-dish-pills"',
        ):
            self.assertIn(token, html)

        # Exact prices & categories seeded across all menu sections
        self.assertEqual(FrankieVariety.objects.get(name='Frankie Station Sp.', category='Special').selling_price, 160)
        self.assertEqual(FrankieVariety.objects.get(name='Cheese Chilli Paneer Jain Frankie', category='Jain Frankie').selling_price, 130)
        self.assertEqual(FrankieVariety.objects.get(name='Paneer Makhani Quesadilla', category='Quesadillas').selling_price, 230)
        self.assertEqual(FrankieVariety.objects.get(name='Peri Peri Fries', category='Fries').selling_price, 130)
        self.assertEqual(FrankieVariety.objects.get(name='Double Cheese Burger', category='Burgers').selling_price, 130)

        # Ingredients expose dish_groups for Frankie / Quesadillas / Burgers / Fries filtering
        st = build_state_payload(user=self.admin_user)
        by_ing = {i['name']: i for i in st['ingredients']}
        self.assertIn('Quesadillas', by_ing['Tortilla Wrap (Large)']['dish_groups'])
        self.assertIn('Burgers', by_ing['Burger Buns (Sesame)']['dish_groups'])
        self.assertIn('Fries', by_ing['Frozen French Fries']['dish_groups'])
        self.assertIn('Frankie', by_ing['Frankie Roti / Wrap']['dish_groups'])

        # Cashier can cancel a Preparing order (like #113 in Kitchen Queue)
        can_res = cashier_cli.post('/api/orders/113/cancel/', data='{}', content_type='application/json')
        self.assertEqual(can_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=113).status, 'Cancelled')
