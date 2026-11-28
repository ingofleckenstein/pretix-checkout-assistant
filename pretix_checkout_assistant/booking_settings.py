import json

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from pretix.base.forms import SettingsForm
from pretix.base.models import Event
from pretix.control.views.event import EventSettingsFormView, EventSettingsViewMixin

from .booking_config import validate_config, validate_event_references, load_config, dump_config, SETTING
from .guest_checkout import GUEST_SETTING, SMALL_INVOICE_SETTING


class BookingSettingsForm(SettingsForm):
    checkout_assistant_booking_layout = forms.CharField(
        label=_('Booking layout configuration (JSON)'), required=False,
        widget=forms.Textarea(attrs={'rows': 18, 'spellcheck': 'false'}),
        help_text=_('Disabled by default. Explicitly assign products and review eligibility notices before enabling.'),
    )

    def clean_checkout_assistant_booking_layout(self):
        try:
            config = validate_config(self.cleaned_data['checkout_assistant_booking_layout'])
            validate_event_references(config, self.obj)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValidationError(str(exc)) from exc
        return dump_config(config)


class FriendlyBookingSettingsForm(forms.Form):
    enabled = forms.BooleanField(label=_('Enable the new booking layout'), required=False)
    mode = forms.ChoiceField(label=_('Booking model'), choices=[('standard', _('Standard product selection')),
        ('free', _('Free participation')), ('solidarity', _('Solidarity prices')), ('groups', _('Participation groups'))])
    sticky = forms.BooleanField(label=_('Show a mobile booking bar'), required=False)
    default = forms.ChoiceField(label=_('Preselected ticket'), required=False)
    intro_de = forms.CharField(label=_('Short introduction (German)'), required=False, max_length=1000)
    intro_en = forms.CharField(label=_('Short introduction (English)'), required=False, max_length=1000)
    intro_details = forms.BooleanField(label=_('Move the full introduction below the booking form'), required=False,
        help_text=_('Only enable after checking that all essential conditions remain visible in the short text.' ))
    onepage = forms.BooleanField(label=_('One-page checkout'), required=False,
        help_text=_('Account choice, contact details, payment method and confirmation on a single page. '
                    'Carts that need add-ons, questions, a billing address or a payment redirect '
                    'automatically use the standard checkout.'))
    guest_experiment = forms.BooleanField(label=_('Guest checkout without billing address'), required=False,
        help_text=_('Guests only enter a billing address when the order requires one.'))
    small_invoice = forms.BooleanField(label=_('Approve German small-amount invoices (up to 250 EUR)'), required=False,
        help_text=_('Invoices up to 250 EUR gross are issued without the recipient address (Section 33 UStDV). '
                    'Larger orders always require a complete billing address.'))

    def __init__(self, *args, obj, **kwargs):
        self.obj = obj
        config = load_config(obj)
        kwargs.setdefault('initial', {}).update({k: config[k] for k in ('enabled','mode','sticky','default','intro_details','onepage')})
        kwargs['initial'].update({
            'guest_experiment': obj.settings.get(GUEST_SETTING, as_type=bool, default=False),
            'small_invoice': obj.settings.get(SMALL_INVOICE_SETTING, as_type=bool, default=False),
        })
        kwargs['initial'].update({'intro_de':config['intro'].get('de',''), 'intro_en':config['intro'].get('en','')})
        super().__init__(*args, **kwargs)
        selected = {o['key']:o for o in config['options']}
        self.references=[]
        choices=[('', _('No preselection'))]
        for item in obj.items.prefetch_related('variations').all():
            rows=[(f'variation_{item.pk}_{v.pk}',f'{item.name} – {v.value}') for v in item.variations.all()]
            if not rows: rows=[(f'item_{item.pk}',str(item.name))]
            for key,label in rows:
                choices.append((key,label));self.references.append((key,label))
                previous=selected.get(key,{})
                self.fields['role_'+key]=forms.ChoiceField(label=_('Ticket presentation'),required=False,
                    choices=[('',_('Unchanged')),('regular',_('Regular ticket')),('supporter',_('Supporter ticket')),('solidarity',_('Solidarity ticket'))],
                    initial=previous.get('role',''))
                self.fields['kind_'+key]=forms.ChoiceField(label=_('Display as'),required=False,choices=[('',_('Keep in standard layout')),
                    ('ticket',_('Participation ticket')),('pass',_('Multi-entry pass'))],initial=previous.get('kind','ticket') if previous else '')
                self.fields['uses_'+key]=forms.IntegerField(label=_('Confirmed number of visits'),required=False,min_value=1,max_value=1000,initial=previous.get('uses'))
                for field,title in [('short',_('Short explanation')),('notice',_('Essential conditions'))]:
                    for lang in ('de','en'):
                        self.fields[field+'_'+lang+'_'+key]=forms.CharField(label=f'{title} ({lang})',required=False,
                            max_length=1500,widget=forms.Textarea(attrs={'rows':2}),initial=previous.get(field,{}).get(lang,''))
                self.fields['details_safe_'+key]=forms.BooleanField(label=_('Put the full product description in an expandable section'),required=False,
                    help_text=_('Keep approvals and other essential conditions visible above.'),initial=previous.get('details_safe',False))
        self.fields['default'].choices=choices

    @property
    def general_fields(self):
        return [self[name] for name in ('enabled','mode','sticky','default','intro_de','intro_en','intro_details')]

    @property
    def checkout_fields(self):
        return [self[name] for name in ('onepage','guest_experiment','small_invoice')]

    @property
    def product_sections(self):
        for key,label in self.references:
            yield {'title':label,'fields':[self[prefix+key] for prefix in
                ('kind_','role_','uses_','short_de_','short_en_','notice_de_','notice_en_','details_safe_')]}

    def clean(self):
        data=super().clean()
        if self.errors: return data
        options=[]
        for key,label in self.references:
            kind=data['kind_'+key]
            if not kind: continue
            option={'key':key,'kind':kind,'role':data['role_'+key],'details_safe':data['details_safe_'+key],
                    'short':{lang:data['short_'+lang+'_'+key] for lang in ('de','en')},
                    'notice':{lang:data['notice_'+lang+'_'+key] for lang in ('de','en')}}
            if data['uses_'+key] is not None:option['uses']=data['uses_'+key]
            options.append(option)
        try:
            self.config=validate_config({'enabled':data['enabled'],'mode':data['mode'],'sticky':data['sticky'],
                'default':data['default'],'intro_details':data['intro_details'],'onepage':data['onepage'],
                'intro':{'de':data['intro_de'],'en':data['intro_en']},'options':options})
            validate_event_references(self.config,self.obj)
        except (ValueError,TypeError,KeyError) as exc:
            raise ValidationError(str(exc)) from exc
        return data

    def save(self):
        self.obj.settings.set(SETTING, dump_config(self.config))
        self.obj.settings.set(GUEST_SETTING, bool(self.cleaned_data['guest_experiment']))
        self.obj.settings.set(SMALL_INVOICE_SETTING, bool(self.cleaned_data['small_invoice']))


class BookingSettingsView(EventSettingsViewMixin, EventSettingsFormView):
    model = Event
    permission = 'event.settings.general:write'
    form_class = FriendlyBookingSettingsForm
    template_name = 'pretix_checkout_assistant/booking_settings.html'

    def get_success_url(self):
        return reverse('plugins:pretix_checkout_assistant:booking_settings', kwargs={
            'organizer': self.request.event.organizer.slug, 'event': self.request.event.slug,
        })

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['booking_items'] = self.request.event.items.prefetch_related('variations').all()
        return context
