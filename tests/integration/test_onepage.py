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
