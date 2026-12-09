## normalize-repeat (replay, qwen3.5:4b)

| term | P (all) | R (all) | F1 (all) | P (reliable) | R (reliable) | F1 (reliable) |
|---|---|---|---|---|---|---|
| contract_date | 0.75 | 0.78 | 0.77 | 0.73 | 0.70 | 0.71 |
| payment_term_days | 0.78 | 0.78 | 0.78 | 0.75 | 0.67 | 0.71 |
| total_amount | 0.83 | 1.00 | 0.90 | 0.85 | 0.89 | 0.87 |
| due_date | 0.80 | 0.50 | 0.62 | 1.00 | 0.50 | 0.67 |
| delivery_date | 0.35 | 1.00 | 0.52 | 0.38 | 1.00 | 0.55 |
| penalty_rate_percent_per_day | 0.89 | 0.89 | 0.89 | 0.88 | 0.78 | 0.82 |
| **overall** | 0.71 | 0.84 | 0.77 | 0.72 | 0.76 | 0.74 |

- predictions: 89, reliable rate: 0.89, hallucination rate: 0.26 (invented term 0.20, quote not found 0.07), reliable but wrong: 0.29
- timeline P/R/F1: 0.62/0.70/0.66; contradictions P/R/F1: 0.50/0.67/0.57 (found ['A/contract_date', 'A/delivery_date', 'A/total_amount', 'B/contract_date', 'B/total_amount', 'C/contract_date', 'C/delivery_date', 'E/penalty_rate_percent_per_day', 'E/total_amount', 'G/contract_date', 'G/delivery_date', 'H/delivery_date'], expected ['A/delivery_date', 'A/total_amount', 'B/due_date', 'B/total_amount', 'C/contract_date', 'C/due_date', 'C/payment_term_days', 'E/penalty_rate_percent_per_day', 'G/delivery_date'])
- parties (IIN/BIN) P/R/F1: 1.00/0.98/0.99
- seconds/doc mean 8.86, median 7.80, max 17.91; failed documents: 0
