from types import SimpleNamespace

from app.services.documents.contract_review import document_kind, review_chunks
from eval.golden_set import document_chunks, load_golden


def review(text: str) -> dict:
    return review_chunks([SimpleNamespace(chunk_index=0, page_number=1, text=text)])


def codes(text: str) -> list[tuple[str, dict]]:
    return [(f.code, f.params) for f in review(text)["findings"] if f.code != "missing_section"]


def test_amount_in_digits_differs_from_words():
    found = codes("ДОГОВОР\n1.2. Цена составляет 1 200 000 (один миллион сто тысяч) тенге.")
    assert found == [("amount_words_mismatch", {"digits": "1200000", "words": "1100000"})]


def test_matching_amounts_days_and_kk_words_are_quiet():
    text = ("ДОГОВОР\n1.2. Цена 1 250 000 (один миллион двести пятьдесят тысяч) тенге.\n"
            "2.1. Оплата в течение 30 (тридцати) дней.\n2.2. Құны 2 400 000 (екі миллион төрт жүз мың) теңге.")
    assert codes(text) == []


def test_ocr_broken_words_do_not_raise_a_false_alarm():
    assert codes("ДОГОВОР\nСумма: 540 000 (пятьсот copок тысяч) тенге.") == []


def test_identifier_with_wrong_check_digit_is_reported():
    found = codes("ДОГОВОР\nПоставщик: ТОО «Альфа», БИН 040540052602\nПокупатель: БИН 040540052601")
    assert found == [("invalid_identifier", {"label": "БИН", "number": "040540052602", "reason": "checksum"})]


def test_impossible_and_two_digit_dates():
    found = codes("СЧЕТ\nОплатить до 31.02.2024. Договор от 01.04.25")
    assert ("invalid_date", {"date": "31.02.2024"}) in found
    assert ("two_digit_year", {"date": "01.04.25"}) in found


def test_vat_that_does_not_match_the_total():
    wrong = codes("АКТ\nИтого: 1 250 000,00\nВ том числе НДС 12%: 150 000,00")
    assert wrong[0][0] == "vat_mismatch" and wrong[0][1]["expected"] == "133928.57"
    assert codes("АКТ\nИтого: 1 250 000,00\nВ том числе НДС 12%: 133 928,57") == []


def test_daily_penalty_is_high_or_uncapped():
    high = codes("ДОГОВОР\n5.1. Пеня 1% от суммы долга за каждый день просрочки.")
    assert high == [("high_daily_penalty", {"rate": "1", "yearly": "365"})]
    capped = "ДОГОВОР\n7.2. Пеня 0,1% за каждый день просрочки, но не более 10% от цены."
    assert codes(capped) == []
    assert codes("ДОГОВОР\n7.2. Пеня 0,1% за каждый день просрочки.")[0][0] == "uncapped_penalty"


def test_missing_sections_only_for_contracts_not_addenda_or_invoices():
    contract = review("ДОГОВОР ПОСТАВКИ\n1. Оплата в течение 5 дней. 2. Пеня 0,1% в день.")
    missing = {f.params["section"] for f in contract["findings"] if f.code == "missing_section"}
    assert missing == {"disputes", "force_majeure", "term", "requisites"}
    assert document_kind("ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ № 1\nк Договору") == "addendum"
    assert document_kind("СЧЕТ НА ОПЛАТУ № 5\nДоговор: № 1") == "other"
    assert not [f for f in review("ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ\nк Договору")["findings"]]


def test_no_high_severity_false_alarms_on_the_golden_set():
    # Golden documents contain only deliberate traps that are not review problems.
    for document in load_golden():
        high = [f for f in review_chunks(document_chunks(document))["findings"] if f.severity == "high"]
        assert high == [], document.id


def test_deadline_before_contract_date():
    bad = "ДОГОВОР ПОСТАВКИ № 1\nг. Алматы   «15» марта 2024 г.\n2.1. Поставка товара не позднее 01.03.2024."
    assert codes(bad) == [
        ("deadline_before_contract", {"deadline": "2024-03-01", "contract_date": "2024-03-15"})
    ]
    good = "ДОГОВОР ПОСТАВКИ № 1\nг. Алматы   «15» марта 2024 г.\n2.1. Поставка товара не позднее 01.04.2024."
    assert codes(good) == []


def test_table_total_mismatch():
    bad = (
        "ДОГОВОР\n"
        "| Товар | Кол-во | Сумма |\n"
        "|---|---|---|\n"
        "| А | 2 | 100 000 |\n"
        "| Б | 1 | 50 000 |\n"
        "| Итого | | 160 000 |\n"
    )
    assert codes(bad) == [("table_total_mismatch", {"sum": "150000", "total": "160000"})]
    good = bad.replace("160 000", "150 000")
    assert codes(good) == []


def test_party_identifier_conflict():
    bad = (
        "ДОГОВОР\n"
        "ТОО «Альфа», БИН 040540052601, именуемое в дальнейшем Поставщик.\n"
        "Реквизиты:\nТОО «Альфа»\nБИН 040540052611\n"
    )
    assert codes(bad) == [
        ("party_identifier_conflict", {"party": "ТОО «Альфа»", "first": "040540052601", "second": "040540052611"})
    ]
    good = (
        "ДОГОВОР\n"
        "ТОО «Альфа», БИН 040540052601, и ТОО «Бета», БИН 040540052611.\n"
        "Реквизиты:\nТОО «Альфа» БИН 040540052601\nТОО «Бета» БИН 040540052611\n"
    )
    assert codes(good) == []


def test_penalty_picks_rate_closest_to_per_day_and_ignores_earlier_vat_percent():
    text = "ДОГОВОР\nПри просрочке товара с НДС 12% пеня 0,1% за каждый день просрочки, но не более 10%."
    assert codes(text) == []


def test_table_with_dates_in_last_column_is_ignored():
    text = (
        "АКТ\n"
        "| Этап | Дата |\n"
        "|---|---|\n"
        "| Этап 1 | 15.05.2026 |\n"
        "| Этап 2 | 20.06.2026 |\n"
        "| Итого этапов | 2 |\n"
    )
    assert codes(text) == []


def test_vat_excluded_hint_accepts_twelve_percent_on_net_amount():
    text = "ТӨЛЕМ ШОТЫ № 19\nҚҚС-сыз сомасы: 1 000 000,00 теңге\nҚҚС 12%: 120 000,00 теңге"
    assert codes(text) == []


def test_relative_deadline_does_not_bleed_across_comma_into_prior_date():
    text = (
        "ДОГОВОР № 77\nг. Алматы, 15.05.2026 г.\n"
        "2.1. Заказчик направляет замечания не позднее 5 рабочих дней, согласно протоколу от 10.01.2024 г."
    )
    assert codes(text) == []


def test_clause_numbers_do_not_trigger_date_findings():
    text = "ДОГОВОР № 10\nСогласно п. 1.2.15, пп. 12.15.20 и тармақ 3.1.05."
    assert codes(text) == []


def test_relative_deadline_without_comma_and_kk_prior_ref_do_not_trigger():
    text = (
        "ШАРТ № 88\nАлматы қ., 15.05.2026 ж.\n"
        "1. Заказчик направляет замечания не позднее 5 рабочих дней с даты протокола от 10.01.2024 г.\n"
        "2. 10.01.2024 ж. шарт бойынша тауарды 20.05.2026 ж. дейін жеткізу."
    )
    assert codes(text) == []


def test_table_with_vat_subtotal_row_is_ignored():
    text = (
        "АКТ\n"
        "| Наименование | Сумма |\n"
        "|---|---|\n"
        "| Услуга 1 | 100 000 |\n"
        "| Услуга 2 | 200 000 |\n"
        "| В том числе НДС 12% | 32 142,86 |\n"
        "| Итого | 300 000 |\n"
    )
    assert codes(text) == []


def test_bank_name_after_iik_does_not_cause_party_identifier_conflict():
    text = (
        "ДОГОВОР № 92\n"
        "ИИК KZ111111111111111111 в АО «Каспи Банк», БИК CASPKZKA\n"
        "Исполнитель: ИП Ахметов А.Б., ИИН 010215519936\n"
        "ИИК KZ222222222222222222 в АО «Каспи Банк», БИК CASPKZKA\n"
        "Представитель: ИП Сериков С.С., ИИН 091140096036"
    )
    assert codes(text) == []


def test_adversarial_empty_and_ocr_noise_do_not_crash():
    assert review_chunks([]) == {"kind": "other", "findings": []}
    assert codes("") == []
    assert codes("п. 1.2.15 @#$% №№ 00..11 ЖШС «» ||| ---") == []


def test_table_header_with_year_number_is_skipped():
    text = (
        "АКТ\n"
        "| Наименование | Сумма (2026) |\n"
        "| --- | --- |\n"
        "| Услуга А | 150 000 |\n"
        "| Услуга Б | 250 000 |\n"
        "| Итого | 400 000 |\n"
    )
    assert codes(text) == []


def test_party_followed_by_ip_does_not_steal_identifier():
    text = (
        "ДОГОВОР № 20\n"
        "ТОО «Астана-Строй», именуемое Поставщик, и ИП «Светлана» (ИИН 900101300007), Покупатель.\n"
        "Реквизиты: ТОО «Астана-Строй», БИН 091140096036."
    )
    assert codes(text) == []


def test_standalone_clause_number_at_line_start_is_ignored():
    text = (
        "ДОГОВОР № 21\n"
        "12.03.25. Поставщик обязан уведомить Покупателя.\n"
        "10.15.20. Оплата производится по счету."
    )
    assert codes(text) == []


def test_amount_words_with_kk_comma_and_tiyn_abbreviation():
    text = "ШАРТ № 22\nСомасы 1 250 000,50 (бір миллион екі жүз елу мың) теңге, 50 тиын және 500,25 (бес жүз) тг. 25 тн."
    assert codes(text) == []


def test_adversarial_large_kk_ocr_input_is_safe():
    noisy_line = "12.03.25. ЖШС «Алтын» ИИК KZ123 в АО «Банк» | 100 | 200 |\n"
    res = review_chunks([SimpleNamespace(chunk_index=0, page_number=1, text=noisy_line * 800)])
    assert res["kind"] == "other"


def test_penalty_cap_percent_closer_than_daily_rate_is_excluded():
    text = (
        "ДОГОВОР № 23\n"
        "За просрочку уплачивает неустойку 0,15% за каждый день просрочки, но не более 10% от цены.\n"
        "Әрбір кешіктірілген күн үшін 0,1% мөлшерінде, бірақ 10%-дан аспайтын өсімпұл төлейді."
    )
    assert codes(text) == []


def test_table_with_discount_row_is_not_flagged():
    text = (
        "АКТ\n"
        "| Товар | Сумма |\n"
        "| --- | --- |\n"
        "| Позиция 1 | 100 000 |\n"
        "| Позиция 2 | 100 000 |\n"
        "| Скидка 10% | -20 000 |\n"
        "| Итого | 180 000 |\n"
    )
    assert codes(text) == []


def test_vat_bez_ucheta_nds_is_recognized():
    text = "АКТ\nСтоимость услуг: 1 000 000 тенге (без учета НДС). НДС 12% — 120 000 тенге."
    assert codes(text) == []


def test_classification_codes_are_not_flagged_as_invalid_dates():
    text = "ДОГОВОР № 26\nТН ВЭД 84.71.30, ОКЭД 46.90.09, КПВЭД 62.01.11."
    assert codes(text) == []


def test_adversarial_round5_mixed_noise_no_crash():
    text = "не более % ТН ВЭД  | Скидка | - |\nбез учета НДС\n" * 200
    assert codes(text) == []


def test_technical_standards_are_not_flagged_as_dates():
    text = "ДОГОВОР № 27\nТовар соответствует ГОСТ 12.03.99, ГОСТ Р 52.01.08, СНиП 02.04.85, СанПиН 01.02.24, СТ РК 12.03.20, ТУ 14.01.20, ISO 09.01.15."
    assert codes(text) == []


def test_past_rendered_services_before_contract_date_not_flagged_as_deadline():
    text = (
        "ДОГОВОР № 28\n"
        "г. Астана, 15.05.2026 г.\n"
        "Оплата за услуги, оказанные до 01.05.2026 г., и товары, поставленные до 10.05.2026 г., производится в течение 5 дней.\n"
        "01.05.2026 ж. дейін көрсетілген қызметтер үшін төлем 5 күн ішінде жүргізіледі.\n"
        "Оплата, ответственность, споры, форс-мажор, действует до, реквизиты."
    )
    assert codes(text) == []


def test_party_role_seller_and_lessor_stop_identifier_scan():
    text = (
        "ДОГОВОР № 29\n"
        "ТОО «Альфа» (БИН 050640001206).\n"
        "Исполнитель: ТОО «Альфа»\n"
        "Продавец: Иванов И.И., ИИН 850312408242\n"
        "Арендодатель: Петров П.П., ИИН 900722562819\n"
        "Оплата, ответственность, споры, форс-мажор, действует до, реквизиты."
    )
    assert codes(text) == []


def test_adversarial_round6_empty_kk_ocr_noise_no_crash():
    assert codes("") == []
    noisy = "ГОСТ Р  дейін көрсетілген Продавец: \n" * 300
    assert codes(noisy) == []


def test_chained_clause_numbers_and_versions_not_flagged_as_dates():
    clean = "АКТ № 31\nПО версия 2.14.35, ред. 1.12.25, прил. 1.2.15, пп. 3.1.12, 3.1.15, 3.1.35 и тармақтары 2.1.14, 2.1.25."
    assert codes(clean) == []
    real_dates = "АКТ № 31\nДаты поставки: 01.02.25, 15.03.25."
    assert codes(real_dates) == [
        ("two_digit_year", {"date": "01.02.25"}),
        ("two_digit_year", {"date": "15.03.25"}),
    ]


def test_penalty_ne_dolzhna_prevyshat_recognized_as_cap():
    text = (
        "АКТ № 32\n"
        "За каждый день просрочки, общая сумма неустойки по которому не должна превышать 10%, "
        "начисляется пеня 0,1%.\n"
        "Размер пени не должен превышать 5% за каждый день просрочки 0,1%."
    )
    assert codes(text) == []


def test_consignee_and_alushy_stop_party_identifier_scan():
    text = (
        "АКТ № 33\n"
        "Поставщик: ТОО «Дельта»\n"
        "Грузополучатель: Сериков А.А., ИИН 850101300005\n"
        "Алушы: Алиев Б.Б., ЖСН 900202300006\n"
        "ТОО «Дельта», БИН 050640001206."
    )
    assert codes(text) == []


def test_adversarial_round7_empty_and_large_ocr_noise_no_crash():
    assert codes("") == []
    noisy = "версия  пп. , ,  не должна превышать Грузополучатель: \n" * 400
    assert codes(noisy) == []


def test_amount_words_currency_inside_parens_with_tiyn():
    ok = (
        "АКТ № 35\n"
        "Сумма: 1 250 000,50 (один миллион двести пятьдесят тысяч тенге) 50 тиын.\n"
        "Сомасы: 2 500 000,75 (екі миллион бес жүз мың теңге) 75 тиын."
    )
    assert codes(ok) == []
    bad = "АКТ № 35\nСумма: 1 250 000,50 (один миллион тенге) 50 тиын."
    assert [c for c, _ in codes(bad)] == ["amount_words_mismatch"]


def test_chained_clauses_nospace_and_ranges_not_dates():
    text = (
        "АКТ № 36\n"
        "Согласно пп.3.1.12, 3.1.15 и пп. 3.1.18 - 3.1.35.\n"
        "По п. 2.1.14–2.1.25 и тармақтары 4.1.12-4.1.25."
    )
    assert codes(text) == []
    assert [c for c, _ in codes("АКТ № 36\nДата: 01.02.25.")] == ["two_digit_year"]


def test_table_with_percent_last_column_skipped():
    text = (
        "АКТ № 37\n"
        "| Этап | Сумма | НДС |\n"
        "| --- | --- | --- |\n"
        "| Этап 1 | 500 000 | 12% |\n"
        "| Этап 2 | 500 000 | 12% |\n"
        "| Итого | 1 000 000 | 12% |\n"
    )
    assert codes(text) == []


def test_director_iin_in_requisites_not_party_conflict():
    text = (
        "АКТ № 38\n"
        "Покупатель: ТОО «Омега», БИН 050640001206.\n"
        "Покупатель: ТОО «Омега»\n"
        "Директор: Сериков А.Б., ИИН 850101300104\n"
        "БИН 050640001206."
    )
    assert codes(text) == []


def test_adversarial_round8_empty_and_large_ocr_noise_no_crash():
    assert codes("") == []
    noisy = "пп.3.1.12 - 3.1.35 Директор: 12% (тенге) 50 тиын\n" * 400
    assert codes(noisy) == []


def test_subclause_pp_and_chapters_not_flagged_as_dates():
    clean = "АКТ № 39\nСогласно п.п. 1.2.15, ст.ст. 12.15.20, гл. 3.1.25, абз. 2.4.15, ч. 1.2.18, разд. 4.1.20."
    assert codes(clean) == []
    assert [c for c, _ in codes("АКТ № 39\nСрок до 15.05.25.")] == ["two_digit_year"]


def test_penalty_ne_svyshe_and_aspaidy_recognized_as_cap():
    clean = (
        "АКТ № 40\n"
        "За каждый день просрочки пеня 0,1%, но не свыше 10%.\n"
        "За каждый день просрочки пеня 0,2%, не превышающей 5%.\n"
        "Әрбір кешіктірілген күн үшін 0,1% өсімпұл, 10%-дан аспайды."
    )
    assert codes(clean) == []
    uncapped = "АКТ № 40\nЗа каждый день просрочки пеня 0,1% от суммы долга."
    assert [c for c, _ in codes(uncapped)] == ["uncapped_penalty"]


def test_accountant_iin_in_requisites_not_party_conflict():
    text = (
        "АКТ № 41\n"
        "ТОО «Омега» (БИН 050640001206).\n"
        "ТОО «Омега»\n"
        "Главный бухгалтер: Иванова М.И., ИИН 850312408242\n"
        "Есепші: Әлиева Г.С., ЖСН 900722562819\n"
        "БИН 050640001206."
    )
    assert codes(text) == []


def test_adversarial_round9_empty_and_large_kk_ocr_noise_no_crash():
    assert codes("") == []
    noisy = "п.п. 1.2.15  10%-дан аспайды  Есепші:  гл. 3.1.25  не свыше\n" * 400
    assert codes(noisy) == []


def test_preamble_director_iin_without_colon_not_party_conflict():
    clean = (
        "АКТ № 43\n"
        "ТОО «Омега», в лице директора Петрова П.П. (ИИН 850312408242), действующего на основании Устава.\n"
        "ТОО «Омега», БИН 050640001206."
    )
    assert codes(clean) == []
    conflict = (
        "АКТ № 43\n"
        "ТОО «Омега» (БИН 050640001206), в лице директора Петрова П.П.\n"
        "ТОО «Омега», БИН 990140000126."
    )
    assert [c for c, _ in codes(conflict)] == ["party_identifier_conflict"]


def test_clause_start_without_dot_and_accounting_codes_not_dates():
    clean = (
        "АКТ № 44\n"
        "12.03.25 Стороны обязуются соблюдать конфиденциальность.\n"
        "1.2.15 Счет 10.10.01, субсчет 12.10.05, поз. 1.2.15, арт. 12.05.25."
    )
    assert codes(clean) == []
    assert [c for c, _ in codes("АКТ № 44\n12.03.25 г.\n01.02.25")] == ["two_digit_year", "two_digit_year"]


def test_usd_eur_cents_and_slash_100_not_amount_mismatch():
    clean = (
        "АКТ № 45\n"
        "1 000,50 (одна тысяча) долларов США 50 центов.\n"
        "2 500,75 (две тысячи пятьсот) евро 75 центов.\n"
        "1 250 000,50 (один миллион двести пятьдесят тысяч) тенге 50/100."
    )
    assert codes(clean) == []
    bad = "АКТ № 45\n1 000,50 (две тысячи) долларов США 50 центов."
    assert [c for c, _ in codes(bad)] == ["amount_words_mismatch"]


def test_adversarial_round10_empty_and_large_mixed_noise_no_crash():
    assert codes("") == []
    noisy = "12.03.25 Тараптар в лице директора 1 000,50 (одна тысяча) USD 50/100 счет 10.10.01\n" * 400
    assert codes(noisy) == []


def test_table_without_separator_and_year_in_header_skipped():
    clean = (
        "АКТ № 47\n"
        "| Наименование товара | Сумма (2026) |\n"
        "| Товар А | 400 000 |\n"
        "| Товар Б | 600 000 |\n"
        "| Итого | 1 000 000 |\n"
    )
    assert codes(clean) == []
    bad = (
        "АКТ № 47\n"
        "| Наименование товара | Сумма (2026) |\n"
        "| Товар А | 400 000 |\n"
        "| Товар Б | 600 000 |\n"
        "| Итого | 900 000 |\n"
    )
    assert [c for c, _ in codes(bad)] == ["table_total_mismatch"]


def test_kk_penalty_molsherinen_aspaityn_recognized_as_cap():
    clean = (
        "АКТ № 48\n"
        "0,1% мөлшерлемесімен, бірақ әрбір кешіктірілген күн үшін өсімпұл 10% мөлшерінен аспайтын."
    )
    assert codes(clean) == []


def test_adversarial_round11_empty_and_large_table_noise_no_crash():
    assert codes("") == []
    noisy = "| Наименование | Сумма (2026) |\n| Товар | 100 |\n" * 300
    assert codes(noisy) == []


def test_amount_words_fractional_in_words_after_parentheses():
    clean = (
        "АКТ № 50\n"
        "1 250 000,50 (один миллион двести пятьдесят тысяч) тенге пятьдесят тиын.\n"
        "500 000,25 (бес жүз мың теңге) жиырма бес тиын.\n"
    )
    assert codes(clean) == []
    bad = "АКТ № 50\n1 250 000,50 (один миллион двести пятьдесят тысяч) тенге двадцать тиын."
    assert [c for c, _ in codes(bad)] == ["amount_words_mismatch"]


def test_vat_year_and_percent_not_flagged_as_vat_mismatch():
    clean = (
        "АКТ № 51\n"
        "Общая стоимость: 1 000 000 тенге.\n"
        "Ставка НДС 2026 года применяется при реализации; экспорт НДС 100%."
    )
    assert codes(clean) == []
    bad = "АКТ № 51\nОбщая стоимость: 1 000 000 тенге.\nНДС 50 000 тенге."
    assert [c for c, _ in codes(bad)] == ["vat_mismatch"]


def test_billing_period_before_contract_not_flagged_as_deadline():
    clean = (
        "Договор № 52 от 15.02.2026 г.\n"
        "1. Оплата за период до 01.02.2026 года производится не позднее 20.03.2026 года.\n"
        "2. Оплата, ответственность, споры, форс-мажор, срок действия, реквизиты."
    )
    assert codes(clean) == []
    bad = (
        "Договор № 52 от 15.02.2026 г.\n"
        "1. Оплата производится до 01.02.2026 года.\n"
        "2. Оплата, ответственность, споры, форс-мажор, срок действия, реквизиты."
    )
    assert [c for c, _ in codes(bad)] == ["deadline_before_contract"]


def test_adversarial_round12_empty_and_large_mixed_noise_no_crash():
    assert codes("") == []
    noisy = (
        "750 000,40 (семьсот пятьдесят тысяч) тенге сорок тиын; "
        "НДС 2026 года; оплата за период до 01.02.2026 г.\n"
    ) * 300
    assert codes(noisy) == []


def test_kk_billing_period_before_contract_not_flagged_as_deadline():
    clean = (
        "Шарт № 54, Астана қ., 15.03.2026 ж.\n"
        "1. 01.03.2026 жылға дейінгі кезең үшін төлем 25.03.2026 ж. кешіктірмей жүргізіледі.\n"
        "2. Төлем, жауапкершілік, даулар, форс-мажор, қолданылу мерзімі, деректемелер."
    )
    assert codes(clean) == []
    bad = (
        "Шарт № 54, Астана қ., 15.03.2026 ж.\n"
        "1. Жеткізу 01.03.2026 жылға дейін орындалады.\n"
        "2. Төлем, жауапкершілік, даулар, форс-мажор, қолданылу мерзімі, деректемелер."
    )
    assert [c for c, _ in codes(bad)] == ["deadline_before_contract"]


def test_kzt_and_rub_currency_codes_with_tiyn_kopecks_not_flagged():
    clean = (
        "АКТ № 55\n"
        "Сумма: 1 250 000,50 (один миллион двести пятьдесят тысяч) KZT 50 тиын.\n"
        "Доплата: 300 000,25 (триста тысяч) RUB 25 коп."
    )
    assert codes(clean) == []
    bad = "АКТ № 55\nСумма: 1 250 000,50 (один миллион двести тысяч) KZT 50 тиын."
    assert [c for c, _ in codes(bad)] == ["amount_words_mismatch"]


def test_preamble_other_party_role_without_colon_not_attributed_to_company():
    clean = (
        "АКТ № 56\n"
        "ТОО «Омега», далее Исполнитель, и Заказчик Петров П.П., ИИН 850312408242.\n"
        "Исполнитель: ТОО «Омега», БИН 050640001206."
    )
    assert codes(clean) == []
    bad = (
        "АКТ № 56\n"
        "ТОО «Омега», БИН 990140000126.\n"
        "Исполнитель: ТОО «Омега», БИН 050640001206."
    )
    assert [c for c, _ in codes(bad)] == ["party_identifier_conflict"]


def test_adversarial_round13_empty_and_large_kk_ocr_noise_no_crash():
    assert codes("") == []
    noisy = (
        "01.03.2026 жылға дейінгі кезең үшін; "
        "1 250 000,50 (один миллион двести пятьдесят тысяч) KZT 50 тиын; "
        "НДС 2025-2026 гг.\n"
    ) * 350
    assert codes(noisy) == []


def test_vat_year_range_not_flagged_as_vat_mismatch():
    clean = (
        "АКТ № 58\n"
        "Общая сумма составляет 1 120 000 тенге.\n"
        "Применяется ставка, действовавшая в период НДС 2025-2026 гг.: 120 000 тенге."
    )
    assert codes(clean) == []
    bad = "АКТ № 58\nОбщая сумма составляет 1 120 000 тенге.\nНДС 50 000 тенге."
    assert [c for c, _ in codes(bad)] == ["vat_mismatch"]


def test_kk_penalty_cap_aspauga_tiis_not_flagged_as_uncapped():
    clean = (
        "Шарт № 59, Астана қ., 12.03.2026 ж.\n"
        "1. Құны: 500 000 (бес жүз мың) теңге.\n"
        "2. Төлем мерзімі өткен әрбір күн үшін 0,1% өсімпұл, бірақ шарт сомасының 10%-дан аспауға тиіс.\n"
        "3. Даулар, форс-мажор, қолданылу мерзімі, деректемелер."
    )
    assert codes(clean) == []
    bad = (
        "Шарт № 59, Астана қ., 12.03.2026 ж.\n"
        "1. Құны: 500 000 (бес жүз мың) теңге.\n"
        "2. Төлем мерзімі өткен әрбір күн үшін 0,1% өсімпұл төленеді.\n"
        "3. Даулар, форс-мажор, қолданылу мерзімі, деректемелер."
    )
    assert [c for c, _ in codes(bad)] == ["uncapped_penalty"]


def test_adversarial_round14_empty_and_large_mixed_noise_no_crash():
    assert codes("") == []
    noisy = (
        "НДС 2025-2026 гг.: 120 000 тенге; "
        "әрбір күн үшін 0,1% өсімпұл, 10%-дан аспауға тиіс.\n"
    ) * 350
    assert codes(noisy) == []













