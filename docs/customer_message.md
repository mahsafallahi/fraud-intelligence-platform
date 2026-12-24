# Customer step-up message (Phase 9 D6)

The message a customer sees when a payment is held for extra verification (step-up). The texts
live in `dashboard/i18n/{fa,en,ar}.json` under `customer.title` and `customer.body`; the
dashboard's Overview page shows them as a small preview marked "what the customer sees".

## Rules

- Polite and short; it tells the customer what to do next: confirm in the banking app, or call
  the number on the back of the card.
- It never says why the payment was held, and never mentions a score, a threshold, a model, a
  feature, the time of day or an amount rule. Explaining the reason would teach a fraudster
  what to avoid (the red team in `docs/phase8_results.md` §5 shows how much each avoided
  pattern costs the model).
- It never accuses the customer of fraud.
- No digits, so no amount, time or phone number is printed; the card itself carries the number.

`tests/test_customer_message.py` checks, in all three languages, that the texts contain none of
the model's feature names (code names and their translated labels), none of the words score,
threshold, model, fraud (and their Persian and Arabic forms, including تقلب and احتيال), and no
digit; and that each text points to the app and to the number on the back of the card.

## Texts

| Language | Title | Body |
|---|---|---|
| Persian (default) | لطفاً این پرداخت را تأیید کنید | برای حفظ امنیت کارت شما، این پرداخت برای یک بررسی کوتاه نگه داشته شده است. لطفاً آن را در برنامه‌ی بانک خود تأیید کنید یا با شماره‌ی پشت کارت تماس بگیرید. پس از تأیید می‌توانید دوباره پرداخت کنید. از صبر شما سپاسگزاریم. |
| English | Please confirm this payment | To keep your card safe, we have paused this payment for a quick check. Please confirm it in your banking app, or call the number on the back of your card. Once you have confirmed, you can try the payment again. Thank you for your patience. |
| Arabic (machine-translation quality, not reviewed by a native speaker) | يرجى تأكيد هذه الدفعة | حفاظًا على أمان بطاقتك، أوقفنا هذه الدفعة مؤقتًا لتحقق سريع. يرجى تأكيدها في تطبيق البنك، أو الاتصال بالرقم المدوّن على ظهر بطاقتك. بعد التأكيد يمكنك إعادة محاولة الدفع. شكرًا لصبرك. |

## Not checked

The texts were not tested with customers, not reviewed by a bank's legal or compliance team,
and not checked against any country's consumer-protection or accessibility rules. Whether a
step-up pays off is the subject of the A/B design in `docs/decision_memo.md`; this document
only fixes the wording.
