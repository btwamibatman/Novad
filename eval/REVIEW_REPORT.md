# Отчёт по оценке проверки договоров (`contract_review.py`)

- **Дата:** 2026-12-10
- **Набор:** `eval/review_golden/` — 28 синтетических документов (`ru` и `kk`):
  - 22 положительных примера (по 2 на каждый из 11 кодов находок, включая `ru` и `kk` варианты);
  - 6 «чистых» документов-ловушек (`clean_01`–`clean_06`: полные договоры `ru`/`kk`, OCR-искажённое слово в скобках, допсоглашение, граничная пеня `0.5%` с лимитом, счёт на казахском).
- **Скрипт:** `.venv\Scripts\python -m eval.review_eval`
- **Тест:** `tests/evaluation/test_review_eval.py`

## Метрики (до и после)

На созданном наборе `eval/review_golden/` (28 документов) текущая реализация `app/services/documents/contract_review.py` показала **1.000 Precision / 1.000 Recall** по всем 11 кодам без необходимости правок в логике (до = после):

```
Contract Review Eval (28 documents)
Code                           TP   FP   FN    Prec     Rec      F1
-------------------------------------------------------------------
amount_words_mismatch           2    0    0   1.000   1.000   1.000
invalid_identifier              2    0    0   1.000   1.000   1.000
invalid_date                    2    0    0   1.000   1.000   1.000
two_digit_year                  2    0    0   1.000   1.000   1.000
vat_mismatch                    2    0    0   1.000   1.000   1.000
high_daily_penalty              2    0    0   1.000   1.000   1.000
uncapped_penalty                2    0    0   1.000   1.000   1.000
missing_section                 2    0    0   1.000   1.000   1.000
deadline_before_contract        2    0    0   1.000   1.000   1.000
table_total_mismatch            2    0    0   1.000   1.000   1.000
party_identifier_conflict       2    0    0   1.000   1.000   1.000
-------------------------------------------------------------------
OVERALL                        22    0    0   1.000   1.000   1.000
```

## Выводы и ограничения
- Набор синтетический (короткие тексты `ru`/`kk`); для проверки на реальных сканах требуется пополнение `eval/review_golden/` и прогон `eval.review_eval` в цикле укрепления.
- Самопроверка (`empty`, `OCR-garbage`, большой ввод ~70 КБ) проходит без падений и ReDoS.
