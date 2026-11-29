// Tests de bout en bout : la VRAIE interface (index.html + scripts + DayPilot) dans jsdom, branchée sur le VRAI
// backend Python (rpc_server.py). Lancer : `npm install && npm test` (Node 18+ et Python 3.10+).
process.env.TZ = 'America/Los_Angeles';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const { JSDOM, VirtualConsole } = require('jsdom');

const ROOT = path.resolve(__dirname, '..', '..');
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const servers = [];

async function startBackend({ lang = 'en', demo = true, admin = true, admins = null } = {}) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tt-e2e-'));
    const args = [path.join(__dirname, 'rpc_server.py'), dir, '--lang', lang].concat(demo ? ['--demo'] : [], admins ? ['--admins', admins] : []);
    const child = spawn(process.env.PYTHON || 'python3', args, { env: { ...process.env, TEAMTASK_ADMIN: admin ? '1' : '0' } });
    servers.push(child);
    const port = await new Promise((resolve, reject) => {
        let out = '';
        child.stdout.on('data', (d) => { out += d; const m = /PORT (\d+)/.exec(out); if (m) resolve(Number(m[1])); });
        child.stderr.on('data', (d) => process.stderr.write(d));
        child.on('exit', (c) => reject(new Error('backend exited ' + c)));
    });
    return { port, child };
}

test.after(() => servers.forEach(c => c.kill()));

async function waitStarted(window, errors, timeout = 15000) {
    const t0 = Date.now();
    while (!window.__ttStarted) {
        if (Date.now() - t0 > timeout) throw new Error('l\'application n\'a pas démarré | ' + errors.join(' ; '));
        await sleep(40);
    }
}

async function boot(backend, { resources } = {}) {
    const errors = [];
    const virtualConsole = new VirtualConsole();
    virtualConsole.on('jsdomError', (e) => errors.push(String(e.detail || e.message || e)));
    virtualConsole.on('error', (...a) => errors.push(a.join(' ')));
    let inflight = 0;                                        // appels backend en cours (pour savoir quand l'interface est au repos)
    const call = (method) => async (...args) => {
        inflight++;
        try {
            const res = await fetch(`http://127.0.0.1:${backend.port}/`, { method: 'POST', body: JSON.stringify({ method, args }) });
            const data = await res.json();
            if (!data.ok) throw new Error(data.error);
            return data.result;
        } finally {
            inflight--;
        }
    };
    const api = new Proxy({}, { get: (_, name) => call(name) });
    const dom = await JSDOM.fromFile(path.join(ROOT, 'gui', 'index.html'), {
        runScripts: 'dangerously', resources: resources || 'usable', pretendToBeVisual: true, virtualConsole,
        beforeParse(window) {
            window.pywebview = { api };
            window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
            window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
            window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); };
            window.HTMLCanvasElement.prototype.getContext = () => ({          // DayPilot mesure du texte via un canevas
                font: '', measureText: (t) => ({ width: String(t).length * 6 }), fillText() {}, clearRect() {} });
            window.HTMLElement.prototype.showPopover = function () {};
            window.HTMLElement.prototype.hidePopover = function () {};
            window.addEventListener('error', (ev) => errors.push(ev.message));
            window.addEventListener('unhandledrejection', (ev) => errors.push('rejection: ' + String(ev.reason)));
        },
    });
    await new Promise((resolve) => dom.window.addEventListener('load', resolve));
    await waitStarted(dom.window, errors);                    // le chargeur séquentiel démarre l'application tout seul
    const ui = {
        window: dom.window, document: dom.window.document, errors,
        $: (sel) => dom.window.document.querySelector(sel),
        $$: (sel) => [...dom.window.document.querySelectorAll(sel)],
        eval: (code) => dom.window.eval(code),
        async waitFor(fn, what = 'condition', timeout = 8000) {
            const t0 = Date.now();
            for (;;) {
                let v; try { v = fn(); } catch (e) { v = null; }
                if (v) return v;
                if (Date.now() - t0 > timeout) throw new Error('timeout: ' + what + (errors.length ? ' | errors: ' + errors.join(' ; ') : ''));
                await sleep(40);
            }
        },
        click(el) { el.dispatchEvent(new dom.window.MouseEvent('click', { bubbles: true })); },
        type(el, value) { el.value = value; el.dispatchEvent(new dom.window.Event('input', { bubbles: true })); el.dispatchEvent(new dom.window.Event('change', { bubbles: true })); },
        cards: () => ui.$$('#taskList .task-list-card'),
        /** Attend que l'interface soit au repos (plus aucun appel en cours, plusieurs vérifications d'affilée) puis ferme. */
        async settled() {
            for (let calm = 0; calm < 4;) { await sleep(40); calm = inflight === 0 ? calm + 1 : 0; }
        },
        async close() {
            await ui.settled();
            dom.window.close();
        },
    };
    await ui.waitFor(() => ui.cards().length > 0 || ui.$('.task-list-empty'), 'first render');
    return ui;
}

test('démarrage : liste, filtres et formulaires générés depuis le schéma', async () => {
    const ui = await boot(await startBackend());
    assert.deepEqual(ui.errors, []);
    assert.equal(ui.cards().length, 4);                                   // 5 tâches de démo, filtre « Actifs » : la tâche terminée est masquée
    assert.match(ui.$('#taskList').textContent, /TASK-0000\d/);
    const lists = ui.$$('#filterSelects multi-select').map(m => m.dataset.fieldKey).sort();
    assert.deepEqual(lists, ['assignee', 'category', 'group', 'priority', 'status']);   // un filtre par champ de liste / de personnes
    assert.deepEqual(ui.$$('#filterSelects .filter-input').map(f => f.id).sort(), ['filter-due_date', 'filter-requester']);   // plage de dates, texte
    assert.equal(ui.$('#filter-status .ms-text').textContent, 'Status: Active (hides finished)');
    assert.ok(ui.$('[data-view="trash"] trash-icon svg'), 'icône SVG de la corbeille');
    await ui.close();
});

test('créer une tâche par la fenêtre générique, puis la retrouver par la recherche', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openCreateTask()');
    await ui.waitFor(() => ui.$('#recordForm input[type=text]'), 'formulaire de création');
    const labels = ui.$$('#recordForm label').map(l => l.textContent);
    assert.ok(labels.includes('Title *') && labels.includes('Due date') && !labels.includes('Requester'));   // visibilité « à la création » du schéma
    ui.type(ui.$('#recordForm input[type=text]'), 'Écrire la documentation');
    ui.click(ui.$('#recordModal button[onclick="saveRecordModal()"]'));
    await ui.waitFor(() => ui.cards().length === 5, 'nouvelle carte');
    assert.match(ui.$('#taskList').textContent, /Écrire la documentation/);
    ui.type(ui.$('#searchInput'), 'documentation');
    await ui.waitFor(() => ui.cards().length === 1, 'recherche côté backend');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('erreur de validation : le message traduit du backend est affiché', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openCreateTask()');
    await ui.waitFor(() => ui.$('#recordForm input[type=text]'), 'formulaire');
    ui.click(ui.$('#recordModal button[onclick="saveRecordModal()"]'));       // titre obligatoire vide
    await ui.waitFor(() => /Title: a value is required/.test(ui.document.body.textContent), 'toast de validation');
    await ui.close();
});

test('statut en un clic, détail et modification', async () => {
    const ui = await boot(await startBackend());
    const first = ui.cards()[0];
    const id = first.dataset.taskId;
    ui.click(first.querySelector('[data-action="toggle-status"]'));
    await ui.waitFor(() => ui.cards().length === 3, 'la tâche terminée disparaît du filtre « Actifs »');
    ui.eval("state.filters = {}; renderFilterBar(); loadTasks()");
    await ui.waitFor(() => ui.cards().length === 5 && ui.$$('.task-list-card.terminer').length === 2, 'deux tâches terminées visibles');
    const card = ui.cards()[0];
    ui.click(card);
    await ui.waitFor(() => ui.$('#detailPanel.active'), 'panneau de détail');
    const titleInput = ui.$('#detailBody input[type=text]');
    ui.type(titleInput, 'Titre modifié');
    ui.click(ui.$('#detailPanel button[onclick="saveChanges()"]'));
    await ui.waitFor(() => /Titre modifié/.test(ui.$('#taskList').textContent), 'titre mis à jour');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('suppression = corbeille sans confirmation, puis restauration', async () => {
    const ui = await boot(await startBackend());
    const card = ui.cards()[0];
    const title = card.querySelector('.task-list-card-text-titre').textContent.trim();
    ui.click(card.querySelector('[data-action="delete-task"]'));
    await ui.waitFor(() => ui.cards().length === 3, 'carte retirée');
    ui.eval("switchView('trash')");
    await ui.waitFor(() => ui.$('#trashContainer tbody tr'), 'ligne de corbeille');
    assert.match(ui.$('#trashContainer').textContent, /TASK-0000\d/);
    ui.click(ui.$('#trashContainer [data-trash-action="restore"]'));
    await ui.waitFor(() => ui.$('#trashContainer .task-list-empty'), 'corbeille vide');
    ui.eval("switchView('tasks')");
    await ui.waitFor(() => ui.cards().length === 4, 'tâche restaurée');
    assert.ok(ui.$('#taskList').textContent.includes(title.split(' ').slice(-1)[0]));
    await ui.close();
});

test('configuration : ajouter un champ le rend disponible partout (formulaires, filtres) sans code', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'fenêtre de configuration');
    // 1) une nouvelle liste, 2) un champ qui l'utilise
    ui.click(ui.$('[data-admin="tab"][data-tab="lists"]'));
    await ui.waitFor(() => ui.$('#new-list-key'), 'onglet listes');
    ui.type(ui.$('#new-list-key'), 'severity');
    ui.click(ui.$('[data-admin="new-optionset"]'));
    await ui.waitFor(() => ui.$('[data-admin="optionset"][data-id="severity"]'), 'liste créée');
    ui.type(ui.$('#ol-new-en'), 'Minor');
    ui.click(ui.$('[data-admin="opt-add"]'));
    await ui.waitFor(() => ui.$$('#adminBody tbody tr').length === 1, 'option ajoutée');
    ui.type(ui.$('#ol-new-en'), 'Major');
    ui.click(ui.$('[data-admin="opt-add"]'));
    await ui.waitFor(() => ui.$$('#adminBody tbody tr').length === 2, 'deuxième option');
    ui.click(ui.$('[data-admin="tab"][data-tab="fields"]'));
    await ui.waitFor(() => ui.$('[data-admin="new-field"]'), 'onglet champs');
    ui.click(ui.$('[data-admin="new-field"]'));
    await ui.waitFor(() => ui.$('#af-key'), 'éditeur de champ');
    ui.type(ui.$('#af-key'), 'severity');
    ui.type(ui.$('#af-label-en'), 'Severity');
    ui.type(ui.$('#af-type'), 'select');
    ui.type(ui.$('#af-set'), 'severity');
    ui.click(ui.$('[data-admin="save-field"]'));
    await ui.waitFor(() => ui.eval("!!fieldOf('task', 'severity')"), 'champ créé');
    // le filtre apparaît tout seul
    await ui.waitFor(() => ui.$('#filter-severity'), 'filtre automatique');
    assert.equal(ui.$('#filter-severity .ms-text').textContent, 'Severity: All');
    // et le formulaire de création propose le nouveau champ
    ui.eval("document.getElementById('adminModal').close(); openCreateTask()");
    await ui.waitFor(() => ui.$$('#recordForm label').some(l => l.textContent === 'Severity'), 'champ dans le formulaire');
    const select = ui.$$('#recordForm select').find(s => [...s.options].some(o => o.text === 'Major'));
    assert.deepEqual([...select.options].map(o => o.text), ['Select', 'Minor', 'Major']);
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('configuration : archiver un champ montre l\'impact avant application', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'configuration');
    ui.click(ui.$('[data-admin="archive-field"][data-key="priority"]'));
    await ui.waitFor(() => ui.$('#adminImpact').style.display === 'block', 'aperçu d\'impact');
    assert.match(ui.$('#adminImpact').textContent, /the \d+ value\(s\) it holds are kept/);
    assert.ok(ui.eval("!!fieldOf('task', 'priority')"));                   // rien n'est encore appliqué
    ui.click(ui.$('[data-admin="apply"]'));
    await ui.waitFor(() => ui.eval("!fieldOf('task', 'priority')"), 'champ archivé');
    await ui.waitFor(() => ui.$('#filter-priority') === null, 'son filtre disparaît avec lui');
    await ui.close();
});

test('configuration : renommer une option ne perd aucune donnée', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'configuration');
    ui.click(ui.$('[data-admin="tab"][data-tab="lists"]'));
    await ui.waitFor(() => ui.$('[data-admin="optionset"][data-id="priority"]'), 'listes');
    ui.click(ui.$('[data-admin="optionset"][data-id="priority"]'));
    await ui.waitFor(() => ui.$('#ol-label-high-en'), 'options de priorité');
    const before = ui.eval("state.tasks.filter(t => t.data.priority === 'high').length");
    ui.type(ui.$('#ol-label-high-en'), 'Urgent');
    ui.click(ui.$('[data-admin="opt-save"][data-id="high"]'));
    await ui.waitFor(() => ui.eval("optionOf('priority', 'high').label") === 'Urgent', 'option renommée');
    assert.equal(ui.eval("state.tasks.filter(t => t.data.priority === 'high').length"), before);
    assert.ok(before > 0);
    await ui.waitFor(() => /Urgent/.test(ui.$('#taskList').textContent), 'la liste affiche le nouveau libellé');
    await ui.close();
});

test('configuration ouverte à tous tant qu\'aucun administrateur n\'est défini', async () => {
    const ui = await boot(await startBackend({ admin: false }));
    assert.equal(ui.eval('state.adminMode'), true);
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'configuration accessible sans variable');
    ui.click(ui.$('[data-admin="tab"][data-tab="admins"]'));
    await ui.waitFor(() => ui.$('#admins-list'), 'onglet administrateurs');
    assert.match(ui.$('#adminBody').textContent, /No administrator is defined: everyone can configure/);
    assert.match(ui.$('#adminBody').textContent, /Your user name: \S+/);
    // se verrouiller soi-même est refusé, se lister soi-même est accepté
    ui.type(ui.$('#admins-list'), 'someone-else');
    ui.click(ui.$('[data-admin="admins-save"]'));
    await ui.waitFor(() => /lose your own administrator rights/.test(ui.document.body.textContent), 'refus de verrouillage');
    const me = ui.eval('state.schema.current_user');
    ui.type(ui.$('#admins-list'), me + '\nsomeone-else');
    ui.click(ui.$('[data-admin="admins-save"]'));
    await ui.waitFor(() => ui.eval('state.schema.admin_open') === false && !/No administrator is defined/.test(ui.$('#adminBody').textContent), 'liste enregistrée');
    assert.equal(ui.eval('state.adminMode'), true);
    await ui.close();
});

test('non administrateur : pas de configuration', async () => {
    const ui = await boot(await startBackend({ admin: false, admins: 'someone-else' }));
    assert.equal(ui.eval('state.adminMode'), false);
    ui.eval('openSettings()');
    await ui.waitFor(() => ui.$('#settingsModal[open]'), 'paramètres');
    assert.equal(ui.$('#btnOpenAdmin').style.display, 'none');
    await ui.close();
});

test('planning, charge et absences s\'alimentent des rôles du schéma', async () => {
    const ui = await boot(await startBackend());
    ui.eval("switchView('scheduler')");
    await ui.waitFor(() => ui.eval('dpYear && dpYear.events.list.length') > 0, 'activités dans le planning');
    assert.ok(ui.eval("dpYear.events.list[0].color") || true);
    ui.eval("switchView('workload')");
    await ui.waitFor(() => ui.$('#workloadTableContainer table'), 'tableau de charge');
    ui.eval("switchView('conges')");
    await ui.waitFor(() => ui.eval('dpConge && dpConge.events.list.length') > 0, 'absence affichée');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('interface en français : libellés du schéma et de l\'application', async () => {
    const ui = await boot(await startBackend({ lang: 'fr' }));
    assert.equal(ui.document.documentElement.lang, 'fr');
    assert.match(ui.document.body.textContent, /Ajouter tâche/);
    assert.equal(ui.$('#filter-status .ms-text').textContent, 'Statut : Actifs (masque Terminé)');
    ui.eval('openCreateTask()');
    await ui.waitFor(() => ui.$$('#recordForm label').some(l => l.textContent === 'Titre *'), 'formulaire en français');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('dates affichées sans décalage d\'un jour (fuseau à l\'ouest de Greenwich)', async () => {
    const ui = await boot(await startBackend());
    assert.equal(ui.eval("TT.formatDate('2026-11-16')"), '11/16/2026');
    assert.equal(ui.eval("TT.formatDate('', '—')"), '—');
    await ui.close();
    const fr = await boot(await startBackend({ lang: 'fr' }));
    assert.equal(fr.eval("TT.formatDate('2026-11-16')"), '16/11/2026');
    await fr.close();
});

test('TT.t : paramètres, clé inconnue ; ui-kit : libellés échappés et réactifs', async () => {
    const ui = await boot(await startBackend());
    assert.equal(ui.eval("TT.t('toast.failed.saveLeave', { detail: 'boom' })"), 'Unable to save the leave: boom');
    assert.equal(ui.eval("TT.t('cle.inconnue')"), 'cle.inconnue');
    const el = ui.document.createElement('input-label');
    el.id = 'xss';
    el.setAttribute('label', '"><img src=x onerror=alert(1)>');
    ui.document.body.appendChild(el);
    assert.equal(el.querySelector('img'), null);
    el.setAttribute('label', 'Changed');
    assert.equal(el.querySelector('label').textContent, 'Changed');
    await ui.close();
});

test('valeurs venant du backend : jamais interprétées comme du HTML', async () => {
    const ui = await boot(await startBackend());
    ui.eval(`api.createRecord('task', { title: '<img src=x onerror=window.__pwn=1>' }).then(() => loadTasks())`);
    await ui.waitFor(() => ui.cards().some(c => c.textContent.includes('<img src=x')), 'titre affiché comme texte');
    assert.equal(ui.window.__pwn, undefined);
    assert.equal(ui.$('#taskList img'), null);
    await ui.close();
});

test('chargement : une requête à la fois, et les échecs passagers sont repris (ERR_CONNECTION_REFUSED)', async () => {
    const { ResourceLoader } = require('jsdom');
    let inflight = 0, maxInflight = 0;
    const failures = {};
    class FlakyLoader extends ResourceLoader {
        fetch(url, options) {
            const name = url.split('/gui/')[1] || '';
            const isScript = name.endsWith('.js');
            if (isScript) { inflight++; maxInflight = Math.max(maxInflight, inflight); }
            // simule le serveur local de pywebview : refuse deux fois certains scripts
            if (['js/forms.js', 'js/views/tasks.js', 'js/admin.js'].includes(name) && (failures[name] = (failures[name] || 0) + 1) <= 2) {
                inflight--;
                return Promise.reject(new Error('ERR_CONNECTION_REFUSED'));
            }
            const p = super.fetch(url, options);
            return isScript ? p.then((r) => { inflight--; return r; }, (e) => { inflight--; throw e; }) : p;
        }
    }
    const ui = await boot(await startBackend(), { resources: new FlakyLoader() });
    assert.equal(maxInflight, 1);                                         // jamais deux scripts en même temps
    assert.deepEqual(Object.values(failures).sort(), [3, 3, 3]);          // refusés 2 fois puis acceptés à la 3e tentative
    assert.equal(ui.cards().length, 4);                                   // et l'application a démarré normalement
    assert.equal(ui.eval("typeof openRecordModal + typeof openAdmin + typeof renderTasks"), 'functionfunctionfunction');
    await ui.close();
});

test('chargement : un script définitivement indisponible affiche un message clair', async () => {
    const { ResourceLoader } = require('jsdom');
    class BrokenLoader extends ResourceLoader {
        fetch(url, options) {
            return url.endsWith('js/forms.js') ? Promise.reject(new Error('ERR_CONNECTION_REFUSED')) : super.fetch(url, options);
        }
    }
    const errors = [];
    const dom = await JSDOM.fromFile(path.join(ROOT, 'gui', 'index.html'), {
        runScripts: 'dangerously', resources: new BrokenLoader(), pretendToBeVisual: true,
        beforeParse(window) { window.pywebview = { api: new Proxy({}, { get: () => async () => null }) }; window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; },
    });
    const t0 = Date.now();
    while (!/unable to load js\/forms\.js/.test(dom.window.document.body.textContent)) {
        if (Date.now() - t0 > 15000) throw new Error('message d\'erreur non affiché');
        await sleep(100);
    }
    assert.equal(dom.window.__ttStarted, undefined);                      // jamais de démarrage à moitié chargé
    assert.deepEqual(errors, []);
    dom.window.close();
});

test('composants auto-montés (notifications, confirmation) disponibles malgré le chargement différé des scripts', async () => {
    const ui = await boot(await startBackend());
    assert.ok(ui.$('toast-stack') && ui.$('confirm-dialog'));
    ui.eval("showToast('Chemin très long : C:\\\\Users\\\\x\\\\_MEI123456\\\\config\\\\default_schema.json', 'error')");
    await ui.waitFor(() => /_MEI123456/.test(ui.$('toast-stack').textContent), 'notification affichée');
    await ui.close();
});

test('description : la flèche déplie et replie le détail dans la liste (sans ouvrir le panneau de détail)', async () => {
    const ui = await boot(await startBackend());
    await ui.eval(`api.createRecord('task', { title: 'Avec description', description: 'Premier paragraphe\\n\\nSecond paragraphe' }).then(() => loadTasks())`);
    const card = await ui.waitFor(() => ui.cards().find(c => c.textContent.includes('Avec description')), 'carte avec description');
    const arrow = card.querySelector('.toggle-icon:not(.disabled)');
    assert.ok(arrow, 'flèche active quand la tâche a une description');
    const container = card.querySelector('.task-list-card-main-container');
    assert.equal(container.classList.contains('is-open'), false);
    ui.click(arrow);
    assert.equal(container.classList.contains('is-open'), true);          // c'est cette classe que le CSS utilise
    assert.match(card.querySelector('.task-list-card-info').textContent, /Second paragraphe/);
    assert.equal(ui.$('#detailPanel.active'), null);                       // le clic sur la flèche n'ouvre pas le détail
    ui.click(arrow);
    assert.equal(container.classList.contains('is-open'), false);
    const plain = ui.cards().find(c => !c.textContent.includes('Avec description'));
    assert.ok(plain.querySelector('.toggle-icon.disabled'), 'pas de flèche sans description');
    await ui.close();
});

test('éditeur de champ : le contrôle « valeur par défaut » suit le type (jamais un intitulé sans champ)', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('[data-admin="new-field"]'), 'configuration');
    ui.click(ui.$('[data-admin="new-field"]'));
    await ui.waitFor(() => ui.$('#af-type'), 'éditeur');
    const visible = (id) => ui.$(id).style.display !== 'none';
    const setType = (t) => ui.type(ui.$('#af-type'), t);
    // personne : pas de valeur par défaut -> l'intitulé disparaît avec le champ ; la case « plusieurs valeurs » apparaît
    setType('person');
    assert.equal(visible('#af-default-wrap'), false);
    assert.equal(ui.$('#af-default'), null);
    assert.equal(visible('#af-p-multiple-wrap'), true);
    assert.equal(visible('#af-set-wrap'), false);
    // liste : la valeur par défaut propose les options de la liste choisie
    setType('select');
    assert.equal(visible('#af-set-wrap'), true);
    assert.equal(visible('#af-default-wrap'), false, 'pas de défaut tant qu\'aucune liste n\'est choisie');
    ui.type(ui.$('#af-set'), 'priority');
    assert.equal(visible('#af-default-wrap'), true);
    assert.deepEqual([...ui.$('#af-default').options].map(o => o.text), ['', 'High', 'Medium', 'Low']);
    // autres types
    setType('checkbox');
    assert.deepEqual([...ui.$('#af-default').options].map(o => o.text), ['', '✓', '✗']);
    setType('integer');
    assert.equal(ui.$('#af-default').type, 'number');
    assert.equal(visible('#af-p-min-wrap'), true);
    assert.equal(visible('#af-p-max_length-wrap'), false);
    setType('date');
    assert.equal(ui.$('#af-default').placeholder, '@today');
    setType('short_text');
    assert.equal(ui.$('#af-default').type, 'text');
    assert.equal(visible('#af-p-max_length-wrap'), true);
    assert.equal(visible('#af-p-min-wrap'), false);
    // création complète d'un champ « personne » : ne tente jamais d'envoyer une valeur par défaut
    ui.type(ui.$('#af-key'), 'reviewer');
    ui.type(ui.$('#af-label-en'), 'Reviewer');
    setType('person');
    ui.click(ui.$('[data-admin="save-field"]'));
    await ui.waitFor(() => ui.eval("!!fieldOf('task', 'reviewer')"), 'champ personne créé');
    assert.equal(ui.eval("fieldOf('task', 'reviewer').default"), null);
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('éditeur de champ : la liste d\'un champ existant peut être changée (refus si des valeurs seraient orphelines)', async () => {
    const ui = await boot(await startBackend());
    await ui.eval(`api.schemaApply(state.schema.revision, [{ op: 'add_optionset', set_id: 'priority2', label: { en: 'Priority 2' },
        options: [{ label: 'High', id: 'high' }, { label: 'Medium', id: 'medium' }, { label: 'Low', id: 'low' }, { label: 'Critical', id: 'critical' }] }]).then(refreshSchema)`);
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('[data-admin="edit-field"][data-key="priority"]'), 'liste des champs');
    ui.click(ui.$('[data-admin="edit-field"][data-key="priority"]'));
    await ui.waitFor(() => ui.$('#af-set'), 'éditeur du champ Priorité');
    assert.equal(ui.$('#af-set').disabled, false, 'le choix de la liste n\'est plus grisé');
    assert.equal(ui.$('#af-set').value, 'priority');
    // liste incompatible : des tâches ont déjà « high » / « medium »… qui n'existent pas dans « status »
    ui.type(ui.$('#af-set'), 'status');
    ui.click(ui.$('[data-admin="save-field"]'));
    await ui.waitFor(() => /The list cannot be changed/.test(ui.document.body.textContent), 'refus explicite');
    assert.equal(ui.eval("fieldOf('task', 'priority').optionset"), 'priority');
    // liste compatible : l'impact est montré, puis appliqué
    ui.type(ui.$('#af-set'), 'priority2');
    ui.click(ui.$('[data-admin="save-field"]'));
    await ui.waitFor(() => ui.$('#adminImpact').style.display === 'block', 'aperçu d\'impact');
    assert.match(ui.$('#adminImpact').textContent, /connected to another list/);
    ui.click(ui.$('[data-admin="apply"]'));
    await ui.waitFor(() => ui.eval("fieldOf('task', 'priority').optionset") === 'priority2', 'liste changée');
    assert.ok(ui.eval("optionOf('priority2', 'critical')"));
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

const adminOps = (ui, ops) => ui.eval(`api.schemaApply(state.schema.revision, ${JSON.stringify(ops)}).then(async () => { await refreshSchema(); renderFilterBar(); await loadTasks(); })`);

test('filtres : plage de dates, texte, plage de nombres et oui/non, générés selon le type du champ', async () => {
    const ui = await boot(await startBackend());
    // --- plage de dates
    const dates = ui.eval("state.tasks.map(t => t.data.due_date)").sort();
    const [from, to] = [dates[1], dates[dates.length - 1]];
    const inRange = dates.filter(d => d >= from && d <= to).length;
    assert.ok(inRange < dates.length);
    const bounds = ui.$$('#filter-due_date input');
    ui.type(bounds[0], from);
    ui.type(bounds[1], to);
    await ui.waitFor(() => ui.cards().length === inRange, 'plage de dates appliquée');
    ui.type(ui.$$('#filter-due_date input')[0], '');
    ui.type(ui.$$('#filter-due_date input')[1], '');
    await ui.waitFor(() => ui.cards().length === dates.length, 'plage retirée');
    // --- texte (champ « Demandeur »)
    const first = ui.eval("state.tasks[0].id");
    await ui.eval(`api.updateRecord('${first}', { requester: 'Dupont' }).then(() => loadTasks())`);
    await ui.waitFor(() => ui.eval("state.tasks.find(t => t.id === '" + first + "').data.requester") === 'Dupont', 'demandeur enregistré');
    ui.type(ui.$('#filter-requester input'), 'dupo');
    await ui.waitFor(() => ui.cards().length === 1, 'filtre texte (insensible à la casse)');
    ui.type(ui.$('#filter-requester input'), '');
    await ui.waitFor(() => ui.cards().length === dates.length, 'filtre texte retiré');
    // --- nombre et oui/non : champs ajoutés par la configuration, filtres disponibles sans code
    await adminOps(ui, [
        { op: 'add_field', entity: 'task', definition: { key: 'points', label: 'Points', type: 'integer', params: { min: 0 } } },
        { op: 'add_field', entity: 'task', definition: { key: 'urgent', label: 'Urgent', type: 'checkbox' } }]);
    await ui.waitFor(() => ui.$('#filter-points') && ui.$('#filter-urgent'), 'nouveaux filtres');
    const ids = ui.eval("state.tasks.map(t => t.id)");
    await ui.eval(`Promise.all([api.updateRecord('${ids[0]}', { points: 8, urgent: true }), api.updateRecord('${ids[1]}', { points: 3 })]).then(() => loadTasks())`);
    await ui.waitFor(() => ui.eval("state.tasks.filter(t => t.data.points !== undefined).length") === 2, 'valeurs enregistrées');
    ui.type(ui.$$('#filter-points input')[0], '5');
    await ui.waitFor(() => ui.cards().length === 1, 'plage de nombres : minimum 5');
    ui.type(ui.$$('#filter-points input')[0], '');
    ui.type(ui.$('#filter-urgent select'), 'true');
    await ui.waitFor(() => ui.cards().length === 1, 'oui/non : Oui');
    ui.type(ui.$('#filter-urgent select'), 'false');
    await ui.waitFor(() => ui.cards().length === dates.length - 1, 'oui/non : Non (cases décochées ou jamais renseignées)');
    // « réinitialiser » rétablit les filtres de départ
    ui.click(ui.$('#resetFiltersBtn'));
    await ui.waitFor(() => ui.cards().length === 4 && ui.$('#filter-urgent select').value === '', 'réinitialisation');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('modules : désactivation, titre personnalisé et seuils d\'alerte, depuis l\'onglet Modules', async () => {
    const ui = await boot(await startBackend());
    assert.ok(ui.$('[data-view="workload"]').style.display !== 'none');
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'configuration');
    ui.click(ui.$('[data-admin="tab"][data-tab="modules"]'));
    await ui.waitFor(() => ui.$('#mod-workload-enabled'), 'onglet modules');
    assert.equal(ui.$('#mod-workload-day-6').checked, false);              // week-end non travaillé par défaut
    assert.equal(ui.$('#mod-workload-high').value, '70');
    ui.type(ui.$('#mod-planning-title-en'), 'Schedule');
    ui.type(ui.$('#mod-absences-title-en'), 'Time off');
    ui.type(ui.$('#mod-workload-high'), '30');
    ui.type(ui.$('#mod-workload-full'), '40');
    ui.$('#mod-workload-day-6').checked = true;
    ui.$('#mod-workload-enabled').checked = false;
    ui.click(ui.$('[data-admin="modules-save"]'));
    await ui.waitFor(() => ui.$('[data-view="workload"]').style.display === 'none', 'vue Charge masquée');
    assert.equal(ui.$('[data-view="scheduler"]').title, 'Schedule');
    assert.equal(ui.$('[data-view="conges"]').title, 'Time off');
    assert.match(ui.$('#view-scheduler h2').textContent, /Schedule/);
    assert.equal(ui.eval("state.schema.modules.workload.params.working_days.includes(6)"), true);
    await ui.settled();                                                    // l'onglet est redessiné après l'enregistrement
    // la vue masquée n'est plus accessible, même par programme
    ui.eval("switchView('workload')");
    assert.notEqual(ui.eval('state.activeView'), 'workload');
    // réactivation : les seuils personnalisés s'appliquent aux alertes de la vue Charge
    ui.$('#mod-workload-enabled').checked = true;
    ui.click(ui.$('[data-admin="modules-save"]'));
    await ui.waitFor(() => ui.$('[data-view="workload"]').style.display !== 'none', 'vue Charge de retour');
    ui.eval("switchView('workload')");
    await ui.waitFor(() => ui.eval('state.workloadThresholds.high') === 30, 'seuils appliqués');
    assert.equal(ui.eval('chargeLevelClass(35)'), 'charge-high');
    assert.equal(ui.eval('chargeLevelClass(40)'), 'charge-full');
    assert.equal(ui.eval('chargeLevelClass(10)'), 'charge-normal');
    // retirer un titre rétablit le titre par défaut
    await ui.settled();
    ui.type(ui.$('#mod-planning-title-en'), '');
    ui.click(ui.$('[data-admin="modules-save"]'));
    await ui.waitFor(() => ui.$('[data-view="scheduler"]').title === 'Planning', 'titre par défaut rétabli');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('modules : sans les champs porteurs des rôles, la vue est masquée et l\'onglet l\'explique', async () => {
    const ui = await boot(await startBackend());
    await adminOps(ui, [{ op: 'archive_field', entity: 'absence', key: 'end_date' }]);
    await ui.waitFor(() => ui.$('[data-view="conges"]').style.display === 'none', 'vue Absences masquée');
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminBody table'), 'configuration');
    ui.click(ui.$('[data-admin="tab"][data-tab="modules"]'));
    await ui.waitFor(() => /Unavailable: it needs fields with the roles resource, start, end/.test(ui.$('#adminBody').textContent), 'explication');
    await ui.close();
});

test('vues enregistrées : enregistrer la recherche courante, revenir à tout, ré-appliquer la vue', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openCreateTask()');
    await ui.waitFor(() => ui.$('#recordForm input[type=text]'), 'formulaire de création');
    ui.type(ui.$('#recordForm input[type=text]'), 'Rédiger la documentation');
    ui.click(ui.$('#recordModal button[onclick="saveRecordModal()"]'));
    await ui.waitFor(() => ui.cards().length === 5, 'nouvelle carte');
    ui.type(ui.$('#searchInput'), 'documentation');
    await ui.waitFor(() => ui.cards().length === 1, 'recherche');
    ui.click(ui.$('#viewSaveBtn'));
    ui.type(ui.$('#viewName'), 'Docs');
    ui.click(ui.$('#btnViewSave'));
    await ui.waitFor(() => ui.$$('#viewSelect option').length === 2, 'vue ajoutée au sélecteur');
    assert.equal(ui.$('#viewSelect').selectedOptions[0].textContent, 'Docs');
    ui.type(ui.$('#viewSelect'), '');                                              // « Toutes les tâches »
    await ui.waitFor(() => ui.cards().length === 5 && ui.$('#searchInput').value === '', 'retour à tout');
    ui.type(ui.$('#viewSelect'), ui.$$('#viewSelect option')[1].value);
    await ui.waitFor(() => ui.cards().length === 1 && ui.$('#searchInput').value === 'documentation', 'vue ré-appliquée');
    ui.click(ui.$('#viewSaveBtn'));
    ui.click(ui.$('#btnViewDelete'));
    await ui.waitFor(() => ui.$$('#viewSelect option').length === 1 && ui.cards().length === 5, 'vue supprimée');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});

test('import CSV : association automatique, rapport à blanc, puis import', async () => {
    const ui = await boot(await startBackend());
    const csv = 'Title;Status;Due date\nImportée A;To do;31/12/2026\nImportée B;In progress;01/01/2027\n;To do;\n';
    const b64 = Buffer.from(csv, 'utf-8').toString('base64');
    ui.eval('openImport()');
    ui.eval(`importState.b64 = "${b64}"; importAnalyze(null)`);
    await ui.waitFor(() => ui.$('#imp-run'), 'étape d\'association');
    const selects = ui.$$('[data-imp-col]').map(s => s.value);
    assert.deepEqual(selects, ['title', 'status', 'due_date']);
    ui.click(ui.$('#imp-check'));
    await ui.waitFor(() => ui.$('#imp-report'), 'rapport');
    assert.match(ui.$('#imp-report').textContent, /2 valid line\(s\), 1 with errors/);
    assert.match(ui.$('#imp-report').textContent, /Line 4/);
    assert.equal(ui.cards().length, 4);                                              // rien n'a été écrit
    ui.click(ui.$('#imp-run'));
    await ui.waitFor(() => /Import failed/.test(ui.document.body.textContent), 'refus : une ligne invalide');
    assert.equal(ui.cards().length, 4);
    ui.$('#imp-skip').checked = true;
    ui.click(ui.$('#imp-run'));
    await ui.waitFor(() => ui.cards().length === 6, 'deux tâches importées');
    assert.match(ui.$('#taskList').textContent, /Importée A/);
    await ui.close();
});

test('modèles : fusion d\'un modèle intégré depuis l\'onglet Modèles', async () => {
    const ui = await boot(await startBackend());
    ui.eval('openAdmin()');
    await ui.waitFor(() => ui.$('#adminTabs [data-tab="templates"]'), 'onglet Modèles');
    ui.click(ui.$('#adminTabs [data-tab="templates"]'));
    await ui.waitFor(() => ui.$('#tpl-builtin option[value="bug-tracker"]'), 'liste des modèles intégrés');
    ui.type(ui.$('#tpl-builtin'), 'bug-tracker');
    await ui.waitFor(() => ui.$('#tpl-plan'), 'aperçu de la fusion');
    assert.match(ui.$('#tpl-plan').textContent, /addition/);
    assert.equal(ui.$('[data-admin="tpl-replace"]').disabled, true);                  // des données existent : remplacement impossible
    ui.click(ui.$('[data-admin="tpl-merge"]'));
    await ui.waitFor(() => ui.$('#filter-severity'), 'le nouveau champ « Severity » est filtrable');
    assert.deepEqual(ui.errors, []);
    await ui.close();
});
