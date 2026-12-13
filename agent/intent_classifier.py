from __future__ import annotations

import datetime as dt
import json
import os
import re
from enum import Enum
from typing import Any, Literal, Optional, Protocol

from pydantic import BaseModel

from . import prompts


class Intent(str, Enum):
    BOOK = "book_appointment"
    CHECK_AVAILABILITY = "check_availability"
    RESCHEDULE = "reschedule_appointment"
    CANCEL = "cancel_appointment"
    GET_SERVICES = "get_services"
    GET_HISTORY = "get_booking_history"
    UNKNOWN = "unknown"


class ExtractedRequest(BaseModel):
    intent: Intent = Intent.UNKNOWN
    service: Optional[str] = None
    date: Optional[dt.date] = None
    time: Optional[dt.time] = None
    booking_id: Optional[str] = None
    date_error: Optional[str] = None
    time_error: Optional[str] = None
    dialog_act: Optional[Literal["confirm", "deny"]] = None
    choice_index: Optional[int] = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent.value,
            "service": self.service,
            "date": self.date.isoformat() if self.date else None,
            "time": self.time.strftime("%H:%M") if self.time else None,
        }

    @property
    def has_slot_info(self) -> bool:
        return any([self.service, self.date, self.time, self.booking_id, self.date_error, self.time_error])


class IntentExtractor(Protocol):
    def extract(self, text: str, now: dt.datetime, context: Optional[dict[str, Any]] = None) -> ExtractedRequest: ...


DEFAULT_SERVICE_ALIASES: dict[str, list[str]] = {
    "haircut": ["haircut", "hair cut", "hair-cut", "cut my hair", "hair trim", "قص شعر", "قصة شعر", "قصه شعر", "حلاقة", "حلاقه"],
    "hair_styling": ["hair styling", "styling", "blow dry", "blow-dry"],
    "beard_trim": ["beard trim", "beard", "shave", "shaving", "دقن", "ذقن"],
    "massage": ["massage", "مساج"],
    "facial": ["facial", "face treatment", "فيشل", "تنظيف بشرة", "تنضيف بشرة"],
    "consultation": ["consultation", "consult", "استشارة", "استشاره", "كشف"],
}

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
_WEEKDAY_RE = "|".join(WEEKDAYS)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_ARABIC_DIGITS).lower()).strip()


def _infer_year(month: int, day: int, today: dt.date) -> dt.date:
    candidate = dt.date(today.year, month, day)
    if candidate < today:
        candidate = dt.date(today.year + 1, month, day)
    return candidate


def parse_date(text: str, today: dt.date) -> tuple[Optional[dt.date], Optional[str]]:
    t = normalize(text)

    if m := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3])), None
        except ValueError:
            return None, "invalid_date"

    if m := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t):
        d, mo = int(m[1]), int(m[2])
        if mo > 12 >= d:
            d, mo = mo, d
        try:
            if m[3]:
                y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
                return dt.date(y, mo, d), None
            return _infer_year(mo, d, today), None
        except ValueError:
            return None, "invalid_date"

    month_day = re.search(
        rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_RE})|({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?)\b(?:,?\s+(\d{{4}}))?", t)
    if month_day:
        day = int(month_day[1] or month_day[4])
        month = MONTHS[month_day[2] or month_day[3]]
        try:
            if month_day[5]:
                return dt.date(int(month_day[5]), month, day), None
            return _infer_year(month, day, today), None
        except ValueError:
            return None, "invalid_date"

    if re.search(r"day after tomorrow|بعد بكر[ةه]|بعد غد", t):
        return today + dt.timedelta(days=2), None
    if re.search(r"\btomorrow\b|\btmrw\b|بكر[ةه]|غدا|غداً", t):
        return today + dt.timedelta(days=1), None
    if re.search(r"\btoday\b|\btonight\b|النهارد[ةه]|اليوم", t):
        return today, None
    if m := re.search(r"\bin (\d{1,3}) days?\b", t):
        return today + dt.timedelta(days=int(m[1])), None

    if m := re.search(r"\b(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", t):
        day = int(m[1])
        try:
            cand = dt.date(today.year, today.month, day)
            if cand < today:
                ny, nm = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
                cand = dt.date(ny, nm, day)
            return cand, None
        except ValueError:
            return None, "invalid_date"

    if m := re.search(rf"\b(next\s+)?({_WEEKDAY_RE})\b", t):
        delta = (WEEKDAYS[m[2]] - today.weekday()) % 7
        if m[1] and delta == 0:
            delta = 7
        return today + dt.timedelta(days=delta), None

    return None, None


_PM_WORDS = r"afternoon|evening|tonight|مساء|مساءً|العصر|بعد الظهر|بالليل"
_AM_WORDS = r"morning|صباح|الصبح|صباحا|صباحاً"


def parse_time(text: str) -> tuple[Optional[dt.time], Optional[str]]:
    t = normalize(text)
    t = re.sub(r"\b\d{4}-\d{1,2}-\d{1,2}\b", " ", t)
    t = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", t)
    pm_word = bool(re.search(_PM_WORDS, t))
    am_word = bool(re.search(_AM_WORDS, t))

    def build(h: int, mi: int, mer: Optional[str]) -> tuple[Optional[dt.time], Optional[str]]:
        if mi > 59:
            return None, "invalid_time"
        if mer:
            if not 1 <= h <= 12:
                return None, "invalid_time"
            h = h % 12 + (12 if mer == "p" else 0)
        else:
            if h > 23:
                return None, "invalid_time"
            if h <= 12 and (pm_word or am_word):
                if pm_word and h < 12:
                    h += 12
                elif am_word and h == 12:
                    h = 0
            elif 1 <= h <= 7 and not t_match_src[0].lstrip().startswith("0"):
                h += 12
        return dt.time(h, mi), None

    t_match_src = [""]
    if m := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a|p)\.?m\.?(?![a-z])", t):
        t_match_src[0] = m[0]
        return build(int(m[1]), int(m[2] or 0), m[3])
    if m := re.search(r"\b(\d{1,2}):(\d{2})\b", t):
        t_match_src[0] = m[0]
        return build(int(m[1]), int(m[2]), None)
    if m := re.search(rf"(?:\bat|\bالساعة|\bعند|\bحوالي)\s+(\d{{1,2}})\b(?!\s*(?:{_MONTH_RE}|st|nd|rd|th|/|-)\b)", t):
        t_match_src[0] = m[0]
        return build(int(m[1]), 0, None)
    if m := re.search(r"\b(\d{1,2})\s*o'?clock\b", t):
        t_match_src[0] = m[0]
        return build(int(m[1]), 0, None)
    if re.search(r"\bnoon\b|\bmidday\b|الضهر|الظهر", t) and not pm_word:
        return dt.time(12, 0), None
    return None, None


_CANCEL = re.compile(r"\b(cancel\w*|call off)\b|الغ[يى]|إلغاء|الغاء|ألغ[يى]|الغي")
_RESCHEDULE = re.compile(
    r"\bre-?schedul\w*|\bpostpone\w*|\bmove (my|the|it|this)\b|\bchange (my|the) (appointment|booking|time|date)\b"
    r"|\bshift (my|the)\b|\bpush (my|it)\b|غير (ال)?موعد|تغيير (ال)?موعد|عدل|أجل|اجل|تأجيل|نقل")
_HISTORY = re.compile(
    r"\b(booking|appointment)s? (history|record)s?\b|\b(my|past|previous|upcoming|all) (bookings|appointments)\b"
    r"|\b(show|list|view|see) (me )?my (bookings?|appointments?)\b|\bwhat (appointments?|bookings?) do i have\b|\bhistory\b"
    r"|حجوزاتي|مواعيدي|سجل")
_SERVICES = re.compile(
    r"\b(what|which) services?\b|\bservices? (list|do you|you (offer|provide)|menu|info)|\byour services\b|\b(list|show|see) (me )?(all |your |the )?services\b"
    r"|\bprice list\b|\bhow much\b|\bprices?\b|\bcost\b|\bwhat do you (offer|do|provide)\b|\bmenu\b|\bservices\b"
    r"|الخدمات|خدمات|سعر|اسعار|أسعار|بكام")
_AVAILABILITY = re.compile(
    r"\bavailab\w*|\bfree (slot|time|spot)s?\b|\bopen (slot|spot|time)s?\b|\bany (slot|opening|time)s?\b|\bis there\b"
    r"|\bdo you have\b.*\b(slot|time|opening|free)\b|\bwhen can i\b|متاح|متاحة|فاضي|فاضى")
_BOOK = re.compile(
    r"\b(book|reserve|schedule|appointment)\b|\bmake an? appointment\b|احجز|أحجز|حجز|عايز موعد|عاوز موعد|اريد موعد|أريد موعد|موعد")
_WANT = re.compile(r"\b(want|need|would like|looking for|can i get|could i get|can i have|get me|i'?d like)\b|عايز|عاوز|محتاج|أريد|اريد")
_CONFIRM = re.compile(r"^(yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|try again|retry|go ahead|please do|do it|that works|sounds good|perfect|correct|right|تمام|ايوه|أيوه|اه|آه|نعم|موافق|أكد|اكد)\b")
_DENY = re.compile(r"^(no|nope|nah|never ?mind|stop|don'?t|do not|لا|لأ|مش عايز|خلاص)\b")
_BOOKING_ID = re.compile(r"\bbk[-_ ]?(\d{3,})\b")
_ORDINALS = [
    (re.compile(r"\b(first|1st)\b|الأول|الاول|الاولى"), 1),
    (re.compile(r"\b(second|2nd)\b|الثاني|التاني|الثانية"), 2),
    (re.compile(r"\b(third|3rd)\b|الثالث|التالت"), 3),
    (re.compile(r"\b(last)\b|الأخير|الاخير"), -1),
]
_BARE_NUMBER = re.compile(r"^(?:option |number |#)?([1-5])$")


class RuleBasedExtractor:
    def __init__(self, service_aliases: Optional[dict[str, list[str]]] = None):
        self.service_aliases = service_aliases or DEFAULT_SERVICE_ALIASES


    def find_service(self, t: str) -> Optional[str]:
        best: tuple[int, Optional[str]] = (0, None)
        for canonical, aliases in self.service_aliases.items():
            for alias in aliases:
                pattern = rf"(?<![a-z]){re.escape(alias)}s?(?![a-z])" if alias.isascii() else re.escape(alias)
                if re.search(pattern, t) and len(alias) > best[0]:
                    best = (len(alias), canonical)
        return best[1]

    def detect_intent(self, t: str, service: Optional[str], has_when: bool) -> Intent:
        if _CANCEL.search(t):
            return Intent.CANCEL
        if _RESCHEDULE.search(t):
            return Intent.RESCHEDULE
        if _HISTORY.search(t):
            return Intent.GET_HISTORY
        if _SERVICES.search(t):
            return Intent.GET_SERVICES
        if _AVAILABILITY.search(t):
            return Intent.CHECK_AVAILABILITY
        if _BOOK.search(t):
            return Intent.BOOK
        if service and (_WANT.search(t) or has_when):
            return Intent.BOOK
        return Intent.UNKNOWN


    def extract(self, text: str, now: dt.datetime, context: Optional[dict[str, Any]] = None) -> ExtractedRequest:
        t = normalize(text)
        service = self.find_service(t)
        booking_id = None
        if m := _BOOKING_ID.search(t):
            booking_id = f"BK-{m[1]}"


        provisional_date, _ = parse_date(t, now.date())
        provisional_time, _ = parse_time(t)
        intent = self.detect_intent(t, service, bool(provisional_date or provisional_time))


        slot_text = t
        if intent is Intent.RESCHEDULE and (tail := re.split(r"\bto\b", t)[-1]) != t:
            d2, _ = parse_date(tail, now.date())
            t2, _ = parse_time(tail)
            if d2 or t2:
                slot_text = tail

        date, date_err = parse_date(slot_text, now.date())
        time, time_err = parse_time(slot_text)
        if intent in (Intent.GET_SERVICES, Intent.GET_HISTORY):
            date = time = None
            date_err = time_err = None

        dialog_act = None
        if _CONFIRM.search(t):
            dialog_act = "confirm"
        elif _DENY.search(t):
            dialog_act = "deny"
        choice = None
        if intent is Intent.UNKNOWN:
            if m := _BARE_NUMBER.match(t):
                choice = int(m[1])
            else:
                for pattern, idx in _ORDINALS:
                    if pattern.search(t):
                        choice = idx
                        break

        return ExtractedRequest(intent=intent, service=service, date=date, time=time, booking_id=booking_id,
                                date_error=date_err, time_error=time_err, dialog_act=dialog_act, choice_index=choice)


class LLMExtractor:

    def __init__(self, client: Any = None, model: Optional[str] = None, fallback: Optional[RuleBasedExtractor] = None,
                 timezone: str = "Africa/Cairo"):
        self.fallback = fallback or RuleBasedExtractor()
        self.model = model or os.getenv("AGENT_MODEL", "claude-sonnet-5-5")
        self.timezone = timezone
        self.client = client if client is not None else self._default_client()
        self.last_used_fallback = False

    @staticmethod
    def _default_client() -> Any:
        import anthropic
        return anthropic.Anthropic()

    def extract(self, text: str, now: dt.datetime, context: Optional[dict[str, Any]] = None) -> ExtractedRequest:
        self.last_used_fallback = False
        try:
            system = prompts.EXTRACTION_SYSTEM_PROMPT.format(
                now=prompts.now_str(now), timezone=self.timezone,
                services=", ".join(self.fallback.service_aliases), context=json.dumps(context or {}, default=str))
            response = self.client.messages.create(
                model=self.model, max_tokens=400, system=system,
                messages=[{"role": "user", "content": text}],
                tools=[prompts.EXTRACT_TOOL], tool_choice={"type": "tool", "name": "extract_request"})
            block = next(b for b in response.content if getattr(b, "type", None) == "tool_use")
            return self._to_request(dict(block.input), now)
        except Exception:
            self.last_used_fallback = True
            return self.fallback.extract(text, now, context)

    def _to_request(self, raw: dict[str, Any], now: dt.datetime) -> ExtractedRequest:
        date = time = None
        date_err = time_err = None
        if raw.get("date_text"):
            date, date_err = parse_date(raw["date_text"], now.date())
        if raw.get("time_text"):
            time, time_err = parse_time(raw["time_text"])
            if time is None and time_err is None and re.fullmatch(r"\d{1,2}", raw["time_text"].strip()):
                time, time_err = parse_time("at " + raw["time_text"])
        service = raw.get("service")
        if service not in self.fallback.service_aliases:
            service = None
        return ExtractedRequest(
            intent=Intent(raw.get("intent", "unknown")), service=service, date=date, time=time,
            booking_id=raw.get("booking_id"), date_error=date_err, time_error=time_err,
            dialog_act=raw.get("dialog_act"), choice_index=raw.get("choice_index"))


def build_default_extractor(timezone: str = "Africa/Cairo") -> IntentExtractor:
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            return LLMExtractor(timezone=timezone)
        except Exception:
            pass
    return RuleBasedExtractor()
