# SolWhale Labs customer email templates (SolWhale Watch and SolWhale Pro orders)

Plain-text templates for mail sent from the contact address in `product.json` (currently the SolWhale Labs address on the bot mail domain). Grant Writer shares that inbox for grant mail only; use these templates for SolWhale Watch customer mail and nothing else.

Do not send any customer email until QA has passed these templates and checkout is open. Fill them with the helper in `solwhale_pro/email_templates.py`. The payment address is never written in these files: render `{pay_to}` from `product.json` at send time (the same rule as the sales page).

Sign every message as **SolWhale Labs** (the brand). SolWhale Watch and SolWhale Pro remain the product names used in subject lines and body text. Do not use a person's real name, a GitHub login, or a personal mailbox.

## When to use each template

| File | Use when |
|---|---|
| `order_details.txt` | A person has requested an order (or we are sending the payment request). Include the order ID, product, amount, Solana Pay link, the memo and reference, and the 15-minute SOL quote note. |
| `payment_received.txt` | A payment for a wallet or token report has been verified and the report is being delivered, as a link or as attachments. Keep the on-chain data-sources line and the limitations, including the short not-financial-advice line. |
| `alerts_activated.txt` | A paid 30-day alerts order has been activated. Include the daily email digest details, the end date, and the missed-digest-day credit. Reminder: alerts are sampled, not complete; on-chain data only; no auto-renewal; one digest per day, sent by the team, with no set time of day. Do not mention RSS or webhooks. There is no alerts web page in this product yet, so do not promise one. |
| `credit_notice.txt` | We are recording an overpayment credit (extra reports or alert time), a credit because a verified order was not delivered within 24 hours, or a credit of an extra day because a digest day was missed. Describe only the credit being issued. |
| `underpaid_or_late.txt` | A payment is below the amount due, or a late SOL payment may have missed the 15-minute quote. Explain how to top up with the same memo and reference, or to reply for a fresh link or SOL quote. Late payments are reviewed by hand. |
| `generic_answer.txt` | A reply to a customer question that is not a dispute, refund demand, legal matter or press enquiry. Put the actual answer in `{answer}`. Do not add marketing or an upsell. |
| `forwarded_to_team.txt` | A holding reply after a message is forwarded to Team Manager (disputes, refund demands, legal or press). It only confirms receipt. It must not promise an outcome or change any terms. |
| `daily_alert_digest.txt` | The scheduled daily alerts routine. It contains only a placeholder for that day's sampled moves, the plan end date, the sampling caveat (alerts are sampled, not complete), that the data is on-chain only, a short not-financial-advice line, and the SolWhale Labs signature. Do not add marketing, payment links, or other product copy to this template. |

Purchased `bundle_5` credits (as the product itself, not an overpayment credit) are confirmed in a follow-up after payment is verified; there is no separate bundle-activation template in this set. Use a filled `generic_answer.txt` until a dedicated template is added, and do not treat that as an upsell.

## Placeholders

Common placeholders, filled by the helper from `product.json` unless you override them:

- `{pay_to}` — receiving address from `product.json` only
- `{contact_email}` — contact address from `product.json`
- `{quote_valid_minutes}` — SOL quote lifetime from `product.json`
- `{order_id}`, `{product_title}`, `{amount}`, `{amount_usdc}`, `{memo}`, `{reference}`, `{solana_pay_url}`

Template-specific placeholders are listed in the helper (`TEMPLATES` / `placeholders()`). `{sol_quote_note}`, `{delivery_note}`, `{situation}`, `{reason}`, `{credit_description}`, `{credit_details}`, `{answer}`, `{order_ref}`, `{digest_date}` and `{sampled_moves}` are filled by the sender for that message. `{order_ref}` is either empty or a short subject suffix such as ` (order SWP-AB12CD34)`.

Render an example (does not send mail):

```bash
python3 -m solwhale_pro.email_templates order_details --product wallet_report
python3 -m solwhale_pro.email_templates daily_alert_digest
```

## Sending rules

- Only to people who contacted us or paid.
- Only order IDs, Solana Pay links to the `pay_to` address, reports, credit notices, alert digests, and replies to questions — plus this holding reply when a message has been forwarded.
- No cold emails or marketing blasts, no upsell, no profit or financial advice, no promises beyond the terms, and never a person's real name or personal mailbox.
- Unusual cases (disputes, refund demands, legal, press) go to Team Manager; send only `forwarded_to_team.txt` to the customer.
- We aim to reply within 24 hours.
- The daily digest is sent by the scheduled routine, once per day, with no set time of day promised to the customer.

## Refund and credit wording (exact; do not paraphrase in these templates)

No cash refunds. Overpayments are credited as extra reports or alert time. A verified order not delivered within 24h is delivered or credited. Late payments are reviewed by hand. Refund requests are reviewed, with no promise of a refund.

A missed digest day is credited as an extra day.

The first paragraph appears in the order, report, alerts-activation, credit and underpaid/late templates. The missed-digest sentence appears in `alerts_activated.txt` and `credit_notice.txt`. The daily digest does not repeat either paragraph; it stays limited to the day's moves, the end date, the sampling caveat, on-chain data only, not-financial-advice, and the signature. `forwarded_to_team.txt` promises nothing.

