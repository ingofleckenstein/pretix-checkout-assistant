import pytest
from django.utils.timezone import now
from django_scopes import scopes_disabled


@pytest.fixture(autouse=True)
def _scopes():
    with scopes_disabled():
        yield


@pytest.fixture
def organizer():
    from pretix.base.models import Organizer
    return Organizer.objects.create(name='Spotstone', slug='spotstone',
                                    plugins='pretix.plugins.banktransfer,pretix.plugins.manualpayment')


def _event(organizer, slug, price, mode, *, approval=False):
    import datetime
    import json
    from pretix.base.models import Event
    event = Event.objects.create(
        organizer=organizer, name=slug, slug=slug, currency='EUR',
        date_from=now() + datetime.timedelta(days=10), live=True,
        plugins='pretix.plugins.banktransfer,pretix.plugins.manualpayment,pretix_checkout_assistant',
    )
    item = event.items.create(name='Teilnahme', default_price=price, admission=True, personalized=True,
                              require_approval=approval)
    quota = event.quotas.create(name='Plätze', size=20)
    quota.items.add(item)
    event.settings.attendee_names_asked = True
    event.settings.attendee_names_required = True
    event.settings.order_email_asked_twice = False
    event.settings.order_phone_asked_required = 'optional'
    event.settings.invoice_address_asked = False
    event.settings.redirect_to_checkout_directly = True
    event.settings.payment_banktransfer__enabled = True
    event.settings.payment_banktransfer_bank_details_type = 'other'
    event.settings.payment_banktransfer_bank_details = 'Test Bank'
    event.settings.payment_manual__enabled = True
    event.settings.payment_manual_public_name = 'Zahlung vor Ort'
    event.settings.set('checkout_assistant_booking_layout', json.dumps({
        'enabled': True, 'mode': mode, 'onepage': True, 'sticky': False, 'default': '',
        'intro': {}, 'intro_details': False,
        'options': [{'key': f'item_{item.pk}', 'kind': 'ticket', 'role': '', 'details_safe': False,
                     'short': {}, 'notice': {}}],
    }))
    return event, item


@pytest.fixture
def free_event(organizer):
    return _event(organizer, 'kreis', 0, 'free')


@pytest.fixture
def paid_event(organizer):
    return _event(organizer, 'shared-balance', 20, 'solidarity')


@pytest.fixture
def approval_event(organizer):
    return _event(organizer, 'soli', 15, 'solidarity', approval=True)
