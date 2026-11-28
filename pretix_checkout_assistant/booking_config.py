"""Explicit presentation configuration. Never changes product or pricing rules."""
import json
import re

from .text_repair import repair_mojibake

SETTING = 'checkout_assistant_booking_layout'
KEY = re.compile(r'^(?:item_[1-9][0-9]*|variation_[1-9][0-9]*_[1-9][0-9]*)$')


def validate_config(value):
    if isinstance(value, str):
        value = json.loads(value or '{}')
    if not isinstance(value, dict) or set(value) - {'enabled', 'mode', 'options', 'default', 'sticky', 'intro', 'intro_details', 'onepage'}:
        raise ValueError('Unknown configuration fields')
    enabled = value.get('enabled', False)
    if type(enabled) is not bool or type(value.get('sticky', False)) is not bool:
        raise ValueError('enabled and sticky must be boolean')
    if type(value.get('onepage', False)) is not bool:
        raise ValueError('onepage must be boolean')
    intro = value.get('intro', {})
    if not isinstance(intro, dict) or set(intro) - {'de','en'} or any(not isinstance(t,str) or len(t)>1000 for t in intro.values()):
        raise ValueError('intro requires de/en plain text')
    if type(value.get('intro_details',False)) is not bool:
        raise ValueError('intro_details must be boolean')
    if value.get('intro_details') and not all(intro.get(lang) for lang in ('de','en')):
        raise ValueError('Collapsing the introduction requires reviewed summaries in both languages')
    mode = value.get('mode', 'standard')
    if mode not in ('standard', 'free', 'solidarity', 'groups'):
        raise ValueError('Unknown booking model')
    options = value.get('options', [])
    if not isinstance(options, list) or len(options) > 50:
        raise ValueError('At most 50 options are supported')
    seen = set()
    for option in options:
        if not isinstance(option, dict) or set(option) - {'key', 'kind', 'notice', 'uses', 'short', 'details_safe', 'role'}:
            raise ValueError('Unknown option fields')
        if option.get('role', '') not in ('', 'regular', 'supporter', 'solidarity'):
            raise ValueError('Unknown ticket presentation role')
        key = option.get('key', '')
        if not isinstance(key, str) or not KEY.fullmatch(key) or key in seen:
            raise ValueError('Invalid or duplicate product reference')
        seen.add(key)
        if option.get('kind', 'ticket') not in ('ticket', 'pass'):
            raise ValueError('Unknown option kind')
        for field in ('notice', 'short'):
            text = option.get(field, {})
            if not isinstance(text, dict) or set(text) - {'de', 'en'} or any(
                    not isinstance(t, str) or len(t) > 1500 for t in text.values()):
                raise ValueError('Texts require plain de/en text, max. 1500 characters')
        if type(option.get('details_safe', False)) is not bool:
            raise ValueError('details_safe must be boolean')
        if option.get('details_safe') and not all(option.get('short', {}).get(lang) for lang in ('de', 'en')):
            raise ValueError('Folding descriptions requires reviewed short texts in both languages')
        uses = option.get('uses')
        if uses is not None and (type(uses) is not int or not 1 <= uses <= 1000 or option.get('kind') != 'pass'):
            raise ValueError('uses is only permitted for a confirmed pass')
    default = value.get('default', '')
    if not isinstance(default, str) or default and default not in seen:
        raise ValueError('Default must reference a configured product')
    if mode in ('groups', 'standard') and default:
        raise ValueError('Groups and standard layouts may not preselect a product')
    if default and next(o for o in options if o['key'] == default).get('kind') == 'pass':
        raise ValueError('A pass may not be preselected')
    if enabled and mode != 'standard' and not any(o.get('kind', 'ticket') == 'ticket' for o in options):
        raise ValueError('At least one ticket reference is required')
    if mode == 'free' and len(options) != 1:
        raise ValueError('Free mode requires exactly one unambiguous product')
    return {'enabled': enabled, 'mode': mode, 'options': options,
            'default': default, 'sticky': value.get('sticky', False),
            'intro': intro, 'intro_details': value.get('intro_details', False),
            'onepage': value.get('onepage', False)}


def validate_event_references(config, event):
    """Validate ownership; a reference from a different event is never accepted."""
    for option in config['options']:
        parts = option['key'].split('_')
        item = event.items.filter(pk=int(parts[1])).first()
        if item is None:
            raise ValueError('Product does not belong to this event: ' + option['key'])
        if parts[0] == 'variation':
            if not item.variations.filter(pk=int(parts[2])).exists():
                raise ValueError('Variation does not belong to this product: ' + option['key'])
        elif item.variations.exists():
            raise ValueError('Choose a specific variation: ' + option['key'])
        # Native add-ons are collected in Pretix's later checkout steps and are untouched.
        # Variable price inputs and bundles still require the native front-page interface.
        if item.free_price or item.bundles.exists():
            raise ValueError('Use standard layout for variable prices or bundles')
        if config['mode'] == 'free' and (item.default_price != 0 or parts[0] == 'variation'):
            raise ValueError('Free mode requires a zero-price product without variations')
        if config['mode'] == 'free' and item.addons.filter(min_count__gt=0, price_included=False).exists():
            raise ValueError('Use standard layout when a free product requires separately priced add-ons')


def load_config(event):
    value = event.settings.get(SETTING, default='{}')
    if isinstance(value, str):
        value = json.loads(value or '{}')
    # Older configurations were written through a non-UTF-8 shell and contain
    # double-encoded umlauts ("WÃ¤hle"). Repair on read so pages never show it.
    return validate_config(repair_mojibake(value))


def dump_config(config):
    # ASCII escapes survive every shell, API client and database encoding.
    return json.dumps(config, ensure_ascii=True, sort_keys=True)
