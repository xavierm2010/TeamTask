# Adding or improving a language

TeamTask's interface **and** the error messages of the backend use the same files:
`locales/<code>.json` (one flat JSON object per language, dotted keys).

## Add a language

1. Copy `locales/en.json` to `locales/<code>.json` (e.g. `de.json`, `pt-BR.json`).
2. Translate the values. Keep the `{placeholders}` exactly as they are.
3. Set the two metadata keys:
   - `"_meta.name"`: the name shown in the language selector (in that language, e.g. `"Deutsch"`);
   - `"_meta.daypilot"`: the DayPilot locale used for month and day names in the planning
     (e.g. `"de-de"`; built-in ones include `en-us`, `fr-fr`, `de-de`, `es-es`, `it-it`, `pt-br`, `nl-nl`…).
4. Run `python -m pytest tests/test_i18n.py`: it checks that your file has exactly the keys of
   `en.json` and the same placeholders.
5. Start TeamTask: the language appears in **Settings → Language**. No code change is needed.

A missing key falls back to English, so a partial translation never breaks the interface.

## Plurals

A message can have `key_one` and `key_other` variants; the code passes `count` and the right one is picked
(`fr` treats 0 and 1 as singular, like the Intl rules used by the interface).

## Language selection order

`TEAMTASK_LANG` environment variable → language chosen in the settings (stored per workstation) →
operating-system language → English.

## For developers

- In JavaScript: `TT.t('some.key', { name: value })`; in HTML: `data-i18n="key"`,
  `data-i18n-title="key"`, `data-i18n-placeholder="key"`, `data-i18n-label="key"`.
- In Python: raise `BusinessRuleError("err.someCode", param=value)`; the text is translated when displayed.
- `tests/test_frontend_i18n.py` fails if the interface uses a key that does not exist, or if a hard-coded
  French string is left in the scripts or the HTML.
