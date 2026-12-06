/* Progressive enhancement for pretix 2026.8/2026.9. Native fields and POST stay authoritative. */
(function () {
    'use strict';
    const DE = {
        choose: 'Wie möchtest du teilnehmen?', single: 'Einmal teilnehmen', pass: 'Mehrfachkarte kaufen',
        solidarity: 'Wähle deinen Beitrag', groups: 'Wähle deine Teilnahmegruppe', free: 'Deine Teilnahme',
        groupPrompt: 'Wähle die passende Gruppe pro Ticket.', from: 'ab',
        summary: 'Deine Auswahl', subtotal: 'Ticketbetrag', net: 'netto', final: 'Den Endpreis siehst du vor dem Abschicken noch einmal.', referral: 'Empfehlungscode eingeben',
        next: 'Weiter zur Kasse', register: 'Kostenlos anmelden', cart: 'Zum Warenkorb hinzufügen',
        additional: 'Zusätzliche Tickets hinzufügen', decrease: 'Menge reduzieren', increase: 'Menge erhöhen', quantity: 'Anzahl',
        multiple: 'Alle Ticketmengen bearbeiten', standard: 'Normale Produktauswahl verwenden',
        select: 'Bitte wähle ein verfügbares Ticket aus.', busy: 'Deine Auswahl wird verarbeitet …',
        help: 'Weitere Informationen', voucher: 'Gutschein einlösen', booked: 'Bereits gebucht?',
        date: 'Anderen Termin wählen', calendar: 'Zum Kalender hinzufügen', per: 'je Teilnahme',
        unavailable: 'Derzeit nicht verfügbar', restore: 'Bitte prüfe die Verfügbarkeit und versuche es erneut.',
        privacy: 'Deine Zuordnung bestimmst du selbst. Es ist keine zusätzliche Identitätsangabe nötig.'
    };
    const EN = {
        choose: 'How would you like to join?', single: 'Attend once', pass: 'Buy a multi-entry pass',
        solidarity: 'Choose your contribution', groups: 'Choose your participation group', free: 'Your participation',
        groupPrompt: 'Choose the appropriate group for each ticket.', from: 'from',
        summary: 'Your selection', subtotal: 'Ticket subtotal', net: 'excluding tax', final: 'You will see the final price again before you submit.', referral: 'Enter a referral code',
        next: 'Continue to checkout', register: 'Register for free', cart: 'Add to cart',
        additional: 'Add additional tickets', decrease: 'Reduce quantity', increase: 'Increase quantity', quantity: 'Quantity',
        multiple: 'Edit all ticket quantities', standard: 'Use standard product selection',
        select: 'Please choose an available ticket.', busy: 'Processing your selection …',
        help: 'Further information', voucher: 'Redeem a voucher', booked: 'Already booked?',
        date: 'Choose another date', calendar: 'Add to calendar', per: 'per visit',
        unavailable: 'Currently unavailable', restore: 'Please check availability and try again.',
        privacy: 'You decide which group fits you. No additional identity information is required.'
    };
    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    }
    function init() {
        const json = document.getElementById('checkout-assistant-booking-config');
        if (!json || document.querySelector('.ca-booking')) return;
        let config;
        try { config = JSON.parse(json.textContent); } catch (_) { return; }
        if (!config.enabled) return;
        document.querySelectorAll('.ca-sticky').forEach(n => n.remove());
        const form = document.querySelector('form[data-asynctask] #btn-add-to-cart')?.closest('form');
        if (!form || form.querySelector('[name="seat"], [name^="price_"]')) return;
        const button = form.querySelector('#btn-add-to-cart');
        if (!button || button.disabled) return;
        const lang = document.documentElement.lang.startsWith('de') ? 'de' : 'en';
        const t = lang === 'de' ? DE : EN;
        const formatter = new Intl.NumberFormat(lang, {style: 'currency', currency: config.currency || 'EUR'});
        const money = cents => formatter.format(cents / 100);
        const categories = Array.from(form.querySelectorAll('section.item-category'));
        const rawFields = Array.from(form.querySelectorAll('input')).filter(n => /^(?:item_\d+|variation_\d+_\d+)$/.test(n.id));
        if (!categories.length || !rawFields.length) return;
        // Only touch this page once all structure checks passed. Native fallback stays visible otherwise.
        const options = config.options || [];
        if (config.mode === 'standard') { form.classList.add('ca-standard'); compactHeader(form, t); return; }
        if (!['free', 'solidarity', 'groups'].includes(config.mode) || rawFields.some(n=>!options.some(o=>o.key===n.id))) return;
        const fields = [];
        for (const option of options) {
            if (!/^(?:item_[1-9]\d*|variation_[1-9]\d*_[1-9]\d*)$/.test(option.key)) return;
            const input = rawFields.find(n => n.id === option.key);
            // Hidden membership-only, inactive and unavailable options must not be exposed.
            if (!input) continue;
            if (!['number', 'radio', 'checkbox'].includes(input.type)) return;
            const row = input.closest('article[data-price]');
            const title = row?.querySelector('h4, h5, h3');
            const amount = row?.getAttribute('data-price');
            if (!row || !title || !/^\d+(?:\.\d{1,2})?$/.test(amount || '')) return;
            const cents = Math.round(Number(amount) * 100);
            if (!Number.isSafeInteger(cents)) return;
            const min = Number(input.getAttribute('min') || 0);
            const max = input.hasAttribute('max') ? Number(input.getAttribute('max')) : Infinity;
            if (min > 1 || max < 1 || Number(input.getAttribute('step') || 1)>1) return;
            const product = row.parentElement.closest('.item-with-variations');
            fields.push({option, input, row, product, title: title.textContent.trim(), cents,
                description: row.querySelector('.product-description > div, .variation-description'),
                disabled: input.disabled, max});
        }
        if (new Set(fields.map(f => f.input)).size !== fields.length) return;
        if (config.mode === 'free' && (fields.length !== 1 || fields[0].cents !== 0)) return;
        if (config.mode === 'groups' && config.default) return;
        const tickets = fields.filter(f => (f.option.kind || 'ticket') === 'ticket');
        const tiers = new Map();
        for (const ticket of tickets) {
            if (!tiers.has(ticket.product)) tiers.set(ticket.product, []);
            tiers.get(ticket.product).push(ticket);
        }
        const grouped = config.mode === 'solidarity' && !fields.some(f => f.option.kind === 'pass') &&
            tiers.size > 1 && tickets.length > tiers.size &&
            [...tiers.keys()].every(product => product?.querySelector('h4')?.textContent.trim());
        if (grouped) {
            tickets.forEach(f => { f.tierTitle = f.product.querySelector('h4').textContent.trim(); });
        }
        const ticketLabel = f => f.tierTitle ? f.tierTitle + ' · ' + f.title : f.title;
        const quantity = f => f.input.type === 'number' ? Number(f.input.value || 0) : Number(f.input.checked);
        // Existing native quantities always win over defaults; mixed baskets open advanced mode.
        const initial = fields.filter(f => quantity(f) > 0);
        let selected = initial.length === 1 ? initial[0] : null;
        let kind = selected?.option.kind || 'ticket';
        const shell = el('section', 'ca-booking');
        shell.setAttribute('aria-label', t.choose);
        const kindFieldset = el('fieldset', 'ca-kind');
        const hasPasses = fields.some(f => f.option.kind === 'pass');
        const cards = el('div', 'ca-options');
        const selectionFieldset = el('fieldset', 'ca-selection');
        const legend = el('legend', '', config.mode === 'free' ? t.free : config.mode === 'groups' ? t.groups : t.solidarity);
        selectionFieldset.append(legend, cards);
        if (hasPasses) {
            kindFieldset.append(el('legend', '', t.choose));
            for (const [value, label] of [['ticket', t.single], ['pass', t.pass]]) {
                const tile = el('label', 'ca-kind-card');
                const radio = el('input'); radio.type = 'radio'; radio.name = 'ca_kind'; radio.value = value;
                radio.checked = kind === value;
                radio.addEventListener('change', () => {
                    if (!radio.checked) return;
                    kind = value; selected = null;
                    fields.forEach(f => setQuantity(f, 0));
                    drawCards(); update();
                });
                tile.append(radio, el('span', '', label)); kindFieldset.append(tile);
            }
            shell.append(kindFieldset);
        }
        const error = el('p', 'ca-error'); error.id = 'ca-booking-error'; error.setAttribute('role', 'alert');
        error.hidden = true;
        const notes = el('section', 'ca-booking-notes');
        notes.setAttribute('aria-label', t.help);
        shell.append(selectionFieldset, error);
        const advanced = el('details', 'ca-advanced');
        advanced.append(el('summary', '', t.multiple));
        const native = el('div', 'ca-native');
        // Move, do not clone: all native IDs, labels, values and handlers are retained.
        const firstCategory = categories[0];
        firstCategory.before(shell);
        categories.forEach(category => native.append(category));
        advanced.append(native);
        const fallback = el('button', 'ca-fallback', t.standard); fallback.type = 'button';
        const summary = el('section', 'ca-summary');
        summary.setAttribute('aria-label', t.summary);
        const summaryTitle = el('h2', '', t.summary);
        const summaryItems = el('ul', 'ca-summary-items');
        const total = el('p', 'ca-total'); total.setAttribute('aria-live', 'polite'); total.setAttribute('aria-atomic', 'true');
        const disclaimer = el('p', 'ca-price-note', t.final);
        summary.append(summaryTitle, summaryItems, total);
        shell.append(summary);
        const buttonWrapper = button.closest('.front-page') || button.parentElement;
        buttonWrapper.classList.add('ca-primary');
        // Keep the original submit button: Pretix async flow and funnel hooks stay intact.
        summary.append(buttonWrapper);
        shell.append(disclaimer, notes, advanced);
        if (!grouped) shell.append(fallback);
        let busy = false;
        const status = el('p', 'ca-status'); status.setAttribute('role', 'status'); summary.append(status);
        let plain = false;

        function setQuantity(field, count) {
            if (field.input.type === 'number') field.input.value = String(count);
            else field.input.checked = count > 0;
            field.input.dispatchEvent(new Event('change', {bubbles: true}));
        }
        function drawCards() {
            cards.replaceChildren(); notes.replaceChildren();
            legend.textContent = kind === 'pass' ? t.pass : config.mode === 'free' ? t.free : config.mode === 'groups' ? t.groups : t.solidarity;
            const visible = fields.filter(f => (f.option.kind || 'ticket') === kind);
            const groupedTickets = grouped && kind === 'ticket';
            const tierCards = new Map();
            const descriptions = new Set();
            if (groupedTickets) {
                for (const [product, variants] of tiers) {
                    const tier = el('details', 'ca-tier');
                    tier.open = variants.some(f => quantity(f) > 0);
                    const heading = el('summary', 'ca-tier-heading');
                    const lowest = Math.min(...variants.map(f => f.cents));
                    const prefix = variants.some(f => f.cents !== lowest) ? t.from + ' ' : '';
                    heading.append(el('strong', 'ca-card-title', variants[0].tierTitle),
                        el('span', 'ca-price', prefix + money(lowest)));
                    const description = product.getAttribute('aria-describedby');
                    const list = el('div', 'ca-options');
                    tier.append(heading);
                    if (appendDescription(description, tier)) descriptions.add(description);
                    tier.append(el('p', 'ca-tier-prompt', t.groupPrompt), list);
                    cards.append(tier);
                    tierCards.set(product, list);
                }
            }
            visible.forEach(field => {
                const wrap = el('div', 'ca-option');
                const card = el('button', 'ca-card'); card.type = 'button'; card.disabled = field.disabled;
                const radio = card;
                const marker = el('span', 'ca-card-marker'); marker.setAttribute('aria-hidden', 'true');
                const body = el('span', 'ca-card-body');
                const describedBy=[];
                const category=field.row.closest('.item-category')?.querySelector('h3:not(.sr-only)')?.textContent.trim();
                if (category && config.mode==='groups') {
                    const categoryText=el('span','ca-card-category',category);
                    categoryText.id='ca-category-'+field.option.key;body.append(categoryText);describedBy.push(categoryText.id);
                }
                const cardTitle=el('strong', 'ca-card-title', field.title);
                cardTitle.id='ca-title-'+field.option.key;
                const cardPrice=el('span','ca-price',money(field.cents));cardPrice.id='ca-price-'+field.option.key;
                const accessibleLabel = groupedTickets ? ticketLabel(field) + ' – ' + money(field.cents) : '';
                if (groupedTickets) radio.setAttribute('aria-label', accessibleLabel);
                else radio.setAttribute('aria-labelledby', cardTitle.id + ' ' + cardPrice.id);
                body.append(cardTitle, cardPrice);
                const tax=field.row.querySelector('.price small')?.textContent.trim();
                if (tax) body.append(el('span','ca-tax',tax));
                if (field.option.uses && kind === 'pass') body.append(el('span', 'ca-unit', money(field.cents / field.option.uses) + ' ' + t.per));
                // Never hide native descriptions: they can contain approval conditions or mandatory information.
                const short = field.option.short?.[lang];
                if (short && field.option.role !== 'regular') {const shortText=el('span','ca-description',short);shortText.id='ca-short-'+field.option.key;describedBy.push(shortText.id);body.append(shortText);}
                if (field.description) {
                    const desc = field.description.cloneNode(true);
                    [desc, ...desc.querySelectorAll('[id]')].forEach(n => n.removeAttribute('id'));
                    desc.className = 'ca-description';
                    desc.id='ca-description-'+field.option.key;
                    if (field.option.role === 'regular') {
                        const details = el('details', 'ca-description');
                        details.append(el('summary', '', ticketLabel(field) + ' – ' + t.help), desc);
                        (groupedTickets ? wrap : notes).append(details);
                    } else if (field.option.details_safe && short) {
                        const details = el('details', 'ca-description');
                        details.append(el('summary', '', ticketLabel(field) + ' – ' + t.help), desc);
                        (groupedTickets ? wrap : notes).append(details);
                    } else {body.append(desc);describedBy.push(desc.id);}
                }
                const notice = field.option.notice?.[lang];
                if (notice) {const note=el('span','ca-notice',notice);note.id='ca-notice-'+field.option.key;describedBy.push(note.id);body.append(note);}
                if (describedBy.length) radio.setAttribute('aria-describedby',describedBy.join(' '));
                if (field.disabled) body.append(el('span', 'ca-notice', t.unavailable));
                card.addEventListener('click', () => {
                    field.expanded = groupedTickets;
                    setQuantity(field, quantity(field) ? 0 : 1);
                    error.hidden = true; update();
                });
                card.append(marker, body); wrap.prepend(card);
                const additional = el('button', 'ca-additional', t.additional); additional.type = 'button';
                const counter = el('div', 'ca-counter');
                counter.setAttribute('role', 'group'); counter.setAttribute('aria-label', t.quantity + ' – ' + ticketLabel(field));
                const minus = el('button', '', '−'); minus.type = 'button'; minus.setAttribute('aria-label', t.decrease + ' – ' + ticketLabel(field));
                const count = el('output', 'ca-count'); count.setAttribute('aria-live', 'polite');
                const plus = el('button', '', '+'); plus.type = 'button'; plus.setAttribute('aria-label', t.increase + ' – ' + ticketLabel(field));
                field.expanded = groupedTickets || quantity(field) > 1;
                function changeBy(delta) {
                    setQuantity(field, Math.max(0, Math.min(field.max, quantity(field) + delta))); update();
                }
                additional.addEventListener('click', () => {field.expanded = true; changeBy(1); minus.focus();});
                minus.addEventListener('click', () => {
                    if (groupedTickets && quantity(field) === 1) card.focus();
                    changeBy(-1);
                });
                plus.addEventListener('click', () => changeBy(1));
                counter.append(minus, count, plus); wrap.append(additional, counter);
                (tierCards.get(field.product) || cards).append(wrap);
                Object.assign(field, {card, additional, counter, count, minus, plus});
            });
            // Parent-product and category descriptions may contain mandatory conditions.
            visible.forEach(f => {
                for (const node of [f.product, f.row.closest('.item-category')]) {
                    const reference = node?.getAttribute('aria-describedby');
                    if (reference && !descriptions.has(reference)) {
                        appendDescription(reference, notes);
                        descriptions.add(reference);
                    }
                }
            });
        }
        function appendDescription(id, container) {
            const original = id && document.getElementById(id);
            if (!original) return false;
            const copy = original.cloneNode(true);
            [copy, ...copy.querySelectorAll('[id]')].forEach(n => n.removeAttribute('id'));
            copy.className = 'ca-category-note';
            container.append(copy);
            return true;
        }
        function update() {
            const active = fields.filter(f => quantity(f) > 0);
            const cents = active.reduce((sum, f) => sum + f.cents * quantity(f), 0);
            summaryItems.replaceChildren(...active.map(f => el('li', '', quantity(f) + ' × ' + ticketLabel(f))));
            total.textContent = active.length ? t.subtotal + (config.net_prices?' ('+t.net+')':'') + ': ' + money(cents) : t.select;
            button.textContent = !config.direct_checkout ? t.cart : active.length && cents === 0 ? t.register : t.next;
            const valid = active.length > 0 && active.every(f => !f.input.disabled && f.input.checkValidity());
            if (sticky) sticky.hidden = !valid || busy || primaryVisible || Boolean(document.activeElement?.matches('input[type="number"],input[type="text"],textarea,select'));
            if (sticky) {sticky.firstElementChild.textContent=total.textContent;sticky.lastElementChild.textContent=button.textContent;}
            fields.forEach(f => {
                if (!f.card) return;
                const count = quantity(f);
                f.card.setAttribute('aria-pressed', String(count > 0)); f.count.textContent = String(count);
                const canCount = f.input.type === 'number' && f.max > 1 && !f.input.disabled;
                f.additional.hidden = !canCount || count < 1 || f.expanded;
                f.counter.hidden = !canCount || !f.expanded || count < 1;
                f.minus.disabled = count < 1; f.plus.disabled = count >= f.max;
            });
        }
        advanced.addEventListener('toggle', () => {
            if (plain) return;
            selectionFieldset.hidden = advanced.open;
            kindFieldset.hidden = advanced.open;
            if (grouped) {
                if (advanced.open) advanced.after(summary);
                else advanced.before(summary, disclaimer, notes);
            }
            update();
        });
        fields.forEach(f => {f.input.addEventListener('change', update);f.input.addEventListener('input',update);});
        let sticky = null;
        let observer = null;
        let primaryVisible = true;
        if (config.sticky && 'IntersectionObserver' in window) {
            sticky = el('div', 'ca-sticky'); sticky.hidden = true;
            const stickyPrice = el('span');
            const jump = el('button', 'btn btn-primary', t.next); jump.type = 'button';
            jump.addEventListener('click', () => { summary.scrollIntoView({behavior: 'auto', block: 'center'}); button.focus(); });
            sticky.append(stickyPrice, jump); document.body.append(sticky);
            observer = new IntersectionObserver(entries => {
                const isVisible = entries[0].isIntersecting;
                primaryVisible = isVisible;
                stickyPrice.textContent = total.textContent; jump.textContent = button.textContent;
                sticky.hidden = isVisible || busy || !fields.some(f => quantity(f) > 0) || plain || Boolean(document.activeElement?.matches('input[type="number"],input[type="text"],textarea,select'));
            }, {threshold: 0});
            observer.observe(button);
            form.addEventListener('focusin', update);
            form.addEventListener('focusout', () => setTimeout(update,0));
        }
        const onSubmit = event => {
            if (plain) return;
            if (busy) { event.preventDefault(); event.stopImmediatePropagation(); return; }
            const active = fields.filter(f => quantity(f) > 0);
            const invalid = active.find(f => f.input.disabled || !f.input.checkValidity());
            if (!active.length || invalid) {
                event.preventDefault(); event.stopImmediatePropagation();
                error.textContent = t.select; error.hidden = false;
                const card = (invalid?.card?.matches(':not(:disabled)') ? invalid.card : null)
                    || cards.querySelector('button.ca-card:not(:disabled)');
                if (advanced.open) advanced.querySelector('input:not(:disabled)')?.focus();
                else {
                    const tier = card?.closest('.ca-tier');
                    if (tier && !tier.open) tier.querySelector('summary').focus();
                    else card?.focus();
                }
                return;
            }
            busy = true; button.setAttribute('aria-disabled', 'true'); form.setAttribute('aria-busy', 'true');
            status.textContent = t.busy;
            // Do not disable the native button before Pretix's async submit handler reads it.
            if (sticky) sticky.hidden = true;
        };
        form.addEventListener('submit', onSubmit, true);
        const resetBusy = () => {busy = false; button.removeAttribute('aria-disabled');form.removeAttribute('aria-busy');status.textContent = '';update();};
        window.addEventListener('pageshow', resetBusy);
        window.addEventListener('online', resetBusy);
        // Pretix re-enables its submit button after failed async operations.
        document.addEventListener('pretix:async-task-error', resetBusy);
        if (window.jQuery) window.jQuery(document).on('ajaxError.caBooking', (_event, _xhr, settings) => {
            if (busy && settings.type === 'POST' && settings.url === form.action) {
                resetBusy(); error.textContent=t.restore; error.hidden=false;
            }
        });
        fallback.addEventListener('click', () => {
            plain = true; advanced.open = true; selectionFieldset.hidden = true; kindFieldset.hidden = true;
            fallback.hidden = true; summary.hidden = true; shell.after(buttonWrapper);
            buttonWrapper.classList.remove('ca-primary'); form.removeEventListener('submit', onSubmit, true);
            if (sticky) {sticky.remove();sticky=null;} if (observer) observer.disconnect();
            resetBusy();
        });
        // No defaults on pages carrying a voucher, error, existing cart or restored native selection.
        const allowDefault = !initial.length && !document.querySelector('.alert-danger, .errorlist, .cart-row, #cart') && !new URLSearchParams(location.search).has('voucher');
        if (allowDefault && config.mode !== 'groups') {
            const candidate = fields.find(f => f.option.key === config.default && !f.disabled);
            if (candidate) {selected = candidate; kind = candidate.option.kind || 'ticket'; setQuantity(candidate, 1);}
        }
        drawCards(); advanced.open = false;
        selectionFieldset.hidden = false; kindFieldset.hidden = false;
        form.classList.add('ca-enhanced'); compactHeader(form, t); secondary(form, t);
        if (config.intro_details && config.intro?.[lang]) {
            const content=document.getElementById('content');
            const introBlocks=Array.from(content.children).filter(n=>n.tagName==='DIV' &&
                !n.classList.contains('page-header') && !n.classList.contains('ca-event-meta') &&
                n.textContent.trim() && !n.querySelector('form,input,details,summary,.alert,[role="alert"],.cart-row') &&
                !n.matches('.alert,[role="alert"]') && Boolean(n.compareDocumentPosition(form)&Node.DOCUMENT_POSITION_FOLLOWING));
            if (introBlocks.length) {
                const details=el('details','ca-secondary');details.append(el('summary','',t.help));
                introBlocks.forEach(n=>details.append(n));form.after(details);
                form.before(el('p','ca-intro',config.intro[lang]));
            }
        }
        const eventLine=el('p','ca-summary-event',document.querySelector('#content h1')?.textContent.trim() || '');
        summaryTitle.after(eventLine);
        update();
    }
    function compactHeader(form, t) {
        document.body.classList.add('ca-layout');
        const h1 = document.querySelector('#content h1');
        const sub = document.querySelector('h2.subevent-head');
        const infoRows = Array.from(document.querySelectorAll('#content .info-row'));
        const smallDate=h1?.querySelector('small');
        if (smallDate && infoRows.length) smallDate.remove();
        if (h1 && sub) {
            const title = sub.textContent.trim();
            if (h1.textContent.trim() !== title) {const small = el('p', 'ca-category', h1.textContent.trim());h1.before(small);}
            h1.replaceChildren(document.createTextNode(title)); sub.hidden = true;
        }
        if (h1 && infoRows.length) {
            const meta=el('div','ca-event-meta');
            infoRows.forEach(row=>meta.append(row));
            (h1.closest('.page-header') || h1).after(meta);
        }
        document.querySelectorAll('details.panel').forEach(d => {if (!d.querySelector('form'))d.classList.add('ca-date-switch');});
    }
    function secondary(form, t) {
        const voucherHeading = document.getElementById('redeem-a-voucher');
        const aside = voucherHeading?.closest('aside');
        if (aside) {
            const details = el('details', 'ca-secondary');
            details.append(el('summary', '', t.voucher));
            while (aside.firstChild) details.append(aside.firstChild);
            voucherHeading.classList.add('sr-only'); aside.append(details);
            details.open = Boolean(aside.querySelector('input[name="voucher"]')?.value || aside.querySelector('.has-error, .errorlist, .alert-danger'));
        }
        // Referral code box of the SELBSTSEIN affiliate plugin: folded like the voucher box.
        const referral = document.querySelector('aside.affiliate-event-code');
        if (referral && !referral.querySelector('details.ca-secondary')) {
            const details = el('details', 'ca-secondary');
            details.append(el('summary', '', t.referral));
            while (referral.firstChild) details.append(referral.firstChild);
            referral.querySelector('#affiliate-code-heading')?.classList.add('sr-only');
            details.querySelector('#affiliate-code-heading')?.classList.add('sr-only');
            referral.append(details);
            details.open = Boolean(details.querySelector('input[name="code"]')?.value || details.querySelector('.has-error, .errorlist, .alert-danger'));
        }
        const booked = document.getElementById('if-you-already-ordered-a-ticket');
        if (booked) {booked.textContent = t.booked;booked.closest('aside')?.classList.add('ca-secondary');}
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
    if (window.jQuery) window.jQuery(document).on('pretix:bind-forms', init);
})();
