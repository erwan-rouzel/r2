---
name: money
description: Free exchange rates (Frankfurter, from the European Central Bank's reference rates) - today's or any past working day's, converting an amount between currencies such as EUR, CHF, USD, GBP. Use to compare prices given in different currencies.
---

# Exchange rates (Frankfurter)

Free, no key; read through the gateway like any page. Rates are the European Central Bank's reference rates,
published on working days around 16:00 CET: a fair basis to compare prices, not what a bank or card charges
(usually 1 to 3 % more).

- Latest: `https://api.frankfurter.dev/v1/latest?base=CHF&symbols=EUR,USD`
- An amount: `https://api.frankfurter.dev/v1/latest?amount=250&from=EUR&to=CHF`
- A past day: `https://api.frankfurter.dev/v1/2025-01-02?base=EUR&symbols=CHF` (the last working day before it
  when it was a holiday: check `date` in the answer).
- Currencies available: `https://api.frankfurter.dev/v1/currencies`

Say which date the rate is from when you use it.
