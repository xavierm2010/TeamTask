/*
 * TeamTask — ui-kit.
 *
 * Composants web personnalisés (custom elements), sans aucune dépendance à la
 * logique métier de TeamTask ni aux autres scripts (échappement HTML interne,
 * textes injectés via UIKit.setMessages). Chargé AVANT les scripts applicatifs.
 *
 * Contient :
 *   - input-label / textarea-label / select-label -> champs de formulaire avec label intégré.
 *   - *-icon -> icônes SVG du panneau de gauche.
 *   - toast-stack + showToast() -> notifications non bloquantes (remplace alert()).
 *   - Dialogue de confirmation showConfirm() -> remplace confirm().
 */

// ==========================================
// SOCLE : textes par défaut (anglais) + échappement HTML
// ==========================================
// Les textes affichés par les composants (chargement, « Tous », boutons de
// confirmation...) sont injectés par la couche i18n via UIKit.setMessages().
/** Exécute `fn` dès que le DOM est prêt — y compris quand le script est chargé APRÈS DOMContentLoaded (chargeur séquentiel). */
function onDomReady(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn, { once: true });
    else fn();
}

const UIKit = {
    messages: {
        loading: "Loading...",
        inactive: "(inactive/removed)",
        all: "All",
        selections: (n) => `${n} selected`,
        labelValue: (label, value) => `${label}: ${value}`,
        close: "Close",
        confirm: "Confirm",
        cancel: "Cancel",
        confirmTitle: "Confirmation",
    },
    setMessages(overrides) {
        Object.assign(this.messages, overrides);
    },
    /** Échappe une valeur destinée à du HTML ou à un attribut HTML. */
    escape(value) {
        return String(value ?? "")
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    },
};

// ==========================================
// CHAMPS DE FORMULAIRE
// ==========================================
class InputLabel extends HTMLElement {
    static get observedAttributes() { return ["label", "placeholder"]; }

    connectedCallback() {
        const id = UIKit.escape(this.getAttribute("id"));
        const label = UIKit.escape(this.getAttribute("label"));
        const type = UIKit.escape(this.getAttribute("type") || "text");
        const placeholder = UIKit.escape(this.getAttribute("placeholder"));

        this.innerHTML = `
            <div class="field">
                <label for="${id}-field">${label}</label>
                <input type="${type}" id="${id}-field" placeholder="${placeholder}">
            </div>
        `;
        this._rendered = true;
    }

    // Libellé / placeholder modifiés après le rendu (ex: changement de langue).
    attributeChangedCallback(name, _old, value) {
        if (!this._rendered) return;
        if (name === "label") this.querySelector("label").textContent = value || "";
        if (name === "placeholder") this.querySelector("input").placeholder = value || "";
    }

    get value() {
        const input = this.querySelector('input');
        return input ? input.value : '';
    }

    set value(val) {
        const input = this.querySelector('input');
        if (input) input.value = val;
    }
}

class TextareaLabel extends HTMLElement {
    static get observedAttributes() { return ["label"]; }

    connectedCallback() {
        const id = UIKit.escape(this.getAttribute("id"));
        const label = UIKit.escape(this.getAttribute("label"));
        const rows = UIKit.escape(this.getAttribute("rows") || "2");

        this.innerHTML = `
            <div class="field">
                <label for="${id}-field">${label}</label>
                <textarea id="${id}-field" rows="${rows}"></textarea>
            </div>
        `;
        this._rendered = true;
    }

    attributeChangedCallback(name, _old, value) {
        if (!this._rendered) return;
        if (name === "label") this.querySelector("label").textContent = value || "";
    }

    get value() {
        const input = this.querySelector('textarea');
        return input ? input.value : '';
    }

    set value(val) {
        const input = this.querySelector('textarea');
        if (input) input.value = val;
    }
}

class SelectLabel extends HTMLElement {
    static get observedAttributes() { return ["label", "textvide"]; }

    connectedCallback() {
        const id = UIKit.escape(this.getAttribute("id"));
        const label = UIKit.escape(this.getAttribute("label"));

        this.innerHTML = `
            <div class="field">
                <label for="${id}-field">${label}</label>
                <select id="${id}-field">
                    <option value="">${UIKit.escape(UIKit.messages.loading)}</option>
                </select>
            </div>
        `;
        this._rendered = true;
    }

    attributeChangedCallback(name, _old, value) {
        if (!this._rendered) return;
        if (name === "label") this.querySelector("label").textContent = value || "";
        if (name === "textvide") {
            const first = this.querySelector("select").options[0];
            if (first && first.value === "") first.textContent = value || "";
        }
    }

    set options(elements) {
        const select = this.querySelector('select');
        if (!select) return;
        const textVide = this.getAttribute("TextVide") || "N/A";
        select.innerHTML = `<option value="">${UIKit.escape(textVide)}</option>`;
        elements.forEach(item => {
            const opt = document.createElement('option');
            opt.value = item;
            opt.textContent = item;
            select.appendChild(opt);
        });
    }

    get value() {
        const input = this.querySelector('select');
        return input ? input.value : '';
    }

    set value(val) {
        const input = this.querySelector('select');
        if (!input) return;
        if (val && !Array.from(input.options).some(o => o.value === val)) {
            // La valeur actuelle de la tâche n'est plus dans la liste des options
            // (ex: personne désactivée depuis, ou valeur de liste retirée).
            // On l'ajoute quand même : sinon le select retombe sur "" et la
            // prochaine sauvegarde effacerait silencieusement cette information.
            const opt = document.createElement('option');
            opt.value = val;
            opt.textContent = `${val} ${UIKit.messages.inactive}`;
            input.appendChild(opt);
        }
        input.value = val;
    }
}

// ==========================================
// NOTIFICATIONS TOAST
// ==========================================
// Usage (n'importe où dans script.js, à la place d'alert()) :
//   showToast("Message à afficher");                     -> type "info"
//   showToast("Tâche créée.", "success");
//   showToast("Impossible de créer la tâche : " + e, "error");
//   showToast("Nouvelle version disponible.", "warning");
//
// Découplage volontaire : showToast() se contente d'émettre un évènement DOM
// ("teamtask-toast") sur window. Le composant <toast-stack> (auto-monté au
// chargement de la page, voir en bas de ce fichier) l'écoute et affiche la
// notification. Aucune des deux parties n'a besoin de connaître l'autre.

const TOAST_ICONS = {
    info: `<svg viewBox="0 -960 960 960" width="20px" height="20px" fill="currentColor"><path d="M440-280h80v-240h-80v240Zm40-320q17 0 28.5-11.5T520-640q0-17-11.5-28.5T480-680q-17 0-28.5 11.5T440-640q0 17 11.5 28.5T480-600Zm0 520q-83 0-156-31.5T197-197q-54-54-85.5-127T80-480q0-83 31.5-156T197-763q54-54 127-85.5T480-880q83 0 156 31.5T763-763q54 54 85.5 127T880-480q0 83-31.5 156T763-197q-54 54-127 85.5T480-80Z"/></svg>`,
    success: `<svg viewBox="0 -960 960 960" width="20px" height="20px" fill="currentColor"><path d="m424-296 282-282-56-56-226 226-114-114-56 56 170 170Zm56 216q-83 0-156-31.5T197-197q-54-54-85.5-127T80-480q0-83 31.5-156T197-763q54-54 127-85.5T480-880q83 0 156 31.5T763-763q54 54 85.5 127T880-480q0 83-31.5 156T763-197q-54 54-127 85.5T480-80Z"/></svg>`,
    error: `<svg viewBox="0 -960 960 960" width="20px" height="20px" fill="currentColor"><path d="m336-280 144-144 144 144 56-56-144-144 144-144-56-56-144 144-144-144-56 56 144 144-144 144 56 56ZM480-80q-83 0-156-31.5T197-197q-54-54-85.5-127T80-480q0-83 31.5-156T197-763q54-54 127-85.5T480-880q83 0 156 31.5T763-763q54 54 85.5 127T880-480q0 83-31.5 156T763-197q-54 54-127 85.5T480-80Z"/></svg>`,
    warning: `<svg viewBox="0 -960 960 960" width="20px" height="20px" fill="currentColor"><path d="M40-120 480-880l440 760H40Zm440-120q17 0 28.5-11.5T520-280q0-17-11.5-28.5T480-320q-17 0-28.5 11.5T440-280q0 17 11.5 28.5T480-240Zm-40-120h80v-200h-80v200Z"/></svg>`,
};

const TOAST_DEFAULT_DURATIONS = {
    info: 4000,
    success: 4000,
    error: 20000,      // un message d'erreur doit pouvoir être lu en entier (et copié)
    warning: 10000,
};

// action (optionnel) : { label, onClick } -> bouton dans le toast ; un clic ferme le toast puis appelle onClick().
function showToast(message, type = "info", duration, action) {
    if (duration === undefined) duration = TOAST_DEFAULT_DURATIONS[type] ?? 5000;
    window.dispatchEvent(new CustomEvent("teamtask-toast", {
        detail: { message, type, duration, action }
    }));
}

class ToastStack extends HTMLElement {
    connectedCallback() {
        // Un <dialog> ouvert avec showModal() (nos modals de paramètres, tâche,
        // activité...) est placé par le navigateur dans le "top layer", une
        // couche au-dessus de tout le DOM normal — aucun z-index ne permet de
        // passer devant depuis l'extérieur. La Popover API place elle aussi
        // toast-stack dans ce top layer, donc au-dessus des dialogs (backdrop
        // flouté inclus). Détection de support : si absente, on continue sans
        // (le toast retombe simplement derrière un modal ouvert, comme avant).
        this._popoverSupported = typeof this.showPopover === "function";
        if (this._popoverSupported) {
            this.setAttribute("popover", "manual");
        }

        this._onToast = (e) => this._addToast(e.detail);
        window.addEventListener("teamtask-toast", this._onToast);
    }

    disconnectedCallback() {
        window.removeEventListener("teamtask-toast", this._onToast);
    }

    _addToast({ message, type, duration, action }) {
        const toast = document.createElement("div");
        toast.className = `toast toast-${TOAST_ICONS[type] ? type : "info"}`;

        const icon = document.createElement("span");
        icon.className = `toast-icon toast-${TOAST_ICONS[type] ? type : "info"}`;
        icon.innerHTML = TOAST_ICONS[type] || TOAST_ICONS.info;

        const text = document.createElement("span");
        text.className = "toast-message";
        text.textContent = message; // textContent : jamais d'injection HTML, même si `message` vient d'une erreur backend

        const close = document.createElement("button");
        close.className = "toast-close";
        close.type = "button";
        close.setAttribute("aria-label", UIKit.messages.close);
        close.textContent = "✕";

        let actionBtn = null;
        if (action && action.label && typeof action.onClick === "function") {
            const body = document.createElement("div");
            body.className = "toast-body";
            actionBtn = document.createElement("button");
            actionBtn.className = "toast-action";
            actionBtn.type = "button";
            actionBtn.textContent = action.label;
            body.append(text, actionBtn);
            toast.append(icon, body, close);
        } else {
            toast.append(icon, text, close);
        }
        this.appendChild(toast);
        this._bringToFront();

        let dismissed = false;
        const dismiss = () => {
            if (dismissed) return;
            dismissed = true;
            toast.classList.add("toast-leaving");
            setTimeout(() => {
                toast.remove();
                // Plus rien à afficher : on referme le popover pour ne pas
                // laisser un élément vide bloquer inutilement le top layer.
                if (this._popoverSupported && !this.hasChildNodes() && this.matches(":popover-open")) {
                    this.hidePopover();
                }
            }, 200); // laisse l'animation de sortie se jouer
        };

        close.addEventListener("click", dismiss);
        if (actionBtn) {
            actionBtn.addEventListener("click", () => {
                dismiss();
                action.onClick();
            });
        }
        if (duration > 0) setTimeout(dismiss, duration);
    }

    _bringToFront() {
        if (!this._popoverSupported) return;
        // Dans le top layer, le dernier élément affiché passe au-dessus des
        // précédents. On referme puis rouvre à chaque nouveau toast pour être
        // certain de repasser devant une dialog ouverte APRÈS le premier toast
        // (sinon l'ordre d'ouverture jouerait en notre défaveur).
        if (this.matches(":popover-open")) this.hidePopover();
        this.showPopover();
    }
}

customElements.define("toast-stack", ToastStack);

// Auto-montage : pas besoin de toucher index.html pour ajouter <toast-stack>.
onDomReady(() => {
    if (!document.querySelector("toast-stack")) {
        document.body.appendChild(document.createElement("toast-stack"));
    }
});


// ==========================================
// DIALOGUE DE CONFIRMATION
// ==========================================
// Usage (remplace confirm(), qui bloquait le thread et ne pouvait pas être stylé) :
//   if (!await showConfirm({ message: "Supprimer cette tâche ?" })) return;
//   if (!await showConfirm({
//       title: "Suppression définitive",
//       message: "Supprimer cette tâche et toutes ses activités planifiées ?",
//       confirmLabel: "Supprimer",
//       variant: "danger"
//   })) return;
//
// showConfirm() retourne une Promise<boolean> : true si "Confirmer" a été
// cliqué, false pour "Annuler", Échap, ou clic sur le backdrop.

function showConfirm(options = {}) {
    let dialogEl = document.querySelector("confirm-dialog");
    if (!dialogEl) {
        dialogEl = document.createElement("confirm-dialog");
        document.body.appendChild(dialogEl);
    }
    return dialogEl.open(options);
}

class ConfirmDialog extends HTMLElement {
    connectedCallback() {
        // Structure alignée sur .modal / .modal-content / .modal-actions
        // (déjà stylées dans style.css) pour rester visuellement cohérent
        // avec settingsModal / tacheModal / activityModal.
        this.innerHTML = `
            <dialog class="modal confirm-dialog">
                <div class="modal-content">
                    <h2 class="confirm-dialog-title"></h2>
                    <p class="confirm-dialog-message"></p>
                    <div class="modal-actions">
                        <button type="button" class="btn confirm-dialog-confirm"></button>
                        <button type="button" class="btn gris confirm-dialog-cancel"></button>
                    </div>
                </div>
            </dialog>
        `;
 
        this._dialog = this.querySelector("dialog");
        this._titleEl = this.querySelector(".confirm-dialog-title");
        this._messageEl = this.querySelector(".confirm-dialog-message");
        this._confirmBtn = this.querySelector(".confirm-dialog-confirm");
        this._cancelBtn = this.querySelector(".confirm-dialog-cancel");
 
        this._resolve = null;
 
        this._confirmBtn.addEventListener("click", () => this._settle(true));
        this._cancelBtn.addEventListener("click", () => this._settle(false));
 
        // Échap ou clic sur le backdrop -> le <dialog> émet "close" sans passer
        // par nos boutons : on considère ça comme une annulation.
        this._dialog.addEventListener("close", () => this._settle(false));
    }

    open({
        title = UIKit.messages.confirmTitle,
        message = "",
        confirmLabel = UIKit.messages.confirm,
        cancelLabel = UIKit.messages.cancel,
        variant = "default", // "default" | "danger"
    } = {}) {
        this._titleEl.textContent = title;
        this._messageEl.textContent = message; // textContent : jamais d'injection HTML
        this._confirmBtn.textContent = confirmLabel;
        this._cancelBtn.textContent = cancelLabel;
        this._confirmBtn.classList.toggle("red", variant === "danger");
 
        this._dialog.showModal();
 
        return new Promise((resolve) => {
            this._resolve = resolve;
        });
    }
 
    _settle(result) {
        if (!this._resolve) return; // déjà réglé (ex: "close" après clic bouton) -> on ignore
        const resolve = this._resolve;
        this._resolve = null;
        if (this._dialog.open) this._dialog.close();
        resolve(result);
    }
}

customElements.define("confirm-dialog", ConfirmDialog);

// ==========================================
// MULTI-SELECT — liste déroulante à sélection multiple (filtres)
// Usage : <multi-select id="filter" label="filtre"></multi-select>
//   el.setOptions([{value, label, exclusive?}], selectedValues)
//   el.value -> tableau des valeurs sélectionnées ([] = « Tous »)
//   Événement 'change' émis à chaque modification.
//   Une option `exclusive` ne se combine avec aucune autre.
// ==========================================
class MultiSelect extends HTMLElement {
    _options = [];
    _selected = new Set();
    _ready = false;

    static get observedAttributes() { return ["label"]; }

    // Libellé modifié après le rendu (ex: changement de langue).
    attributeChangedCallback() {
        if (this._text) this._sync();
    }

    connectedCallback() {
        if (this._ready) return;
        this._ready = true;
        this.innerHTML = `
            <button type="button" class="ms-trigger">
                <span class="ms-text"></span><span class="ms-caret">▾</span>
            </button>
            <div class="ms-panel" popover></div>`;
        this._trigger = this.querySelector(".ms-trigger");
        this._text = this.querySelector(".ms-text");
        this._panel = this.querySelector(".ms-panel");
        this._trigger.popoverTargetElement = this._panel;

        // Le panneau est en position fixe : on le recolle au bouton tant qu'il est
        // ouvert (scroll de n'importe quel conteneur, redimensionnement).
        this._onViewportChange = e => {
            if (e.target instanceof Node && this._panel.contains(e.target)) return; // scroll interne
            this._position();
        };
        this._panel.addEventListener("beforetoggle", e => {
            if (e.newState === "open") {
                this._position();
                window.addEventListener("scroll", this._onViewportChange, true);
                window.addEventListener("resize", this._onViewportChange);
            } else {
                this._stopTracking();
            }
        });
        this._panel.addEventListener("change", e => {
            e.stopPropagation(); // on réémet notre propre 'change'
            const input = e.target;
            if (input.dataset.all !== undefined) this._selected.clear();
            else this._toggle(input.value);
            this._sync();
            this.dispatchEvent(new Event("change", { bubbles: true }));
        });
        this._buildPanel();
    }

    disconnectedCallback() {
        this._stopTracking();
    }

    _stopTracking() {
        if (!this._onViewportChange) return;
        window.removeEventListener("scroll", this._onViewportChange, true);
        window.removeEventListener("resize", this._onViewportChange);
    }

    setOptions(options, selected = []) {
        this._options = options;
        this._selected = new Set(selected.filter(v => options.some(o => o.value === v)));
        if (this._ready) this._buildPanel();
    }

    get value() { return [...this._selected]; }
    set value(arr) {
        this._selected = new Set(arr || []);
        if (this._ready) this._sync();
    }

    _toggle(value) {
        if (this._selected.has(value)) { this._selected.delete(value); return; }
        const opt = this._options.find(o => o.value === value);
        if (opt?.exclusive) {
            this._selected.clear();
        } else {
            for (const v of [...this._selected]) {
                if (this._options.find(o => o.value === v)?.exclusive) this._selected.delete(v);
            }
        }
        this._selected.add(value);
    }

    _buildPanel() {
        this._panel.innerHTML =
            `<label class="ms-item"><input type="checkbox" data-all><span>${UIKit.escape(UIKit.messages.all)}</span></label>` +
            this._options.map(o => `
                <label class="ms-item">
                    <input type="checkbox" value="${UIKit.escape(o.value)}">
                    <span>${UIKit.escape(o.label)}</span>
                </label>`).join("");
        this._sync();
    }

    // Met à jour cases cochées + libellé sans reconstruire (garde le focus clavier).
    _sync() {
        this._panel.querySelectorAll("input").forEach(i => {
            i.checked = i.dataset.all !== undefined
                ? this._selected.size === 0
                : this._selected.has(i.value);
        });
        const n = this._selected.size;
        const label = this.getAttribute("label") || "";
        const summary = n === 0 ? UIKit.messages.all
            : n === 1 ? (this._options.find(o => o.value === [...this._selected][0])?.label ?? "")
            : UIKit.messages.selections(n);
        this._text.textContent = UIKit.messages.labelValue(label, summary);
        this._trigger.classList.toggle("active", n > 0);
    }

    _position() {
        const r = this._trigger.getBoundingClientRect();
        const p = this._panel;
        // Bouton sorti de l'écran (scroll) : on ferme plutôt que de laisser flotter le panneau.
        if (r.bottom < 0 || r.top > window.innerHeight) {
            if (p.matches(":popover-open")) p.hidePopover();
            return;
        }
        p.style.left = `${r.left}px`;
        p.style.top = `${r.bottom + 4}px`;
        p.style.minWidth = `${r.width}px`;
        p.style.maxHeight = `${window.innerHeight - r.bottom - 16}px`;
    }
}

customElements.define("multi-select", MultiSelect);

// ==========================================
// ICÔNES — SVG
// ==========================================
class TacheIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" height="24px" viewBox="0 -960 960 960" width="24px" fill="currentColor">
            <path d="M200-120q-33 0-56.5-23.5T120-200v-560q0-33 23.5-56.5T200-840h168q13-36 43.5-58t68.5-22q38 0 68.5 22t43.5 58h168q33 0 56.5 23.5T840-760v560q0 33-23.5 56.5T760-120H200Zm0-80h560v-560H200v560Zm80-80h280v-80H280v80Zm0-160h400v-80H280v80Zm0-160h400v-80H280v80Zm221.5-198.5Q510-807 510-820t-8.5-21.5Q493-850 480-850t-21.5 8.5Q450-833 450-820t8.5 21.5Q467-790 480-790t21.5-8.5ZM200-200v-560 560Z"/>
        </svg>`;
    }
}

class CalendarIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" height="24px" viewBox="0 -960 960 960" width="24px" fill="currentColor">
            <path d="M200-80q-33 0-56.5-23.5T120-160v-560q0-33 23.5-56.5T200-800h40v-80h80v80h320v-80h80v80h40q33 0 56.5 23.5T840-720v560q0 33-23.5 56.5T760-80H200Zm0-80h560v-400H200v400Zm0-480h560v-80H200v80Zm0 0v-80 80Zm280 240q-17 0-28.5-11.5T440-440q0-17 11.5-28.5T480-480q17 0 28.5 11.5T520-440q0 17-11.5 28.5T480-400Zm-188.5-11.5Q280-423 280-440t11.5-28.5Q303-480 320-480t28.5 11.5Q360-457 360-440t-11.5 28.5Q337-400 320-400t-28.5-11.5ZM640-400q-17 0-28.5-11.5T600-440q0-17 11.5-28.5T640-480q17 0 28.5 11.5T680-440q0 17-11.5 28.5T640-400ZM480-240q-17 0-28.5-11.5T440-280q0-17 11.5-28.5T480-320q17 0 28.5 11.5T520-280q0 17-11.5 28.5T480-240Zm-188.5-11.5Q280-263 280-280t11.5-28.5Q303-320 320-320t28.5 11.5Q360-297 360-280t-11.5 28.5Q337-240 320-240t-28.5-11.5ZM640-240q-17 0-28.5-11.5T600-280q0-17 11.5-28.5T640-320q17 0 28.5 11.5T680-280q0 17-11.5 28.5T640-240Z"/>
        </svg>`;
    }
}

class ChargeIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" height="24px" viewBox="0 -960 960 960" width="24px" fill="currentColor">
            <path d="M280-280h80v-200h-80v200Zm160 0h80v-360h-80v360Zm160 0h80v-120h-80v120ZM200-120q-33 0-56.5-23.5T120-200v-560q0-33 23.5-56.5T200-840h560q33 0 56.5 23.5T840-760v560q0 33-23.5 56.5T760-120H200Zm0-80h560v-560H200v560Z"/>
        </svg>`;
    }
}

class CongeIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" height="24px" viewBox="0 -960 960 960" width="24px" fill="currentColor">
            <path d="M784-120 530-374l56-56 254 254-56 56Zm-546-28q-60-60-89-135t-29-153q0-78 29-152t89-134q60-60 134.5-89.5T525-841q78 0 152.5 29.5T812-722L238-148Zm8-122 54-54q-16-21-30.5-43T243-411q-12-22-21-44t-16-43q-11 59-1.5 118T246-270Zm112-110 222-224q-43-33-86.5-53.5t-81.5-28q-38-7.5-68.5-2.5T296-666q-17 18-22 48.5t2.5 69q7.5 38.5 28 81.5t53.5 87Zm278-280 56-54q-53-32-112-42t-118 2q22 7 44 16t44 20.5q22 11.5 43.5 26T636-660Z"/>
        </svg>`;
    }
}

class ParamIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" height="24px" viewBox="0 -960 960 960" width="24px" fill="currentColor">
            <path d="m370-80-16-128q-13-5-24.5-12T307-235l-119 50L78-375l103-78q-1-7-1-13.5v-27q0-6.5 1-13.5L78-585l110-190 119 50q11-8 23-15t24-12l16-128h220l16 128q13 5 24.5 12t22.5 15l119-50 110 190-103 78q1 7 1 13.5v27q0 6.5-2 13.5l103 78-110 190-118-50q-11 8-23 15t-24 12L590-80H370Zm70-80h79l14-106q31-8 57.5-23.5T639-327l99 41 39-68-86-65q5-14 7-29.5t2-31.5q0-16-2-31.5t-7-29.5l86-65-39-68-99 42q-22-23-48.5-38.5T533-694l-13-106h-79l-14 106q-31 8-57.5 23.5T321-633l-99-41-39 68 86 64q-5 15-7 30t-2 32q0 16 2 31t7 30l-86 65 39 68 99-42q22 23 48.5 38.5T427-266l13 106Zm42-180q58 0 99-41t41-99q0-58-41-99t-99-41q-59 0-99.5 41T342-480q0 58 40.5 99t99.5 41Zm-2-140Z"/>
        </svg>`;
    }
}

class TrashIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" height="24px" width="24px" fill="currentColor">
            <path d="M7,21q-0.82,0-1.41-0.59T5,19V6H4V4H9V3h6V4h5V6H19V19q0,0.82-0.59,1.41T17,21H7ZM17,6H7V19H17V6ZM9,17h2V8H9v9Zm4,0h2V8H13v9ZM7,6V19V6Z"/>
        </svg>`;
    }
}

class arrowUpIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" height="21px" width="21px" fill="currentColor">
            <path d="M11,18V8.8L7.4,12.4L6,11l6-6l6,6l-1.4,1.4L13,8.8V18H11Z"/>
        </svg>`;
    }
}

class arrowDownIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" height="21px" width="21px" fill="currentColor">
	        <path d="M12,18L6,12l1.4-1.4L11,14.2V5h2v9.2l3.6-3.6L18,12l-6,6Z"/>
        </svg>`;
    }
}

class starIcon extends HTMLElement {
    connectedCallback() {
        this.innerHTML = `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" height="12px" width="12px" fill="currentColor">
            <path d="M5.83,21l1.63-7.03L2,9.25L9.2,8.63L12,2l2.8,6.63L22,9.25l-5.45,4.72L18.18,21L12,17.27L5.83,21Z"/>
        </svg>`;
    }
}

customElements.define("input-label", InputLabel);
customElements.define("textarea-label", TextareaLabel);
customElements.define("select-label", SelectLabel);
customElements.define("tache-icon", TacheIcon);
customElements.define("calendar-icon", CalendarIcon);
customElements.define("param-icon", ParamIcon);
customElements.define("charge-icon", ChargeIcon);
customElements.define("conge-icon", CongeIcon);
customElements.define("trash-icon", TrashIcon);
customElements.define("arrowup-icon", arrowUpIcon);
customElements.define("arrowdown-icon", arrowDownIcon);
customElements.define("star-icon", starIcon);
 
// Auto-montage : pas besoin de toucher index.html pour ajouter ces éléments.
onDomReady(() => {
    if (!document.querySelector("toast-stack")) {
        document.body.appendChild(document.createElement("toast-stack"));
    }
    if (!document.querySelector("confirm-dialog")) {
        document.body.appendChild(document.createElement("confirm-dialog"));
    }
});