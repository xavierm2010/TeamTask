/*
 * TeamTask — internationalisation (frontend).
 *
 * Les textes viennent du backend (Api.get_translations) : un seul jeu de fichiers
 * `locales/<code>.json` sert l'interface ET les messages d'erreur du backend.
 * AJOUTER UNE LANGUE = ajouter un fichier JSON dans `locales/` (voir docs).
 *
 * Marquage du HTML :
 *   data-i18n="clé"                  -> remplace le texte de l'élément
 *   data-i18n-title="clé"            -> attribut title      (idem : placeholder, label, textvide, aria-label)
 *
 * Dans le code JS : TT.t('clé', { paramètre: valeur, count: n }).
 * `count` choisit la forme `clé_one` / `clé_other` quand elle existe.
 *
 * Espace de noms unique `TT` : seul objet global ajouté par cette couche.
 */
const TT = (() => {
    const DEFAULT_LANGUAGE = 'en';
    const I18N_ATTRIBUTES = ['title', 'placeholder', 'label', 'textvide', 'aria-label'];
    const I18N_SELECTOR = ['[data-i18n]', ...I18N_ATTRIBUTES.map(a => `[data-i18n-${a}]`)].join(',');

    let language = DEFAULT_LANGUAGE;
    let messages = {};

    function t(key, params = {}) {
        let text;
        if (params.count !== undefined) {
            const form = pluralForm(params.count);
            text = messages[`${key}_${form}`];
        }
        if (text === undefined) text = messages[key];
        if (text === undefined) return key;                      // clé inconnue : visible et repérable
        return text.replace(/\{(\w+)\}/g, (m, name) => (name in params ? String(params[name]) : m));
    }

    function pluralForm(count) {
        try {
            return new Intl.PluralRules(language).select(count) === 'one' ? 'one' : 'other';
        } catch (e) {
            return count === 1 ? 'one' : 'other';
        }
    }

    /** Message d'une exception remontée par pywebview (backend déjà traduit). */
    function errorDetail(e) {
        return e && e.message ? e.message : String(e);
    }

    /** Texte d'un toast d'échec : TT.failure('toast.failed.saveLeave', e). */
    function failure(key, e) {
        return t(key, { detail: errorDetail(e) });
    }

    /** Traduit tous les éléments marqués sous `root` (document par défaut). */
    function applyTranslations(root = document) {
        root.querySelectorAll(I18N_SELECTOR).forEach(el => {
            if (el.dataset.i18n) el.textContent = t(el.dataset.i18n);
            for (const attr of I18N_ATTRIBUTES) {
                const key = el.getAttribute(`data-i18n-${attr}`);
                if (key) el.setAttribute(attr, t(key));
            }
        });
        document.documentElement.lang = language;
    }

    /** Date 'AAAA-MM-JJ' affichée dans la langue courante, sans décalage de fuseau. */
    function formatDate(raw, fallback = '') {
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw || '');
        if (!m) return fallback;
        const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
        return isNaN(d) ? fallback : d.toLocaleDateString(language);
    }

    function setMessages(payload) {
        language = payload.language || DEFAULT_LANGUAGE;
        messages = payload.messages || {};
        if (typeof UIKit !== 'undefined') {
            UIKit.setMessages({
                loading: t('ui.loading'), inactive: t('ui.inactive'), all: t('ui.all'),
                selections: (n) => t('ui.selections', { count: n }),
                labelValue: (label, value) => t('ui.labelValue', { label, value }),
                close: t('ui.close'), confirm: t('ui.confirm'), cancel: t('ui.cancel'),
                confirmTitle: t('ui.confirmTitle'),
            });
        }
    }

    /** Charge la langue courante depuis le backend puis traduit le DOM. */
    async function init(loader) {
        setMessages(await loader());
        applyTranslations();
        document.body.classList.remove('i18n-pending');
    }

    /** Langue de DayPilot (mois, jours) déclarée dans le fichier de langue : "_meta.daypilot". */
    function dayPilotLocale() {
        return messages['_meta.daypilot'] || 'en-us';
    }

    return {
        t, init, applyTranslations, setMessages, formatDate, failure, errorDetail, dayPilotLocale,
        get language() { return language; },
    };
})();
