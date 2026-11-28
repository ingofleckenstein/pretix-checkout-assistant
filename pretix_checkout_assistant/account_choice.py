"""Request-local presentation adapter for pretix's existing customer step."""
from types import MethodType

from pretix.helpers.http import redirect_to_url
from pretix.presale.checkoutflow import BaseCheckoutFlowStep, CustomerStep


def customer_get(step, request):
    step.request = request
    customer = getattr(request, 'customer', None)
    # Only the authenticated customer of this organizer may be attached. Never
    # silently replace a different customer already associated with the cart.
    if (customer and customer.organizer_id == step.event.organizer_id
            and step.cart_session.get('customer') in (None, customer.pk)):
        if request.GET.get('dir') == 'prev':
            return redirect_to_url(step.get_prev_url(request))
        # Same association as CustomerStep.post(login), without submitting any
        # personal data or bypassing subsequent questions/membership validation.
        step.cart_session['customer_mode'] = 'login'
        step.cart_session['customer'] = customer.pk
        step.cart_session['customer_cart_tied_to_login'] = True
        return redirect_to_url(step.get_next_url(request))
    return step._assistant_original_get(request)


class AccountChoiceAdapter(BaseCheckoutFlowStep):
    """Decorate the native step in this request; never add a checkout stage."""
    priority = 44
    identifier = 'checkout_assistant_account_choice'

    def is_applicable(self, request):
        for step in getattr(request, '_checkout_flow', ()):
            if type(step) is not CustomerStep or hasattr(step, '_assistant_original_get'):
                continue
            step._assistant_original_get = step.get
            step.get = MethodType(customer_get, step)
            # Preserve native login/registration when it is actually enabled.
            # This layout uses the existing SSO endpoints and callback fields.
            if (not request.organizer.settings.customer_accounts_native
                    and request.organizer.sso_providers.filter(is_active=True).exists()):
                step.template_name = 'pretix_checkout_assistant/account_choice.html'
        return False
