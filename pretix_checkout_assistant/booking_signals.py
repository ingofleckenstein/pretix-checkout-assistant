import logging

from django.dispatch import receiver
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html, json_script
from django.utils.translation import gettext_lazy as _
from pretix.control.signals import nav_event_settings
from pretix.presale.signals import html_head

from .booking_config import load_config

logger = logging.getLogger(__name__)


@receiver(nav_event_settings, dispatch_uid='checkout_assistant_booking_settings_nav')
def booking_nav(sender, request, **kwargs):
    if not request.user.has_event_permission(request.organizer, request.event,
                                             'event.settings.general:write', request=request):
        return []
    return [{'label': _('Booking layout'), 'url': reverse(
        'plugins:pretix_checkout_assistant:booking_settings',
        kwargs={'organizer': sender.organizer.slug, 'event': sender.slug}),
        'active': request.resolver_match.namespace == 'plugins:pretix_checkout_assistant'}]


@receiver(html_head, dispatch_uid='checkout_assistant_booking_layout_head')
def booking_head(sender, request, **kwargs):
    match = getattr(request, 'resolver_match', None)
    if not match or match.view_name != 'presale:event.index' or getattr(request, 'pci_dss_payment_page', False):
        return ''
    # Never change series calendars, embedded widgets or unrelated checkout pages.
    if sender.has_subevents and not match.kwargs.get('subevent') or match.kwargs.get('cart_namespace'):
        return ''
    try:
        config = load_config(sender)
        if not config['enabled']:
            return ''
        config['currency'] = sender.currency
        config['direct_checkout'] = bool(sender.settings.redirect_to_checkout_directly)
        config['net_prices'] = bool(sender.settings.display_net_prices)
        return format_html('{}<link rel="stylesheet" href="{}"><script defer src="{}"></script>',
                           json_script(config, 'checkout-assistant-booking-config'),
                           static('pretix_checkout_assistant/booking.css'),
                           static('pretix_checkout_assistant/booking.js'))
    except (ValueError, TypeError, OSError):
        logger.exception('Booking layout unavailable; retaining standard layout')
        return ''
