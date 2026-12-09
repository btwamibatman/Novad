## baseline (replay, qwen3.5:4b)

| term | P (all) | R (all) | F1 (all) | P (reliable) | R (reliable) | F1 (reliable) |
|---|---|---|---|---|---|---|
| contract_date | 0.62 | 0.65 | 0.64 | 0.67 | 0.52 | 0.59 |
| payment_term_days | 0.78 | 0.78 | 0.78 | 0.71 | 0.56 | 0.62 |
| total_amount | 0.83 | 1.00 | 0.90 | 0.84 | 0.84 | 0.84 |
| due_date | 0.50 | 0.38 | 0.43 | 1.00 | 0.25 | 0.40 |
| delivery_date | 0.35 | 1.00 | 0.52 | 0.40 | 1.00 | 0.57 |
| penalty_rate_percent_per_day | 0.89 | 0.89 | 0.89 | 0.88 | 0.78 | 0.82 |
| **overall** | 0.66 | 0.78 | 0.72 | 0.70 | 0.65 | 0.67 |

- predictions: 89, reliable rate: 0.79, hallucination rate: 0.26 (invented term 0.20, quote not found 0.06), reliable but wrong: 0.31
- timeline P/R/F1: 0.57/0.54/0.56; contradictions P/R/F1: 0.50/0.56/0.53 (found ['A/contract_date', 'A/delivery_date', 'A/total_amount', 'B/contract_date', 'B/total_amount', 'E/penalty_rate_percent_per_day', 'E/total_amount', 'G/contract_date', 'G/delivery_date', 'H/delivery_date'], expected ['A/delivery_date', 'A/total_amount', 'B/due_date', 'B/total_amount', 'C/contract_date', 'C/due_date', 'C/payment_term_days', 'E/penalty_rate_percent_per_day', 'G/delivery_date'])
- parties (IIN/BIN) P/R/F1: 1.00/0.98/0.99
- seconds/doc mean 15.83, median 16.47, max 33.00; failed documents: 0
