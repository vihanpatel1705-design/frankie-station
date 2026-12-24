import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase

from pos.firebase_auth import FirebaseTokenError
from pos.models import FrankieVariety, Ingredient, Order, RecipeItem, StaffProfile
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
        self.assertEqual(stats['pure_veg_count'], 3)
        self.assertEqual(stats['total_stock_value'], 4607)
        self.assertEqual(stats['below_target_count'], 9)
        self.assertEqual(stats['below_target_est_cost'], 2574)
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

    def test_tracker_steps_mark_ready_and_cancel_restores_stock(self):
        cvf = FrankieVariety.objects.get(name='Classic Veg Frankie')
        masala_before = Ingredient.objects.get(name='Signature Frankie Masala').current_stock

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

        step_res = self.client.post(
            '/api/orders/114/tracker/',
            data=json.dumps({'tracker_step': 5}),
            content_type='application/json',
        )
        self.assertEqual(step_res.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=114).status, 'Completed')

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
        self.assertEqual(Ingredient.objects.get(name='Signature Frankie Masala').current_stock, masala_before)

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
        self.assertEqual(cashier_client.get('/orders/113/track/').status_code, 200)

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
