# AI Appointment Booking Agent — Agent Engineering

عقل الـ Agent: يفهم كلام العميل، يقرر الخطوة الجاية، ويستدعي الأدوات. شغال بشكل مستقل على Mock Tools.

```
python -m pytest -q
python demo.py
python demo.py --chat
```

## المعمارية

```
رسالة العميل
   │  intent_classifier.py   فهم: intent + service + date + time  (Rule-based أو LLM Function Calling)
   ▼
 memory.py                   ربط الرسالة بالطلب المفتوح / السؤال المعلّق + تفضيلات العميل
   ▼
 reasoning.py  ◄──────┐      next_step(): CALL_TOOL | ASK | FINAL   (State machine حتمية)
   ▼                  │
 tools.py ────────────┘      تنفيذ الأداة (تحقق من الـ args، retry، لا يرمي exceptions)
   ▼
 prompts.py                  صياغة الرد
```

**ليه الـ Reasoning كود وليس LLM؟** الحجز عملية فيها قواعد لازم تتنفذ دايماً (ماتحجزش من غير check_availability،
ماتلغيش من غير تحقق + تأكيد). كتابتها كـ state machine بتضمنها وتخليها قابلة للاختبار. الـ LLM بيُستخدم في اللي
بيجيده: فهم اللغة. وحتى هناك، الـ LLM بيرجّع **كلام العميل كما هو** ("tomorrow", "3 PM") والكود هو اللي بيحسب التاريخ
بالنسبة للـ `now` والـ timezone الخاصة بالبيزنس (Africa/Cairo افتراضياً).

## قرارات الـ Reasoning (Task 2)

| الطلب | الخطوات |
|---|---|
| Book | ناقص بيانات؟ اسأل → اتحقق من التاريخ/الوقت (ماضي/مقفول/خارج المواعيد) → `check_availability` → متاح: `book_appointment` / مش متاح: بدائل |
| Check Availability | `check_availability` → لو متاح اعرض الحجز، لو لا اعرض بدائل |
| Reschedule | `get_customer_bookings` (تحديد/تحقق) → اسأل عن الموعد الجديد → `check_availability` → `reschedule_appointment` |
| Cancel | `get_customer_bookings` (تحقق) → **تأكيد من العميل** → `cancel_appointment` |
| Services | `get_services` (مع فلتر لو سأل عن خدمة بعينها، مثلاً السعر) |
| History | `get_customer_bookings(status="all")` |

## عقد الأدوات (للاتفاق مع كريم)

كل التواريخ `YYYY-MM-DD`، كل الأوقات `HH:MM` (24h). كل أداة بترجع:
`{"success": bool, "data": {...}, "error": null | {"code", "message", "retryable", "details"}}`

| Tool | Input | `data` عند النجاح |
|---|---|---|
| `check_availability` | `service`, `date`, `time?` | `available`, `slots[]` (الأوقات الفاضية في اليوم), `alternatives[{date,time}]` |
| `book_appointment` | `customer_id`, `service`, `date`, `time` | `booking{booking_id, service, date, time, status, customer_id}` |
| `reschedule_appointment` | `customer_id`, `booking_id`, `new_date`, `new_time` | `booking`, `previous{date,time}` |
| `cancel_appointment` | `customer_id`, `booking_id` | `booking` (status = cancelled) |
| `get_services` | `service?` | `services[{name, duration_minutes, price, currency}]` |
| `get_customer_bookings` | `customer_id`, `status = upcoming/past/all` | `bookings[]` مرتبة بالتاريخ |

أكواد الأخطاء المتوقعة: `SLOT_UNAVAILABLE` (مع `details.alternatives`), `BOOKING_NOT_FOUND`, `SERVICE_NOT_FOUND`,
`NOT_CANCELLABLE`، وأي خطأ مؤقت (`TIMEOUT`, `SERVICE_UNAVAILABLE`) لازم يبقى `retryable: true` عشان الـ Agent يعيد المحاولة مرة.
أسماء الخدمات المتفق عليها: `haircut, beard_trim, massage, facial, consultation` (تتغير من `DEFAULT_SERVICE_ALIASES`).
الـ Schemas الكاملة جاهزة للـ Function Calling في `TOOL_DEFINITIONS` (tools.py).

## الربط مع الـ Backend الحقيقي

اكتب كلاس بنفس الـ 6 methods (شوف `BookingBackend` في tools.py) وسلّمه للـ Agent بدل `MockBackend`:
`BookingAgent(my_backend, customer_id=..., preferences=CustomerPreferences(...))`.
`MockBackend` فيه مفاتيح لمحاكاة أي حالة: `busy_slots`, `force_availability`, `fail_next`, `fail_always`.

## استخدام LLM حقيقي

`pip install anthropic` + `export ANTHROPIC_API_KEY=...` → `build_default_extractor()` بيستخدم `LLMExtractor`
(Function Calling إجباري على `extract_request`، موديل من `AGENT_MODEL`، افتراضي `claude-sonnet-5-5`)، وبيرجع تلقائياً للـ
Rule-based لو الـ API وقع. ⚠️ مسار الـ LLM اتختبر بـ client وهمي فقط (مفيش API key/إنترنت وقت التطوير) — جرّبه مرة بمفتاح حقيقي.

## حدود معروفة

- الردود بالإنجليزي (الفهم بيدعم العربي/المصري بكلمات أساسية فقط في الـ Rule-based؛ الـ LLM أقوى هنا).
- الـ Rule-based مش بيفهم كل الصياغات الحرة ("next week", "after Eid").
- ساعات العمل/الأيام المقفولة (الجمعة) افتراضات في `BusinessConfig` — لازم تتأكد منها مع الـ Backend.
