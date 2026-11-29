import re

import pytest
from django_scopes import scopes_disabled

pytestmark = pytest.mark.django_db

STEP = 'checkout_assistant_onepage'


def add_to_cart(client, event, item):
    base = f'/{event.organizer.slug}/{event.slug}'
    client.get(base + '/')
    client.post(base + '/cart/add', {f'item_{item.pk}': '1'})
    response = client.get(base + '/checkout/start', follow=True)
    return base, response


def landed(response):
    return response.redirect_chain[-1][0].split('?')[0] if response.redirect_chain else ''


def onepage_url(base):
    return f'{base}/checkout/{STEP}/'


def test_free_registration_on_one_page(client, free_event):
    event, item = free_event
    base, response = add_to_cart(client, event, item)
    # The visitor lands directly on the one-page step.
    assert landed(response).endswith(f'/checkout/{STEP}/'), response.redirect_chain
    html = response.content.decode()
    assert 'ca-onepage' in html
    assert 'name="payment"' not in html  # free: no payment section
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    response = client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Robin Muster',
        'email': 'robin@example.org',
        'phone_0': '+49', 'phone_1': '',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.email == 'robin@example.org'
        assert order.total == 0
        assert order.positions.get().attendee_name == 'Robin Muster'
    assert '/order/' in landed(response)


def test_paid_booking_with_bank_transfer(client, paid_event):
    event, item = paid_event
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    assert landed(response).endswith(f'/checkout/{STEP}/')
    assert 'value="banktransfer"' in html and 'value="manual"' in html
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    response = client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Kim',
        f'{cp.pk}-attendee_name_parts_1': 'Beispiel',
        'email': 'kim@example.org',
        'payment': 'banktransfer',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.total == 20
        assert order.status == 'n'
        payment = order.payments.get()
        assert payment.provider == 'banktransfer'


def test_validation_errors_stay_on_the_page(client, paid_event):
    event, item = paid_event
    base, _ = add_to_cart(client, event, item)
    response = client.post(onepage_url(base), {'email': 'not-an-email', 'payment': 'banktransfer'})
    assert response.status_code == 200
    html = response.content.decode()
    assert 'ca-onepage' in html
    assert 'has-error' in html
    with scopes_disabled():
        assert not event.orders.exists()


def test_missing_payment_method_is_reported(client, paid_event):
    event, item = paid_event
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    response = client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Kim', f'{cp.pk}-attendee_name_parts_1': 'B',
        'email': 'kim@example.org',
    })
    assert response.status_code == 200
    with scopes_disabled():
        assert not event.orders.exists()


def test_approval_request_has_no_payment(client, approval_event):
    event, item = approval_event
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    assert 'name="payment"' not in html
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Alex', f'{cp.pk}-attendee_name_parts_1': 'C',
        'email': 'alex@example.org',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.require_approval


def test_disabled_onepage_keeps_native_flow(client, paid_event):
    import json
    event, item = paid_event
    config = json.loads(event.settings.checkout_assistant_booking_layout)
    config['onepage'] = False
    event.settings.set('checkout_assistant_booking_layout', json.dumps(config))
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith('/checkout/questions/')


def test_item_questions_fall_back_to_native_flow(client, paid_event):
    event, item = paid_event
    question = event.questions.create(question='Allergien?', type='T', required=True)
    question.items.add(item)
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith('/checkout/questions/')


def test_invoice_address_falls_back_to_native_flow(client, paid_event):
    event, item = paid_event
    event.settings.invoice_address_asked = True
    base, response = add_to_cart(client, event, item)
    assert not landed(response).endswith(f'/checkout/{STEP}/')


def test_standard_checkout_link(client, paid_event):
    event, item = paid_event
    base, _ = add_to_cart(client, event, item)
    response = client.get(onepage_url(base) + '?ca_standard=1', follow=True)
    assert landed(response).endswith('/checkout/questions/')
    # Once handed over, the one-page step stays out of the way.
    response = client.get(f'{base}/checkout/start', follow=True)
    assert not landed(response).endswith(f'/checkout/{STEP}/')


def test_invoice_name_is_taken_from_attendee(client, paid_event):
    event, item = paid_event
    event.settings.invoice_name_required = True
    event.settings.name_scheme = 'given_family'
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    assert landed(response).endswith(f'/checkout/{STEP}/')
    assert 'name="name_parts_0"' not in html
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Kim', f'{cp.pk}-attendee_name_parts_1': 'Beispiel',
        'email': 'kim@example.org', 'payment': 'manual',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.invoice_address.name == 'Kim Beispiel'


def test_signed_in_customer_books_with_account(client, organizer, paid_event):
    from pretix.base.models import Customer
    event, item = paid_event
    organizer.settings.customer_accounts = True
    organizer.settings.customer_accounts_native = True
    customer = organizer.customers.create(email='konto@example.org', name_parts={'_scheme': 'full', 'full_name': 'Konto Person'},
                                          is_active=True, is_verified=True)
    customer.set_password('geheim-123456')
    customer.save()
    login = client.post(f'/{organizer.slug}/account/login', {'email': 'konto@example.org', 'password': 'geheim-123456'})
    assert login.status_code == 302, login.content[:500]
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    html = response.content.decode()
    assert 'konto@example.org' in html
    assert 'Konto Person' in html  # attendee name prefilled from the account
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Konto Person', 'payment': 'banktransfer',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.customer == customer
        assert order.email == 'konto@example.org'


def test_guest_default_when_accounts_enabled(client, organizer, paid_event):
    event, item = paid_event
    organizer.settings.customer_accounts = True
    organizer.settings.customer_accounts_native = True
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {
        f'{cp.pk}-attendee_name_parts_0': 'Gast Person', 'email': 'gast@example.org', 'payment': 'manual',
    }, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.customer is None
        assert order.email == 'gast@example.org'


def test_mojibake_config_is_repaired_on_read(paid_event):
    import json
    from pretix_checkout_assistant.booking_config import load_config
    event, item = paid_event
    config = json.loads(event.settings.checkout_assistant_booking_layout)
    config['intro'] = {'de': 'WÃ¤hle hier deine Teilnahme fÃ¼r diesen Termin.', 'en': 'Choose'}
    event.settings.set('checkout_assistant_booking_layout', json.dumps(config, ensure_ascii=False))
    assert load_config(event)['intro']['de'] == 'Wähle hier deine Teilnahme für diesen Termin.'


def test_german_texts(client, paid_event):
    event, item = paid_event
    event.settings.locales = ['de']
    event.settings.locale = 'de'
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    for text in ('Deine Buchung', 'Deine Angaben', 'Zahlungsart', 'Zahlungspflichtig buchen',
                 'Lieber die normale Kasse verwenden', 'inkl. MwSt.'):
        assert text in html, text
    assert 'Ã' not in html


def test_german_texts_free(client, free_event):
    event, item = free_event
    event.settings.locales = ['de']
    event.settings.locale = 'de'
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    for text in ('Deine Anmeldung', 'Kostenlos anmelden', 'Kostenlos'):
        assert text in html, text


def test_settings_page_saves_onepage_and_invoice_options(client, organizer, paid_event):
    import json
    from pretix.base.models import User
    event, item = paid_event
    user = User.objects.create_user('admin@example.org', 'admin-pass-123')
    team = organizer.teams.create(name='Admins', all_events=True, all_event_permissions=True,
                                  all_organizer_permissions=True)
    team.members.add(user)
    client.login(email='admin@example.org', password='admin-pass-123')
    session = client.session
    session['pretix_auth_login_time'] = __import__('time').time()
    session['pretix_auth_last_used'] = __import__('time').time()
    session.save()
    url = f'/control/event/{organizer.slug}/{event.slug}/checkout-assistant/layout/'
    page = client.get(url)
    assert page.status_code == 200, page.status_code
    html = page.content.decode()
    assert 'name="onepage"' in html and 'name="small_invoice"' in html
    key = f'item_{item.pk}'
    response = client.post(url, {
        'enabled': 'on', 'mode': 'solidarity', 'default': '', 'intro_de': 'Wähle deinen Beitrag', 'intro_en': 'Choose',
        f'kind_{key}': 'ticket', f'role_{key}': '', 'onepage': 'on', 'guest_experiment': 'on',
    })
    assert response.status_code == 302, response.content.decode()[:2000]
    raw = event.settings.checkout_assistant_booking_layout
    assert '\\u00e4' in raw  # stored ASCII-safe
    config = json.loads(raw)
    assert config['onepage'] is True and config['intro']['de'] == 'Wähle deinen Beitrag'
    event.settings.flush()
    assert event.settings.get('checkout_assistant_guest_experiment', as_type=bool) is True
    assert event.settings.get('checkout_assistant_german_small_invoice_approved', as_type=bool) is False


def _giftcard(organizer, value):
    from decimal import Decimal
    card = organizer.issued_gift_cards.create(currency='EUR', conditions='SELBSTSEIN Dankeschön-Guthaben')
    card.transactions.create(value=Decimal(value), acceptor=organizer, text='Dankeschön-Guthaben')
    return card


def _enable_giftcards(event):
    event.settings.payment_giftcard__enabled = True


def test_giftcard_provider_keeps_onepage_and_small_invoice(client, organizer, paid_event):
    from decimal import Decimal
    from pretix_checkout_assistant.fee_limits import early_limit
    event, item = paid_event
    _enable_giftcards(event)
    _giftcard(organizer, '5.00')
    assert early_limit(event) == Decimal('250.00')
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    html = response.content.decode()
    assert 'payment_giftcard-code' in html
    assert 'value="giftcard"' in html  # separate redeem form, not a payment radio
    assert 'name="payment" value="giftcard" required' not in html


def test_partial_giftcard_then_bank_transfer(client, organizer, paid_event):
    event, item = paid_event
    _enable_giftcards(event)
    card = _giftcard(organizer, '5.00')
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    details = {f'{cp.pk}-attendee_name_parts_0': 'Kim Beispiel', 'email': 'kim@example.org'}
    response = client.post(onepage_url(base), {'ca_action': 'giftcard', 'payment': 'giftcard',
                                               'payment_giftcard-code': card.secret, **details}, follow=True)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    html = response.content.decode()
    assert 'Kim Beispiel' in html  # typed details kept
    assert 'name="payment" value="banktransfer"' in html  # remainder needs a method
    client.post(onepage_url(base), {**details, 'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        providers = sorted(p.provider for p in order.payments.all())
        assert providers == ['banktransfer', 'giftcard']
        assert order.payments.get(provider='giftcard').amount == 5
        assert order.payments.get(provider='banktransfer').amount == 15


def test_giftcard_covers_everything(client, organizer, paid_event):
    event, item = paid_event
    _enable_giftcards(event)
    card = _giftcard(organizer, '50.00')
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    details = {f'{cp.pk}-attendee_name_parts_0': 'Voll Gedeckt', 'email': 'voll@example.org'}
    response = client.post(onepage_url(base), {'ca_action': 'giftcard', 'payment': 'giftcard',
                                               'payment_giftcard-code': card.secret, **details}, follow=True)
    html = response.content.decode()
    assert 'name="payment" value="banktransfer"' not in html
    client.post(onepage_url(base), details, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.status == 'p'
        assert [p.provider for p in order.payments.all()] == ['giftcard']


def test_invalid_giftcard_code_is_reported(client, organizer, paid_event):
    event, item = paid_event
    _enable_giftcards(event)
    _giftcard(organizer, '5.00')
    base, _ = add_to_cart(client, event, item)
    response = client.post(onepage_url(base), {'ca_action': 'giftcard', 'payment': 'giftcard',
                                               'payment_giftcard-code': 'FALSCH'}, follow=True)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    assert 'alert-danger' in response.content.decode()
    with scopes_disabled():
        assert not event.orders.exists()


def test_cash_payment(client, paid_event):
    event, item = paid_event
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Bar Zahler', 'email': 'bar@example.org',
                                    'payment': 'manual'}, follow=True)
    with scopes_disabled():
        assert event.orders.get().payments.get().provider == 'manual'


def test_real_config_address_asked_with_small_invoice_and_giftcards(client, organizer, paid_event):
    event, item = paid_event
    event.settings.invoice_address_asked = True
    event.settings.invoice_address_required = True
    event.settings.invoice_name_required = True
    event.settings.invoice_generate = 'paid'
    event.settings.set('checkout_assistant_guest_experiment', True)
    event.settings.set('checkout_assistant_german_small_invoice_approved', True)
    _enable_giftcards(event)
    _giftcard(organizer, '5.00')
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    html = response.content.decode()
    assert 'name="street"' not in html
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Klein Betrag', 'email': 'k@example.org',
                                    'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.invoice_address.name == 'Klein Betrag'
        assert not order.invoice_address.street


def _cash_surcharge(event):
    event.settings.payment_manual__fee_percent = '10.00'
    event.settings.payment_manual__fee_reverse_calc = False


def test_cash_surcharge_shows_prices_and_books(client, paid_event):
    event, item = paid_event
    _cash_surcharge(event)
    base, response = add_to_cart(client, event, item)
    assert landed(response).endswith(f'/checkout/{STEP}/')
    html = response.content.decode()
    assert '22.00' in html or '22,00' in html
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Bar Zahler', 'email': 'bar@example.org',
                                    'payment': 'manual'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.total == 22
        assert order.fees.get().value == 2
        assert order.payments.get().amount == 22


def test_cash_surcharge_not_applied_to_bank_transfer(client, paid_event):
    event, item = paid_event
    _cash_surcharge(event)
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Ueber Weiser', 'email': 'u@example.org',
                                    'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.total == 20
        assert not order.fees.exists()


def test_switching_from_cash_back_to_transfer(client, paid_event):
    event, item = paid_event
    _cash_surcharge(event)
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    # first attempt with cash but missing email -> stays on page with cash selected
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'A B', 'payment': 'manual'})
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'A B', 'email': 'ab@example.org',
                                    'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.total == 20
        assert order.payments.get().provider == 'banktransfer'


def test_price_change_between_view_and_submit(client, paid_event):
    event, item = paid_event
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
        CartPosition.objects.filter(pk=cp.pk).update(price=25)
    response = client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'A B', 'email': 'ab@example.org',
                                               'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        assert not event.orders.exists()
    assert 'alert-danger' in response.content.decode()


def test_giftcard_plus_cash_surcharge_on_remainder(client, organizer, paid_event):
    event, item = paid_event
    _cash_surcharge(event)
    _enable_giftcards(event)
    card = _giftcard(organizer, '5.00')
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    details = {f'{cp.pk}-attendee_name_parts_0': 'Mix Zahler', 'email': 'mix@example.org'}
    response = client.post(onepage_url(base), {'ca_action': 'giftcard', 'payment': 'giftcard',
                                               'payment_giftcard-code': card.secret, **details}, follow=True)
    html = response.content.decode()
    shown = [p for p in response.context['providers'] if p['provider'].identifier == 'manual'][0]
    client.post(onepage_url(base), {**details, 'payment': 'manual'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.total == shown['total'], (order.total, shown['total'])
        assert order.payments.get(provider='manual').amount == order.total - 5


def test_cash_booking_expires_at_event_start_not_after_14_days(client, paid_event):
    import datetime
    from django.utils.timezone import now
    event, item = paid_event
    event.date_from = now() + datetime.timedelta(days=120)
    event.save()
    event.settings.payment_term_days = 14
    event.settings.payment_term_expire_automatically = True
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Bar Zahler', 'email': 'bar@example.org',
                                    'payment': 'manual'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.expires == event.date_from


def test_bank_transfer_keeps_normal_term(client, paid_event):
    import datetime
    from django.utils.timezone import now
    event, item = paid_event
    event.date_from = now() + datetime.timedelta(days=120)
    event.save()
    event.settings.payment_term_days = 14
    base, _ = add_to_cart(client, event, item)
    with scopes_disabled():
        from pretix.base.models import CartPosition
        cp = CartPosition.objects.get(event=event)
    client.post(onepage_url(base), {f'{cp.pk}-attendee_name_parts_0': 'Ueber Weiser', 'email': 'u@example.org',
                                    'payment': 'banktransfer'}, follow=True)
    with scopes_disabled():
        order = event.orders.get()
        assert order.expires < now() + datetime.timedelta(days=20)


def test_bank_transfer_deadline_is_shown(client, paid_event):
    import datetime
    from django.utils.timezone import now
    event, item = paid_event
    event.date_from = now() + datetime.timedelta(days=30)
    event.save()
    event.settings.locales = ['de']
    event.settings.locale = 'de'
    event.settings.payment_term_days = 14
    event.settings.set('payment_term_last', 'RELDATE/3/-/date_from/')
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    assert 'Das Geld muss bis' in html
    assert 'ca-op-deadline-note' in html


def test_bank_transfer_not_offered_in_last_days(client, paid_event):
    import datetime
    from django.utils.timezone import now
    event, item = paid_event
    event.date_from = now() + datetime.timedelta(days=2)
    event.save()
    event.settings.set('payment_banktransfer__availability_date', 'RELDATE/3/-/date_from/')
    base, response = add_to_cart(client, event, item)
    html = response.content.decode()
    assert landed(response).endswith(f'/checkout/{STEP}/')
    assert 'value="banktransfer"' not in html
    assert 'value="manual"' in html
