import datetime as dt
import sys
from zoneinfo import ZoneInfo

from agent import BookingAgent, BusinessConfig, MockBackend, RuleBasedExtractor, build_default_extractor

NOW = dt.datetime(2026, 12, 12, 12, 52, tzinfo=ZoneInfo("Africa/Cairo"))


def show(agent, message):
    r = agent.handle_message(message)
    print(f"\n👤 {message}")
    print(f"   🧠 understood : {r.extracted.to_public_dict()}")
    print(f"   🔧 tools      : {' -> '.join(r.tools_used) or '(none - asked / answered directly)'}")
    print("🤖 " + r.text.replace("\n", "\n   "))


def scenario(title, messages, **backend_kwargs):
    print("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)
    backend = MockBackend(clock=lambda: NOW, **backend_kwargs)
    agent = BookingAgent(backend, extractor=RuleBasedExtractor(), clock=lambda: NOW)
    for m in messages:
        show(agent, m)


def main():
    if "--chat" in sys.argv:
        cfg = BusinessConfig()
        agent = BookingAgent(MockBackend(), extractor=build_default_extractor(cfg.timezone), config=cfg)
        print("Type a message (Ctrl-C to quit)")
        while True:
            show(agent, input("\n> "))

    scenario("1) Slot is free: check -> book", ["Can I book a haircut tomorrow at 3 PM?"])
    scenario("2) Slot is taken: check -> alternatives -> customer picks one -> book",
             ["Can I book a haircut tomorrow at 3 PM?", "the second one"], busy_slots={("2026-12-13", "15:00")})
    scenario("3) Missing info + conversation memory",
             ["I want to book a haircut.", "Tomorrow at 3 PM"])
    scenario("4) Cancel: verify booking -> confirm -> cancel", ["I want to cancel my appointment", "yes"])
    scenario("5) Reschedule: verify booking -> check new slot -> move",
             ["Please move my haircut to Tuesday at 4 PM"])
    scenario("6) Errors: invalid date, closed day, tool outage",
             ["book a haircut on February 30 at 3 PM", "ok, Friday then", "forget it, Sunday at 3 PM"],
             fail_always={"check_availability"})
    scenario("7) Info + Arabic", ["What services do you offer?", "عايز احجز مساج بكرة الساعة 2"])


if __name__ == "__main__":
    main()
