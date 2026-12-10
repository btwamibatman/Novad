# Ночной отчёт (Novad)

- **Старт:** 2026-12-10 04:58:31 +05:00
- **Конец:** 2026-12-10 05:06:25 +05:00
- **Ветка:** `night/gemini-1` (от `eval/case-extraction`)
- **Число коммитов:** 6 (5 по задачам + финальный коммит с отчётом)
  - `38634ba` `docs(eval): add case extraction evaluation report`
  - `1472e0a` `feat(review): add deadline, table total, and party BIN/IIN conflict checks`
  - `f119e82` `docs: rewrite project_overview for Novad and document library/cases/review endpoints`
  - `fa5ccad` `feat(library): cap per-document chunks in library retrieval for source diversity`
  - `3645a4f` `fix(storage): handle Windows NTFS delete-pending PermissionError in remove_stored_file`

## Задачи

1. **`eval/REPORT.md` — сделано**
   - Файл: `eval/REPORT.md` (69 строк)
   - Коммит: `38634ba`
   - Все метрики и разбор ошибок получены командами `eval.run_eval compare` и `eval.analyze` для `baseline` и `normalize`.

2. **Новые проверки в `contract_review.py` — сделано**
   - Файлы: `app/services/documents/contract_review.py`, `app/schemas/contract_review.py`, `tests/documents/test_contract_review.py`, `frontend/src/i18n/en.json`, `frontend/src/i18n/ru.json`
   - Коммит: `1472e0a`
   - Реализованы и покрыты тестами:
     - `deadline_before_contract` (`medium`) — через `dates_in` из `term_values.py`;
     - `table_total_mismatch` (`medium`) — консервативный разбор pipe-таблиц со строкой «Итого/Всего/Барлығы»;
     - `party_identifier_conflict` (`high`) — разные валидные ИИН/БИН у одной стороны в документе.
   - Тест `test_no_high_severity_false_alarms_on_the_golden_set` проходит.

3. **Документация (бэклог п. 9) — сделано**
   - Файлы: `docs/project_overview.md`, `docs/api_endpoints.md`
   - Коммит: `f119e82`
   - Переписан `docs/project_overview.md` под Novad; в `docs/api_endpoints.md` добавлены маршруты `/api/library/*`, `/api/cases/*` и `GET /api/documents/{id}/review`.

4. **Разнообразие документов в поиске библиотеки (бэклог п. 8) — сделано**
   - Файлы: `app/services/documents/library.py`, `app/services/documents/retrieval.py`, `app/api/routes/library.py`, `tests/api/test_library.py`
   - Коммит: `fa5ccad`
   - Введён лимит `LIBRARY_MAX_PER_DOCUMENT = 3` на документ в первом проходе отбора (пока есть релевантные фрагменты других документов), с добором из оставшихся при нехватке до `top_k = 8`. Добавлен API-тест в `tests/api/test_library.py`.

5. **Нестабильный тест `test_concurrent_remove_stored_file_is_idempotent_under_race` — сделано**
   - Файл: `app/services/file_storage.py`
   - Коммит: `3645a4f`
   - Причина воспроизведена на 9-й итерации из 200: на Windows NTFS параллельный `unlink()` в микросекундном окне `STATUS_DELETE_PENDING` бросает `PermissionError: [WinError 5]` (который `missing_ok=True` не ловит).
   - Исправлено: при `PermissionError` краткое ожидание исчезновения файла (до 25 мс), затем повторная попытка только если файл реально остался. Проверка: 200/200 итераций в стресс-тесте и 5/5 в `tests/security/test_audit.py`.

## Результаты проверок (после последнего изменения кода)
- **Бэкенд (`pytest -q`):** `332 passed` (включая 4 новых теста).
- **Фронтенд (`npm test`):** `14 passed` файлов, `84 passed` тестов.
- **Сборка фронтенда (`npm run build`):** OK (`vue-tsc` + `vite build`, `built in 2.96s`).
- **Python compileall (`compileall -q app eval`):** OK.
- **Eval replay (`eval/cassettes/baseline.jsonl`):** OK, `F1 reliable overall = 0.73` (временные `eval/runs/check.*` удалены).

## Проблемы, упёршиеся в стоп-правило, и вопросы владельцу
- Стоп-правило ни по одной задаче не срабатывало; спорных архитектурных вопросов не возникло.

## Что делать дальше
1. Просмотреть коммиты в `night/gemini-1` (`git log -p eval/case-extraction..HEAD`) и при необходимости влить в `eval/case-extraction` / `main`.
2. Открыть UI в браузере и визуально проверить новые строки и бейджи в `ContractCheckPanel.vue` (живой браузер в этом прогоне не запускался).
3. Когда будет выбрана новая LLM-модель, доработать промпт/JSON-схему/chunking в `case_facts.py` и замерить `record`-прогоном против `eval/REPORT.md` (цель — снизить `reliable but wrong` с ~0.30).
4. Собрать 10–20 реальных обезличенных документов в `eval/golden/` для проверки качества на несинтетических данных.

---

# Ночь 2 (Novad)

- **Старт:** 2026-12-10 05:25:45 +05:00
- **Конец:** 2026-12-10 06:19:53 +05:00
- **Дедлайн:** 08:55
- **Ветка:** `night/gemini-2` (от `night/gemini-1`)
- **Число коммитов:** 33 (7 по задачам очереди + 14 кругов укрепления + отчёты)
  - `c8bede4` `feat(eval): add deterministic contract review golden set and evaluation harness`
  - `8ed594a` `feat(cases): add deterministic cross-document case review endpoint and UI`
  - `aeea25e` `feat(cases): add HTML and Markdown case report export with XSS escaping`
  - `b1c3b80` `feat(cases): add deadlines calendar endpoint and CasesView block`
  - `f2d548d` `feat(ui): pass recent conversation history in Library and Cases ask requests`
  - `38c7a5e` `feat(ui): warn before downloading pseudonymization key`
  - `5b122e6` `test(security): add comprehensive ownership audit across library, cases, and documents routes`
  - `0c4ca3c` `fix(review): handle post-parenthesis tiyn/kopeck amounts and add hard clean traps`
  - `da44328` `docs: finalize NIGHT_REPORT for night/gemini-2`
  - `4804ffe` `fix(review): harden penalty, table date, excluded VAT, and deadline clause parsing`
  - `a67fdf6` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 2`
  - `6eb1a88` `fix(review): ignore clause numbers, relative deadlines, VAT subtotals, and bank names`
  - `a26d0e9` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 3`
  - `dedc8b4` `fix(review): harden table headers, IP party boundaries, clause-start numbers, and kk tiyn`
  - `fc06666` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 4`
  - `6e4386c` `fix(review): exclude penalty cap percents, discount rows, bez ucheta NDS, and classification codes`
  - `939d67c` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 5`
  - `b7a3acc` `fix(review): exclude technical standards, past rendered-service deadlines, and seller/lessor party cues`
  - `773b685` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 6`
  - `8daae0a` `fix(review): exclude chained clause numbers, versions, ne dolzhna prevyshat caps, and consignee cues`
  - `97d13e2` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 7`
  - `395d22a` `fix(review): handle currency inside parens with tiyn, nospace/range clauses, percent table cols, and director IIN`
  - `9752593` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 8`
  - `aed5baf` `fix(review): handle subclause pp/chapters, penalty caps ne svyshe/aspaidy, and accountant IIN`
  - `79a0c11` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 9`
  - `8409dd8` `fix(review): handle preamble director IIN, dotless clause starts, accounting codes, and USD/EUR cents`
  - `98142fb` `fix(review): skip separatorless table headers with year and recognize kk molsherinen penalty caps`
  - `23d6ca0` `docs: update NIGHT_REPORT for night/gemini-2 hardening rounds 10-11`
  - `6b2ab4a` `fix(review): handle word-form cents, VAT year/percent, and billing period deadlines`
  - `59571c3` `docs: update NIGHT_REPORT for night/gemini-2 hardening round 12`
  - `cb490e4` `fix(review): handle kk billing periods, KZT/RUB codes, and preamble party roles`
  - `59b0ac0` `fix(review): skip VAT year ranges and recognize kk aspauga tiis penalty caps`
- **Исходные тесты:** бэкенд 332, фронтенд 84.
- **Итоговые тесты:** бэкенд 395, фронтенд 90.

## Задачи (Ночь 2)

1. **Eval для проверки договора (`eval/review_golden/`, `eval/review_eval.py`) — сделано**
   - Файлы: `eval/review_eval.py`, `eval/review_golden/*` (28 документов `ru`/`kk`: 22 положительных + 6 ловушек), `eval/REVIEW_REPORT.md`, `tests/evaluation/test_review_eval.py`
   - Результат: `python -m eval.review_eval` → `Precision = 1.000`, `Recall = 1.000`, `F1 = 1.000` по всем 11 кодам (`TP=22, FP=0, FN=0`).
   - Самопроверка: тест на пустой ввод, OCR-мусор и большой ввод (~70 КБ) проходит без падений.

2. **Проверка дела целиком `GET /api/cases/{id}/review` — сделано**
   - Файлы: `app/services/documents/case_review.py`, `app/api/routes/cases.py`, `app/schemas/case.py`, `app/services/documents/contract_review.py` (уточнён паттерн `шот\w*` для казахского языка), `tests/api/test_case_review.py`, `frontend/src/api/cases.ts`, `frontend/src/types/document.ts`, `frontend/src/views/CasesView.vue`, `frontend/src/i18n/{en,ru}.json`, `frontend/src/__tests__/cases-review.spec.ts`
   - Реализованы 4 детерминированные сверки (без ИИ): `invoice_exceeds_contract`, `unknown_party_in_secondary`, `contract_number_mismatch`, `contract_date_mismatch`, каждая с цитатами и именами обоих документов.
   - Тесты: проверка владения (чужой пользователь → 404), чистый/пустой кейс, самопроверка на kk-тексте и OCR-мусоре (`pytest`: 13 passed), Vitest (`cases-review.spec.ts`: 2 passed) + `npm run build` OK.

3. **Экспорт отчёта по делу `GET /api/cases/{id}/report?format=md|html` — сделано**
   - Файлы: `app/services/documents/case_report.py`, `app/api/routes/cases.py`, `tests/api/test_case_report.py`, `frontend/src/api/cases.ts`, `frontend/src/views/CasesView.vue`, `frontend/src/i18n/{en,ru}.json`, `frontend/src/__tests__/cases-review.spec.ts`
   - Экспорт включает стороны, сверку документов (задача 2), противоречия, таймлайн и цитаты со страницами; HTML экранирует все пользовательские данные через `html.escape(..., quote=True)`.
   - Тесты: проверка `<script>`-экранирования в тексте документа/названии дела/цитате, владение (404), пустой кейс, неверный формат (422) (`pytest`: 2 passed), Vitest + `npm run build` OK.

4. **Календарь сроков `GET /api/cases/deadlines` — сделано**
   - Файлы: `app/api/routes/cases.py` (маршрут зарегистрирован до `/{case_id}`, инжектируемый `get_today_date`), `app/services/documents/case_analysis.py` (`build_deadlines`), `app/schemas/case.py` (`CaseDeadline`), `tests/api/test_case_deadlines.py`, `frontend/src/api/cases.ts`, `frontend/src/types/document.ts`, `frontend/src/views/CasesView.vue`, `frontend/src/i18n/{en,ru}.json`, `frontend/src/__tests__/cases-review.spec.ts`
   - Возвращает отсортированные надёжные `due_date`/`delivery_date` по всем делам пользователя со статусом `overdue` / `soon` (≤7 дней) / `later`.
   - Тесты: инъекция даты, фильтрация ненадёжных и некорректных дат (самопроверка), изоляция пользователей (`other_client` → `[]`), Vitest (3 passed) + `npm run build` OK.

5. **История чата в UI (`LibraryView.vue`, `CasesView.vue`) — сделано**
   - Файлы: `frontend/src/api/cases.ts`, `frontend/src/views/LibraryView.vue`, `frontend/src/views/CasesView.vue`, `frontend/src/__tests__/chat-history.spec.ts`
   - Передача последних 10 сообщений (`slice(-10)`, в пределах лимита бэкенда `max_length=12`) в `POST /api/library/ask` и `POST /api/cases/{id}/ask`, со сбросом истории при переключении дела.
   - Тесты: Vitest (`chat-history.spec.ts`: 2 passed, `library-api.spec.ts`: 4 passed) + `npm run build` OK.

6. **Предупреждение при скачивании ключа псевдонимизации — сделано**
   - Файлы: `frontend/src/views/LibraryView.vue`, `frontend/src/i18n/{en,ru}.json`, `frontend/src/__tests__/pseudo-key-warning.spec.ts`
   - Перед скачиванием ключа отображается явное предупреждение (`role="alert"`) о том, что ключ раскрывает все скрытые персональные данные и его нужно хранить отдельно; скачивание начинается только после подтверждения.
   - Тесты: Vitest (`pseudo-key-warning.spec.ts`: 1 passed) + `npm run build` OK.

7. **Аудит владения (`library.py`, `cases.py`, `documents.py`) — сделано**
   - Файл: `tests/api/test_ownership_audit.py`
   - Проверены все маршруты `documents.py` (10 маршрутов, включая `review`), `library.py` (`ask`, `pseudonymize`), `cases.py` (11 маршрутов, включая `deadlines`, `review`, `report`).
   - Результат: все ресурсные маршруты возвращают `404` для чужого пользователя и `401` для анонима; списочные маршруты (`/documents`, `/cases`, `/cases/deadlines`) возвращают `[]`; `POST /api/library/ask` с чужими `document_ids` возвращает `400` без утечки данных. Дыр владения не обнаружено.

8. **Укрепление (круг 1) — сделано**
   - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{07..10}*`
   - Проверены все 24 документа из `eval/golden/` (ложных срабатываний нет).
   - Добавлены 4 сложных документа-ловушки (`clean_07`–`clean_10`: таблица без итога, сумма с копейками/тиынами после скобок, kk OCR-шум, таблица с текстовым последним столбцом).
   - Обнаружено и исправлено ложное срабатывание `amount_words_mismatch` для формата `1 250 000,50 (один миллион двести пятьдесят тысяч) тенге 50 тиын` (учёт дробной части `тиын`/`тійін`/`коп` после скобок). `eval.review_eval` на 32 документах: `Prec=1.000, Rec=1.000`.

9. **Укрепление (круг 2) — сделано**
   - Коммит: `4804ffe`
   - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{11..14}*`, `tests/documents/test_contract_review.py`
   - Добавлены 4 сложных документа-ловушки (`clean_11`–`clean_14`: неустойка с предшествующим процентом НДС/предоплаты, таблица с датами в последнем столбце, kk-счёт с суммой «ҚҚС-сыз» + 12%, относительный срок с запятой и ссылкой на прошлую дату).
   - Исправлены 4 потенциальных ложных срабатывания в `contract_review.py`: выбор ближайшего к `_PER_DAY` процента в `check_penalties`; пропуск ячеек с датами `_NUMERIC_DATE` в `check_table_totals`; учёт `12%` сверх суммы при явном указании `без НДС`/`ҚҚС-сыз` в `check_vat`; ограничение контекста срока по запятой в `check_deadlines_before_contract`.
   - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py`. `eval.review_eval` на 36 документах: `TP=22, FP=0, FN=0`, `Prec=1.000, Rec=1.000, F1=1.000`.

10. **Укрепление (круг 3) — сделано**
    - Коммит: `6eb1a88`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{15..18}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_15`–`clean_18`: номера пунктов вида `п. 1.2.15` / `пп. 12.15.20` / `тармақ 3.1.05`, относительные сроки без запятой и kk-ссылка на прошлый договор перед `дейін`, таблица со строкой `В том числе НДС 12%` перед `Итого`, название банка после `ИИК ... в АО «...»` перед ИП с ИИН).
    - Исправлены 4 ложных срабатывания в `contract_review.py`: пропуск дат после префикса пункта/статьи `_CLAUSE_PREFIX` в `check_dates`; пропуск относительных длительностей (`не позднее 5 рабочих дней...`, `күн ішінде`) и выбор ближайшей к `дейін`/`кешіктірмей` даты в `check_deadlines_before_contract`; пропуск таблиц с промежуточной строкой НДС/подытога `_TABLE_SUBTOTAL_OR_VAT` в `check_table_totals`; пропуск банковского контекста `_BANK_CONTEXT` в `check_party_identifier_conflict`.
    - Добавлены 5 unit-тестов в `tests/documents/test_contract_review.py` (включая самопроверку на пустой ввод и OCR-мусор). `eval.review_eval` на 40 документах: `TP=22, FP=0, FN=0`, `Precision=1.000, Recall=1.000, F1=1.000`.

11. **Укрепление (круг 4) — сделано**
    - Коммит: `dedc8b4`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{19..22}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_19`–`clean_22`: заголовок таблицы с годом `Сумма (2026)` и разделителем `| --- |`, юрлицо перед `ИП «...»` с ИИН, номера пунктов в начале строки без префикса `12.03.25.` / `10.15.20.`, сумма с копейками/тиынами после запятой и сокращением `тг.` / `тн.` на казахском).
    - До/после на 44 документах `eval.review_eval`: до правок `TP=22, FP=10, FN=0` (`Prec=0.688, Rec=1.000, F1=0.815`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 4 потенциальных ложных срабатывания в `contract_review.py`: безусловный пропуск строки заголовка таблицы при наличии строки-разделителя `| --- |` в `check_table_totals`; добавление `ИП|ЖК|КХ|ШҚ` в `_PARTY_NAME` и обрезка окна по `_OTHER_PARTY_CUE` в `check_party_identifier_conflict`; пропуск 2-значных номеров пунктов в начале строки перед `. ` в `check_dates`; учёт запятой и сокращений `тг.`/`тн.` после скобок в `check_amount_words`.
    - Добавлены 5 unit-тестов в `tests/documents/test_contract_review.py` (включая самопроверку на ~50 КБ kk+OCR-шума).

12. **Укрепление (круг 5) — сделано**
    - Коммит: `6e4386c`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{23..26}*`, `tests/documents/test_contract_review.py`
    - На `eval/golden/` (`c1_contract_ru_long.txt`, `i1_contract_ru.txt`) выявлено ложное срабатывание `high_daily_penalty`: процент ограничения (`но не более 10%`) оказывался ближе к `за каждый день просрочки`, чем сама ставка (`0,15%` / `0.1%`).
    - Добавлены 4 сложных документа-ловушки (`clean_23`–`clean_26`: процент ограничения неустойки ближе к ставке `за каждый день` / `күн үшін` и `аспайтын`, строка скидки `-20 000` в таблице, формулировка `без учета НДС`, коды классификаторов `ТН ВЭД` / `ОКЭД` / `КПВЭД`).
    - До/после на 48 документах `eval.review_eval`: до правок `TP=22, FP=6, FN=0` (`Prec=0.786, Rec=1.000, F1=0.880`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 4 потенциальных ложных срабатывания в `contract_review.py`: исключение процентов ограничения (`_CAP_PERCENT_BEFORE` / `_CAP_PERCENT_AFTER`) при выборе суточной ставки в `check_penalties`; пропуск строк скидок/авансов и отрицательных значений в `check_table_totals`; учёт `без учета НДС` в `_VAT_EXCLUDED_HINT`; пропуск классификационных кодов (`ТН ВЭД`, `ОКЭД`, `КПВЭД`) в `_CLAUSE_PREFIX`.
    - Добавлены 5 unit-тестов в `tests/documents/test_contract_review.py` (включая самопроверку на смешанном OCR-шуме).

13. **Укрепление (круг 6) — сделано**
    - Коммит: `b7a3acc`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{27..30}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_27`–`clean_30`: стандарты `ГОСТ` / `ГОСТ Р` / `СНиП` / `СанПиН` / `СТ РК` / `ТУ` / `ISO`, формулировки прошедших услуг/поставок `оказанные до` / `поставленные до` / `дейін көрсетілген`, роли сторон `Продавец:` / `Арендодатель:` перед ИИН физлица после юрлица, смешанный kk+OCR-шум с дробными тиынами `тн.`, `ҚҚС-сыз` и строкой скидки `Жеңілдік`).
    - До/после на 52 документах `eval.review_eval`: до правок `TP=22, FP=10, FN=0` (`Prec=0.688, Rec=1.000, F1=0.815`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 3 ложных срабатывания в `contract_review.py`: добавлены префиксы техстандартов в `_CLAUSE_PREFIX` (`check_dates`); исключены причастия прошедшего времени `_PAST_PARTICIPLE_RU` / `_PAST_PARTICIPLE_KK` в `check_deadlines_before_contract`; расширен `_OTHER_PARTY_CUE` ролями `Поставщик`, `Продавец`, `Арендодатель` и казахскими аналогами в `check_party_identifier_conflict`.
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая самопроверку на пустой ввод и kk+OCR-шум).

14. **Укрепление (круг 7) — сделано**
    - Коммит: `8daae0a`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{31..34}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_31`–`clean_34`: цепочки номеров пунктов `пп. 3.1.12, 3.1.15, 3.1.35` / `тармақтары 2.1.14, 2.1.25` и версии/приложения `версия 2.14.35`, `ред. 1.12.25`, `прил. 1.2.15`; ограничение неустойки `не должна превышать 10%` / `не должен превышать 10%`; грузополучатель/получатель `Грузополучатель:` / `Алушы:` с ИИН/ЖСН после юрлица; смешанный ru/kk текст с копейками/тиынами, таблицей без итога и `без учета НДС`).
    - До/после на 56 документах `eval.review_eval`: до правок `TP=22, FP=10, FN=0` (`Prec=0.688, Rec=1.000, F1=0.815`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 3 ложных срабатывания в `contract_review.py`: добавлены `_CHAINED_CLAUSE_PREFIX` и префиксы версий/приложений/таблиц в `_CLAUSE_KEYWORDS` (`check_dates`); добавлено `не долж(на|ен|но|ны) превышать` в `_CAP` и `_CAP_PERCENT_BEFORE` (`check_penalties`); расширен `_OTHER_PARTY_CUE` ролями грузополучателя/плательщика/гаранта (`Грузоотправитель`, `Грузополучатель`, `Плательщик`, `Гарант`, `Поручитель`, `Получатель`, `Алушы`, `Жіберуші`, `Төлеуші`) в `check_party_identifier_conflict`.
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения срабатывания на реальном списке дат `01.02.25, 15.03.25` и самопроверку на пустой ввод и большой OCR-шум).

15. **Укрепление (круг 8) — сделано**
    - Коммит: `395d22a`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{35..38}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_35`–`clean_38`: валюта внутри скобок с тиынами после скобок `1 250 000,50 (один миллион двести пятьдесят тысяч тенге) 50 тиын` / `теңге ... 75 тиын`; цепочки пунктов без пробела и с дефисом/тире `пп.3.1.12, 3.1.15`, `пп. 3.1.18 - 3.1.35`, `п. 2.1.14–2.1.25`; таблица с процентным последним столбцом `12%`; ИИН директора `Директор: ... ИИН ...` в реквизитах юрлица перед его БИН).
    - До/после на 60 документах `eval.review_eval`: до правок `TP=22, FP=8, FN=0` (`Prec=0.733, Rec=1.000, F1=0.846`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 4 ложных срабатывания в `contract_review.py`: учёт валюты в конце скобок перед `тиын`/`тійін`/`тн.`/`коп` в `check_amount_words`; допуск `\s*` и разделителей `[-–—]` в `_CHAINED_CLAUSE_PREFIX` (`check_dates`); пропуск ячеек с `%` в `check_table_totals`; добавление подпиcантов (`Директор`, `Генеральный директор`, `Руководитель`, `Представитель`, `Подписант`, `Басшы`, `Басшысы`, `Директоры`, `Өкіл`, `Өкілі`) в `_OTHER_PARTY_CUE` (`check_party_identifier_conflict`).
    - Добавлены 5 unit-тестов в `tests/documents/test_contract_review.py` (включая проверку сохранения срабатываний и самопроверку на пустой ввод и большой OCR-шум).

16. **Укрепление (круг 9) — сделано**
    - Коммит: `aed5baf`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{39..42}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_39`–`clean_42`: подпункты/главы/абзацы `п.п. 1.2.15`, `ст.ст. 12.15.20`, `гл. 3.1.25`, `абз. 2.4.15`, `ч. 1.2.18`, `разд. 4.1.20`; ограничения неустойки `но не свыше 10%`, `не превышающей 5%`, `ограничивается 15%`, `10%-дан аспайды`, `5%-дан көп емес`; ИИН/ЖСН бухгалтера `Главный бухгалтер:` / `Бухгалтер:` / `Бас бухгалтер:` / `Есепші:` в реквизитах юрлица перед его БИН; смешанный ru/kk OCR-текст с копейками/тиынами, таблицей без итога и `без учета НДС`).
    - До/после на 64 документах `eval.review_eval`: до правок `TP=22, FP=13, FN=0` (`Prec=0.629, Rec=1.000, F1=0.772`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 3 ложных срабатывания в `contract_review.py`: добавлены `п.п.`, `ст.ст.`, `гл.`, `абз.`, `ч.`, `разд.` в `_CLAUSE_KEYWORDS` (`check_dates`); расширены `_CAP`, `_CAP_PERCENT_BEFORE`, `_CAP_PERCENT_AFTER` формулировками `не свыше`, `не выше`, `не превыша...`, `ограничивается`, `максимум`, `в пределах`, `аспайды`, `көп емес`, `шектеледі` (`check_penalties`); добавлены роли бухгалтера и контактного лица (`Главный бухгалтер`, `Гл. бухгалтер`, `Бухгалтер`, `Бас бухгалтер`, `Есепші`, `Контактное лицо`, `Байланыс тұлғасы`) в `_OTHER_PARTY_CUE` (`check_party_identifier_conflict`).
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения срабатываний и самопроверку на пустой ввод и большой kk+OCR-шум).

17. **Укрепление (круг 10) — сделано**
    - Коммит: `8409dd8`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{43..46}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_43`–`clean_46`: ИИН директора в преамбуле без двоеточия `в лице директора Петрова П.П. (ИИН ...)`, пункты в начале строки без завершающей точки `12.03.25 Стороны...` и бухгалтерские/позиционные коды `счет 10.10.01`, `субсчет 12.10.05`, `поз. 1.2.15`, `арт. 12.05.25`, суммы в USD/евро с центами и формат `50/100` после скобок, смешанный ru/kk текст).
    - До/после на 68 документах `eval.review_eval`: до правок `TP=22, FP=15, FN=0` (`Prec=0.595, Rec=1.000, F1=0.746`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 4 ложных срабатывания в `contract_review.py`: добавлены `\bв\s+лице\b` и подписанты без двоеточия в `_OTHER_PARTY_CUE` (`check_party_identifier_conflict`); добавлены `поз.`, `стр.`, `арт.`, `субсчет`, `счет`, `кбк` в `_CLAUSE_KEYWORDS` и пропуск бесточечных 2-значных номеров пунктов в начале строки в `check_dates`; расширены валюты/дробные единицы (`доллар...`, `евро`, `usd`, `eur`, `цент...`, `/100`) в `check_amount_words`.
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая проверку истинных срабатываний и самопроверку на пустой ввод и смешанный шум).

18. **Укрепление (круг 11) — сделано**
    - Коммит: `98142fb`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{47..49}*`, `tests/documents/test_contract_review.py`
    - Добавлены 3 сложных документа-ловушки (`clean_47`–`clean_49`: pipe-таблица без строки-разделителя `| --- |` с годом в заголовке `Сумма (2026)` / `Бағасы (2026)`, казахское ограничение неустойки `10% мөлшерінен аспайтын`, смешанный ru/kk документ).
    - До/после на 71 документе `eval.review_eval`: до правок `TP=22, FP=2, FN=0` (`Prec=0.917, Rec=1.000, F1=0.957`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 2 потенциальных ложных срабатывания в `contract_review.py`: добавлено распознавание строки заголовка таблицы без разделителя (`_TABLE_HEADER_CELL` + буквенный текст в последнем столбце в `check_table_totals`); добавлено `(?:мөлшерінен\s+)?` в `_CAP_PERCENT_AFTER` (`check_penalties`).
    - Добавлены 3 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения `table_total_mismatch` и самопроверку на пустой ввод и табличный шум).

19. **Укрепление (круг 12) — сделано**
    - Коммит: `6b2ab4a`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{50..53}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_50`–`clean_53`: копейки/тиыны прописью после скобок `... тенге пятьдесят тиын` / `... теңге жиырма бес тиын` / `... рублей пять копеек`, год и ставка после НДС `НДС 2026 года` / `НДС 100%`, расчётный период `Оплата за период до 01.02.2026 года` до даты договора, смешанный ru/kk текст с таблицей без итога).
    - До/после на 75 документах `eval.review_eval`: до правок `TP=22, FP=10, FN=0` (`Prec=0.688, Rec=1.000, F1=0.815`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 3 ложных срабатывания в `contract_review.py`: разбор дробной части прописью после закрывающей скобки через `words_to_numbers` в `check_amount_words` (окно `tail` расширено до 60 символов); пропуск лет и процентов сразу после числа в `check_vat` (`%|пайыз|процент|г.|года|ж.|жыл`); пропуск расчётных периодов `_BILLING_PERIOD_RU` (`за [отчетный] период до ...`) в `check_deadlines_before_contract`.
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения истинных срабатываний и самопроверку на пустой ввод и смешанный ru/kk шум).

20. **Укрепление (круг 13) — сделано**
    - Коммит: `cb490e4`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{54..57}*`, `tests/documents/test_contract_review.py`
    - Добавлены 4 сложных документа-ловушки (`clean_54`–`clean_57`: казахские расчётные периоды `01.03.2026 жылға дейінгі кезең үшін` / `05.02.2026 ж. дейінгі есепті кезең` и заголовок раздела `қолданылу мерзімі`, буквенные коды валют `KZT` / `RUB` с тиынами/копейками после скобок, роль второй стороны в преамбуле без двоеточия `и Заказчик Петров П.П., ИИН ...`, смешанный ru/kk документ).
    - До/после на 79 документах `eval.review_eval`: до правок `TP=22, FP=8, FN=0` (`Prec=0.733, Rec=1.000, F1=0.846`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 4 проблемы в `contract_review.py`: добавлен `_BILLING_PERIOD_KK` в `check_deadlines_before_contract`; расширен `SECTIONS["term"]` (`қолданыл\w*`); добавлены `kzt|rub|rur` в `_CURRENCY_UNIT`; расширен `_OTHER_PARTY_CUE` ролями сторон перед ФИО с заглавной буквы без двоеточия.
    - Добавлены 4 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения срабатываний и самопроверку на пустой ввод и большой kk/ru шум).

21. **Укрепление (круг 14) — сделано**
    - Коммит: `59b0ac0`
    - Файлы: `app/services/documents/contract_review.py`, `eval/review_golden/clean_{58..60}*`, `tests/documents/test_contract_review.py`
    - Добавлены 3 сложных документа-ловушки (`clean_58`–`clean_60`: диапазон лет после НДС `НДС 2025-2026 гг.`, казахское ограничение неустойки `10%-дан аспауға тиіс`, смешанный ru/kk документ с таблицей без разделителя и цифрами в заголовке `Сумма с НДС 12%`).
    - До/после на 82 документах `eval.review_eval`: до правок `TP=22, FP=3, FN=0` (`Prec=0.880, Rec=1.000, F1=0.936`); после правок `TP=22, FP=0, FN=0` (`Prec=1.000, Rec=1.000, F1=1.000`).
    - Исправлены 2 ложных срабатывания в `contract_review.py`: пропуск диапазонов лет `2025-2026 гг.` в `check_vat`; добавление `аспауға` в `_CAP` и `_CAP_PERCENT_AFTER` в `check_penalties`.
    - Добавлены 3 unit-теста в `tests/documents/test_contract_review.py` (включая проверку сохранения `vat_mismatch` и `uncapped_penalty`, а также самопроверку на пустой ввод и смешанный шум).

## Результаты проверок (Ночь 2, после последнего изменения кода)
- **Бэкенд (`pytest -q`):** `395 passed` (было 332 → стало 395).
- **Фронтенд (`npm test`):** `17 passed` файлов, `90 passed` тестов (было 84 → стало 90).
- **Сборка фронтенда (`npm run build`):** OK (`vue-tsc` + `vite build`, `built in 1.40s`).
- **Python compileall (`compileall -q app eval`):** OK.
- **Eval `review_eval` (82 документа):** `TP=22, FP=0, FN=0`, `Precision=1.000, Recall=1.000, F1=1.000`.
- **Eval replay (`eval/cassettes/baseline.jsonl`):** OK, `F1 reliable overall = 0.73` (временные `eval/runs/check.*` удалены).

## Проблемы, упёршиеся в стоп-правило, и вопросы владельцу
- Стоп-правило не срабатывало; спорных вопросов не возникло.

## Что делать дальше
1. Просмотреть изменения в `night/gemini-2` (`git log -p night/gemini-1..HEAD`) и при необходимости влить в `main`.
2. Открыть UI в браузере и визуально проверить новые блоки в `CasesView.vue` (сверка документов, скачивание отчёта, календарь сроков) и предупреждение ключа в `LibraryView.vue`.
3. Пополнять `eval/review_golden/` реальными обезличенными договорами и прогонять `python -m eval.review_eval`.









