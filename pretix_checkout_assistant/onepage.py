"""One-page checkout: account, details, payment and confirmation on one page.

The page does not reimplement any checkout rule. It renders the forms of the
native pretix steps (customer, membership, questions, payment) together and,
on submit, hands the very same POST data to those steps in their native order.
Order creation is pretix's own ConfirmStep logic, which this class inherits.

Everything fails closed: whenever a cart needs something this page does not
render (add-ons, questions, seats, a billing address, payment fees, gift cards,
an unknown plugin step), the step is not applicable and the standard checkout
runs unchanged. A payment provider that redirects to an external page hands
the visitor over to the standard checkout as well.
"""
import logging
from decimal import Decimal

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.utils.functional import cached_property
from django.utils.translation import pgettext_lazy
from pretix.helpers.http import redirect_to_url
from pretix.presale.checkoutflow import ConfirmStep

from .booking_config import load_config

logger = logging.getLogger(__name__)

HANDOFF_KEY = 'checkout_assistant_onepage_handoff'
BASE_TOTAL_KEY = 'checkout_assistant_onepage_base_total'
GUEST_CHOSEN_KEY = 'checkout_assistant_onepage_guest'

# Native steps whose forms this page renders. Plugin adapters of this package
# return False from is_applicable and never show up as applicable steps.
SUPPORTED_STEPS = ('customer', 'membership', 'questions', 'payment', 'confirm')

# Payment methods that need no input, no redirect and no third-party script.
# Everything else (cards, SEPA mandates, wallets, gift cards) keeps the
# standard payment page.
INLINE_PROVIDERS = ('banktransfer', 'manual')
# Gift cards (including the SELBSTSEIN Dankeschön-Guthaben) are redeemed on
# this page through pretix's own gift card provider.
GIFTCARD_PROVIDER = 'giftcard'


class OnePageStep(ConfirmStep):
    priority = 41
    identifier = 'checkout_assistant_onepage'
    template_name = 'pretix_checkout_assistant/onepage.html'
    label = pgettext_lazy('onepage', 'Booking')
    icon = 'ticket'

    # ------------------------------------------------------------------ flow

    def _flow(self):
        return list(getattr(self.request, '_checkout_flow', ()))

    def _step(self, identifier):
        for step in self._flow():
            if step.identifier == identifier:
                step.request = self.request
                return step
        return None

    def _later_steps(self):
        flow = self._flow()
        try:
            index = flow.index(self)
        except ValueError:
            return []
        return flow[index + 1:]

    def _applicable(self, identifier):
        step = self._step(identifier)
        return bool(step and step.is_applicable(self.request))

    # ----------------------------------------------------------- eligibility

    def is_applicable(self, request):
        self.request = request
        match = getattr(request, 'resolver_match', None)
        if (request.method == 'GET' and 'async_id' in request.GET and match
                and match.kwargs.get('step') == self.identifier):
            # The order task is running and has already emptied the cart.
            return True
        cached = getattr(request, '_checkout_assistant_onepage', None)
        if cached is not None:
            return cached
        try:
            result = self._eligible()
        except Exception:
            # Compatibility problems must leave the standard checkout available.
            logger.exception('One-page checkout unavailable; using the standard checkout')
            result = False
        request._checkout_assistant_onepage = result
        return result

    def _eligible(self):
        event, request = self.event, self.request
        config = load_config(event)
        if not (config['enabled'] and config.get('onepage')):
            return False
        if self.cart_session.get(HANDOFF_KEY):
            return False
        positions = self.positions
        if not positions:
            return False
        for position in positions:
            if position.addon_to_id or position.seat_id or position.is_bundled:
                return False
            if list(getattr(position.item, 'questions_to_ask', [])):
                return False
        # Evaluate the later steps in flow order. Adapters of this plugin
        # adjust native steps here (e.g. no billing address for guests).
        for step in self._later_steps():
            step.request = request
            if not step.is_applicable(request):
                continue
            if step.identifier not in SUPPORTED_STEPS:
                return False
        questions = self._step('questions')
        if questions is None or questions.address_asked:
            return False
        if questions.order_questions_form is not None and questions.order_questions_form.fields:
            return False
        payment = self._step('payment')
        if payment is not None and payment.is_applicable(request):
            providers = payment.provider_forms
            if not providers:
                return False
            for entry in providers:
                provider = entry['provider']
                if provider.identifier == GIFTCARD_PROVIDER:
                    continue
                # Fees (e.g. a surcharge for cash on site) are fine: every
                # option shows its own final price on this page.
                if provider.identifier not in INLINE_PROVIDERS or provider.multi_use_supported:
                    return False
                if entry['fee'] < 0:
                    return False
            if not any(e['provider'].identifier != GIFTCARD_PROVIDER for e in providers):
                return False
        return True

    def is_completed(self, request, warn=False):
        return False

    # ------------------------------------------------------------- accounts

    @cached_property
    def customer_step(self):
        step = self._step('customer')
        if step is not None and step.is_applicable(self.request):
            return step
        return None

    def _tie_logged_in_customer(self):
        """Same association as the native CustomerStep for a signed-in visitor."""
        step = self.customer_step
        customer = getattr(self.request, 'customer', None)
        if not step or not customer or self.cart_session.get(GUEST_CHOSEN_KEY):
            return
        if customer.organizer_id != self.event.organizer_id:
            return
        if self.cart_session.get('customer') not in (None, customer.pk):
            return
        self.cart_session['customer_mode'] = 'login'
        self.cart_session['customer'] = customer.pk
        self.cart_session['customer_cart_tied_to_login'] = True

    def _default_to_guest(self):
        step = self.customer_step
        if step and 'customer_mode' not in self.cart_session and step.guest_allowed:
            self.cart_session['customer'] = None
            self.cart_session['customer_mode'] = 'guest'

    # ------------------------------------------------------------------ GET

    def get(self, request):
        self.request = request
        if 'async_id' in request.GET:
            return ConfirmStep.get(self, request)
        if request.GET.get('ca_standard') == '1':
            return self._handoff()
        self._tie_logged_in_customer()
        self._default_to_guest()
        return self.render()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        request = self.request
        ctx['checkout_flow'] = [self]
        ctx['has_prev'] = True
        customer_step = self.customer_step
        ctx['accounts_enabled'] = customer_step is not None
        ctx['guest_allowed'] = bool(customer_step and customer_step.guest_allowed)
        ctx['customer'] = self.cart_customer if self.cart_session.get('customer_mode') == 'login' else None
        ctx['sso_providers'] = [p for p in request.organizer.sso_providers.all() if p.is_active] if customer_step else []
        ctx['needs_login'] = bool(customer_step and not ctx['guest_allowed'] and not ctx['customer'])

        membership = self._step('membership')
        ctx['membership_forms'] = membership.forms if membership and membership.is_applicable(request) and self.cart_customer else []

        questions = self._step('questions')
        ctx['contact_form'] = questions.contact_form
        ctx['formgroups'] = list(questions.formdict.items())
        ctx['invoice_name_from_attendee'] = self._invoice_name_from_attendee(questions)
        if not ctx['invoice_name_from_attendee'] and self.event.settings.invoice_name_required:
            ctx['invoice_form'] = questions.invoice_form

        payment = self._step('payment')
        ctx['providers'] = []
        ctx['giftcard'] = None
        ctx['giftcard_payments'] = []
        if payment is not None and payment.is_applicable(request):
            entries = payment.provider_forms
            ctx['providers'] = [e for e in entries if e['provider'].identifier != GIFTCARD_PROVIDER]
            ctx['giftcard'] = next((e for e in entries if e['provider'].identifier == GIFTCARD_PROVIDER), None)
            cart = ctx['cart']
            applied = [p for p in self.current_selected_payments(cart['raw'], cart['fees'], cart['invoice_address'])
                       if p.get('multi_use_supported')]
            ctx['giftcard_payments'] = applied
            ctx['remaining'] = (payment._total_order_value - sum(p['payment_amount'] for p in applied)
                                + sum(p['fee'] for p in applied))
            selected = request.POST.get('payment') if request.method == 'POST' else None
            if selected == GIFTCARD_PROVIDER:
                selected = None
            if not selected and len(ctx['providers']) == 1:
                selected = ctx['providers'][0]['provider'].identifier
            if not selected and payment.single_use_payment:
                selected = payment.single_use_payment['provider']
            ctx['selected_payment'] = selected or ''
            base = payment._total_order_value
            self.cart_session[BASE_TOTAL_KEY] = str(base)
            if applied:
                # With credit applied, pretix charges a surcharge only on the
                # remainder. Show exactly that.
                rest = ctx['remaining']
                options = []
                for entry in ctx['providers']:
                    fee = entry['provider'].calculate_fee(rest) if rest > 0 else Decimal('0.00')
                    options.append(dict(entry, fee=fee, total=base + fee))
                ctx['providers'] = options
            ctx['base_total'] = base
            ctx['show_fees'] = any(e['fee'] for e in ctx['providers'])
            chosen = next((e for e in ctx['providers'] if e['provider'].identifier == ctx['selected_payment']), None)
            if ctx.get('remaining', 1) > 0 and chosen is not None:
                ctx['display_total'] = chosen['total']
                ctx['display_remaining'] = ctx['remaining'] + chosen['fee']
            else:
                ctx['display_total'] = base
                ctx['display_remaining'] = ctx.get('remaining', 0)
        ctx['needs_payment_choice'] = bool(ctx['providers']) and ctx.get('remaining', 1) > 0
        ctx['transfer_deadline'] = None
        if any(e['provider'].identifier == 'banktransfer' for e in ctx['providers']):
            try:
                from pretix.base.services.payment import compute_payment_deadline
                ctx['transfer_deadline'] = compute_payment_deadline(
                    event=self.event, sales_channel=request.sales_channel,
                    subevents={p.subevent for p in self.positions if p.subevent_id},
                )
            except Exception:
                logger.exception('Could not compute the bank transfer deadline')
        if 'display_total' not in ctx:
            ctx['display_total'] = ctx['cart']['total']
        ctx['standard_url'] = self.get_step_url(request) + '?ca_standard=1'
        ctx['login_next'] = self._login_next()
        return ctx

    def _login_next(self):
        request = self.request
        prefix = ''
        if getattr(request, 'domain_mode', None) in ('event', 'organizer_alternative'):
            prefix = f'{request.scheme}://{request.get_host()}'
        return prefix + self.get_step_url(request)

    @staticmethod
    def _invoice_name_from_attendee(questions):
        """Reuse the attendee name when pretix only asks for an invoice name."""
        event = questions.request.event
        if questions.address_asked or not event.settings.invoice_name_required:
            return False
        forms = questions.forms
        return bool(forms) and 'attendee_name_parts' in forms[0].fields

    # ----------------------------------------------------------------- POST

    def post(self, request):
        self.request = request
        if request.GET.get('ca_standard') == '1' or request.POST.get('ca_action') == 'standard':
            return self._handoff()
        action = request.POST.get('ca_action')
        if action == 'guest' and self.customer_step and self.customer_step.guest_allowed:
            self.cart_session['customer'] = None
            self.cart_session['customer_mode'] = 'guest'
            self.cart_session[GUEST_CHOSEN_KEY] = True
            return redirect_to_url(self.get_step_url(request))
        if action == 'account':
            if self.customer_step:
                self.cart_session.pop(GUEST_CHOSEN_KEY, None)
                self.customer_step.post(request)
            return redirect_to_url(self.get_step_url(request))
        if action in ('giftcard', 'giftcard_remove'):
            return self._giftcard(request, remove=action == 'giftcard_remove')
        return self._submit(request)

    def _save_details_if_valid(self):
        """Keep typed details when the visitor redeems a gift card first."""
        questions = self._step('questions')
        if questions is None:
            return
        self._copy_attendee_name_to_invoice(questions)
        try:
            valid = questions.contact_form.is_valid() and all(f.is_valid() for f in questions.forms)
            if valid and self.event.settings.invoice_name_required and not questions.address_asked:
                valid = questions.invoice_form.is_valid()
        except Exception:
            logger.exception('Could not keep the entered details')
            return
        if valid:
            questions.post(self.request)

    def _giftcard(self, request, remove=False):
        payment = self._step('payment')
        if payment is None or not payment.is_applicable(request):
            return redirect_to_url(self.get_step_url(request))
        if remove:
            payment.post(request)
            return redirect_to_url(self.get_step_url(request))
        self._save_details_if_valid()
        response = payment.post(request)
        if not isinstance(response, HttpResponseRedirect):
            provider = next((e['provider'] for e in payment.provider_forms
                             if e['provider'].identifier == GIFTCARD_PROVIDER), None)
            errors = []
            if provider is not None:
                form = provider.payment_form(request)
                form.is_valid()
                errors = [str(e) for field_errors in form.errors.values() for e in field_errors]
            messages.error(request, ' '.join(errors) or pgettext_lazy('onepage', 'The code could not be redeemed.'))
        return redirect_to_url(self.get_step_url(request))

    def _handoff(self):
        self.cart_session[HANDOFF_KEY] = True
        start = self._next_native_step()
        return redirect_to_url(start.get_step_url(self.request) if start else self.get_step_url(self.request))

    def _next_native_step(self):
        for step in self._later_steps():
            step.request = self.request
            if step.is_applicable(self.request):
                return step
        return None

    def _copy_attendee_name_to_invoice(self, questions):
        if not self._invoice_name_from_attendee(questions):
            return
        prefix = f'{questions.forms[0].prefix}-attendee_name_parts_'
        data = self.request.POST.copy()
        for key in list(data.keys()):
            if key.startswith('name_parts_'):
                del data[key]
        for key, values in self.request.POST.lists():
            if key.startswith(prefix):
                data.setlist('name_parts_' + key[len(prefix):], values)
        data._mutable = False
        self.request.POST = data
        questions.__dict__.pop('invoice_form', None)

    def _failed(self):
        return self.render()

    def _submit(self, request):
        customer_step = self.customer_step
        if customer_step and not customer_step.is_completed(request):
            messages.error(request, pgettext_lazy('onepage', 'Please choose whether you book as a guest or with your account.'))
            return self._failed()

        membership = self._step('membership')
        if membership is not None and membership.is_applicable(request):
            response = membership.post(request)
            if not isinstance(response, HttpResponseRedirect):
                return self._failed()

        questions = self._step('questions')
        self._copy_attendee_name_to_invoice(questions)
        response = questions.post(request)
        if not isinstance(response, HttpResponseRedirect):
            return self._failed()

        payment = self._step('payment')
        if payment is not None and payment.is_applicable(request):
            if str(payment._total_order_value) != self.cart_session.get(BASE_TOTAL_KEY):
                messages.error(request, pgettext_lazy(
                    'onepage', 'The price has changed. Please check the new total and submit again.'))
                return self._failed()
            response = payment.post(request)
            if not isinstance(response, HttpResponseRedirect):
                return self._failed()
            native_next = payment.get_next_url(request)
            if native_next and response.url.split('?')[0] != native_next.split('?')[0]:
                # The provider needs its own page (e.g. a redirect). Continue
                # in the standard checkout, which resumes after the payment.
                self.cart_session[HANDOFF_KEY] = True
                return response

        for step in self._later_steps():
            step.request = request
            if step.identifier == 'confirm':
                break
            if step.is_applicable(request) and not step.is_completed(request, warn=True):
                return self._failed()

        if payment is not None and payment.is_applicable(request):
            # The page lists the final price of every payment option and the
            # chosen one is shown above the button, so the total including a
            # payment surcharge is the price the visitor confirmed.
            self.cart_session['shown_total'] = str(self.get_cart()['total'])

        # pretix's own confirmation: checks confirm messages, compares the
        # total shown on this page and creates the order asynchronously.
        return super().post(request)
