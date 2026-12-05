"""Synthetic demo data. Every person here is fictional.

Runs automatically on first boot when SEED_DEMO=1 (default) and the users
table is empty. Re-seed locally with:  flask --app api/index.py seed --reset
"""
import random
from datetime import timedelta

from .extensions import db
from .models import (Block, City, Consent, DatePlan, Event, Like, Match, Message, Payment, Perk,
                     PerkCode, Report, TrustedContact, User, Venue, utcnow)
from .services.location import CITY_AREAS, snap
from .services.safety import scan_message

WOMEN = ["Ananya", "Sneha", "Kavya", "Ishita", "Meghana", "Riya", "Divya", "Pooja", "Shruti", "Aditi",
         "Nandini", "Tanvi", "Harini", "Lavanya", "Sana", "Fatima", "Bhavana", "Roshni"]
MEN = ["Kabir", "Rohan", "Aditya", "Karthik", "Varun", "Siddharth", "Nikhil", "Rakesh", "Dev", "Ishaan",
       "Manish", "Pranav", "Harsh", "Akash", "Tarun", "Yash", "Imran", "Joseph", "Abhishek", "Naveen"]
COLLEGES = ["PES University", "RV College of Engineering", "BMS College of Engineering", "JNTU Hyderabad",
            "CBIT Hyderabad", "VIT Vellore", "SRM Chennai", "NIT Warangal", "MIT Manipal", "Osmania University"]
JOBS = [("Software engineer", "Product company"), ("Associate engineer", "IT services"), ("Data analyst", "Fintech"),
        ("QA engineer", "IT services"), ("Product analyst", "Startup"), ("Cloud engineer", "Product company"),
        ("Business analyst", "Consulting"), ("UX designer", "Startup"), ("Security analyst", "Bank"),
        ("ML engineer", "Product company")]
PROMPTS = [
    ("A perfect Sunday looks like", ["Filter coffee, a long walk, then a new biryani spot.", "Sleeping in, then a board-game café with friends.",
                                     "An early trek and a very long lunch.", "Cooking something ambitious and failing gracefully."]),
    ("I'm looking for someone who", ["Texts back like a human and plans the second date.", "Laughs at my terrible puns.",
                                     "Can sit in comfortable silence.", "Is kind to waiters and cab drivers."]),
    ("My most controversial opinion", ["Dosa is better at night.", "Pineapple belongs on pizza.", "Meetings should be emails.",
                                       "Monsoon is the best season, no debate."]),
    ("Two truths and a lie", ["I've seen 40 sunrises from hilltops, I can solve a Rubik's cube, I hate chai.",
                              "I was a state-level chess player, I've never been on a plane, I sing badly."]),
]
LANGS = ["English", "Hindi", "Telugu", "Kannada", "Tamil", "Malayalam", "Bengali", "Marathi"]
AVAIL = ["Weekday evenings", "Weekends", "Late nights", "Rotational shifts"]
LIFE = ["Vegetarian", "Non-vegetarian", "Doesn't smoke", "Smokes", "Drinks socially", "Doesn't drink", "Gym regular", "Wants kids someday"]
PALETTE = [("#2F7D6D", "linear-gradient(160deg,#9CC9BE,#2E6A5F)"), ("#7A5C9E", "linear-gradient(160deg,#B9A3D6,#5E4685)"),
           ("#9A6B2F", "linear-gradient(160deg,#E2C08F,#8A5A1E)"), ("#3D4FA8", "linear-gradient(160deg,#A9B4EA,#3B4891)"),
           ("#8C4A5E", "linear-gradient(160deg,#DDA6B6,#7E3A50)"), ("#476B8F", "linear-gradient(160deg,#A7C3DE,#3D5F82)"),
           ("#5F7F3A", "linear-gradient(160deg,#C1D69E,#55742F)")]


def _make(rng, i, name, gender, city, **over):
    area = rng.choice(list(CITY_AREAS[city]))
    gx, gy = snap(city, area)
    job = rng.choice(JOBS)
    col, photo = PALETTE[i % len(PALETTE)]
    langs = ["English"] + rng.sample(LANGS[1:], k=rng.randint(1, 2))
    u = User(
        elitmus_id=f"E{rng.choice([20, 21, 22, 23])}{i:05d}", name=name, email=f"{name.lower()}{i}@example.com",
        age=rng.randint(22, 28), college=rng.choice(COLLEGES), batch=rng.choice([2020, 2021, 2022, 2023]),
        gender=gender, interested_in=["man"] if gender == "woman" else ["woman"],
        city=city, area=area, grid_x=gx, grid_y=gy, job_title=job[0], company_type=job[1],
        intent=rng.choice(["exploring", "dating", "dating", "long_term", "long_term", "marriage"]),
        prompts=[{"q": q, "a": rng.choice(a)} for q, a in rng.sample(PROMPTS, k=2)],
        languages=langs, availability=rng.sample(AVAIL, k=rng.randint(1, 2)),
        relocate=rng.choice(["no", "maybe", "yes"]), family=rng.choice(["not_yet", "later", "early"]),
        lifestyle=rng.sample(LIFE, k=3), avatar_color=col, photo_color=photo,
        liveness_verified=rng.random() > 0.15, work_verified=rng.random() > 0.5,
        open_this_week=rng.random() > 0.6, messages_first="either", onboarding_step="done", is_demo=True,
    )
    for k, v in over.items():
        setattr(u, k, v)
    db.session.add(u)
    return u


def seed(reset=False):
    if reset:
        db.drop_all()
        db.create_all()
    if User.query.first():
        return False
    rng = random.Random(42)
    now = utcnow()

    # --- the two demo protagonists (log in as them) ---
    gx, gy = snap("Hyderabad", "Gachibowli")
    priya = User(elitmus_id="E2200101", name="Priya", email="priya.k@example.com", age=24, college="CBIT Hyderabad",
                 batch=2022, gender="woman", interested_in=["man"], city="Hyderabad", area="Gachibowli", grid_x=gx, grid_y=gy,
                 job_title="Software engineer", company_type="Product company", intent="dating",
                 prompts=[{"q": "A perfect Sunday looks like", "a": "Long walk at KBR Park, then trying a new café."},
                          {"q": "I'm looking for someone who", "a": "Is curious about everything and plans the second date."}],
                 languages=["English", "Hindi", "Bengali"], availability=["Weekends"], relocate="maybe", family="later",
                 lifestyle=["Vegetarian", "Doesn't smoke", "Drinks socially"], dealbreakers=["Smoking"],
                 avatar_color="#7A5C9E", photo_color="linear-gradient(160deg,#B9A3D6,#5E4685)",
                 liveness_verified=True, messages_first="me", onboarding_step="done", is_demo=True)
    gx2, gy2 = snap("Hyderabad", "Jubilee Hills")
    arjun = User(elitmus_id="E2100417", name="Arjun", email="arjun.r@example.com", age=25, college="NIT Warangal",
                 batch=2021, gender="man", interested_in=["woman"], city="Hyderabad", area="Jubilee Hills", grid_x=gx2, grid_y=gy2,
                 job_title="Software engineer", company_type="Product company", intent="long_term",
                 prompts=[{"q": "A perfect Sunday looks like", "a": "Filter coffee, a long walk at KBR Park, then a new biryani spot."},
                          {"q": "I'm looking for someone who", "a": "Texts back like a human and plans the second date."}],
                 languages=["English", "Hindi", "Telugu"], availability=["Weekends"], relocate="maybe", family="later",
                 lifestyle=["Vegetarian", "Doesn't smoke", "Drinks socially"], avatar_color="#2F7D6D",
                 photo_color="linear-gradient(160deg,#9CC9BE,#2E6A5F)", liveness_verified=True, work_verified=True,
                 open_this_week=True, onboarding_step="done", is_demo=True)
    db.session.add_all([priya, arjun])

    staff = User(elitmus_id="STAFF01", name="Meera", email="meera@covalent.example", age=30, college="—", batch=2018,
                 gender="woman", interested_in=[], role="admin", city="Hyderabad", onboarding_step="done", is_demo=True,
                 liveness_verified=True, avatar_color="#3D4FA8")
    db.session.add(staff)

    # --- synthetic pool ---
    pool = []
    for i, n in enumerate(WOMEN):
        pool.append(_make(rng, i + 10, n, "woman", "Hyderabad" if i % 2 == 0 else "Bengaluru"))
    for i, n in enumerate(MEN):
        pool.append(_make(rng, i + 40, n, "man", "Hyderabad" if i % 3 != 2 else "Bengaluru"))
    sam = _make(rng, 99, "Sam", "nonbinary", "Bengaluru", interested_in=["woman", "man", "nonbinary"])
    pool.append(sam)
    db.session.flush()
    by = {u.name: u for u in pool}

    # Make sure Priya's first picks look good: a few Hyderabad men share her habits.
    for n in ["Kabir", "Rohan", "Karthik", "Siddharth"]:
        by[n].city = "Hyderabad"; by[n].lifestyle = ["Vegetarian", "Doesn't smoke", "Drinks socially"]
        by[n].availability = ["Weekends"]; by[n].intent = "dating"
    # One colleague from Priya's batch — must never appear in her picks.
    by["Varun"].college, by["Varun"].batch, by["Varun"].city = priya.college, priya.batch, "Hyderabad"

    for c in ["profile", "safety", "personalise", "perks"]:
        for u in (priya, arjun):
            db.session.add(Consent(user_id=u.id, purpose=c, granted=True))

    # --- Priya <-> Arjun: a good match with a date plan ---
    m1 = Match(a_id=priya.id, b_id=arjun.id, starter_id=priya.id, created_at=now - timedelta(days=3))
    db.session.add(m1); db.session.flush()
    convo = [(priya, "KBR Park walks are underrated. Which biryani spot is next on your list?", 50),
             (arjun, "Finally someone who gets it! Thinking of the one near Jubilee Hills check post.", 46),
             (priya, "I've heard good things. Are you free this weekend?", 30),
             (arjun, "Saturday works! Garden café near KBR Park at 5?", 2)]
    for who, text, hrs in convo:
        db.session.add(Message(match_id=m1.id, sender_id=who.id, body=text, created_at=now - timedelta(hours=hrs)))
    m1.last_message_at = now - timedelta(hours=2)

    # --- Priya <-> Sameer-like scammer: shows the scam nudge ---
    scammer = _make(rng, 120, "Rakshit", "man", "Hyderabad", liveness_verified=True, work_verified=False,
                    intent="dating", created_at=now - timedelta(days=6))
    db.session.flush()
    m2 = Match(a_id=priya.id, b_id=scammer.id, starter_id=priya.id, created_at=now - timedelta(days=1))
    db.session.add(m2); db.session.flush()
    for who, text, hrs in [(priya, "Hi! Your trek photos look amazing.", 20),
                           (scammer, "Thanks! Btw my friend runs a crypto trading group, you can double money in a week. "
                                     "Send ₹2,000 on UPI and I'll add you", 1)]:
        db.session.add(Message(match_id=m2.id, sender_id=who.id, body=text, flags=scan_message(text),
                               created_at=now - timedelta(hours=hrs)))
    m2.last_message_at = now - timedelta(hours=1)

    # --- a fresh match waiting for Priya, expiring soon ---
    m3 = Match(a_id=by["Dev"].id, b_id=priya.id, starter_id=priya.id, created_at=now - timedelta(days=5),
               expires_at=now + timedelta(days=2))
    db.session.add(m3)

    # --- people who already like Priya ---
    for n, note in [("Aditya", "Bengali too! Kolkata or Hyderabad biryani?"), ("Nikhil", None),
                    ("Pranav", "Your Sunday sounds like mine."), ("Imran", None)]:
        by[n].city = "Hyderabad"
        if "Bengali" not in by[n].languages and n == "Aditya":
            by[n].languages = by[n].languages + ["Bengali"]
        db.session.add(Like(from_id=by[n].id, to_id=priya.id, note=note, prompt_index=0 if note else None))

    # --- trusted contact ---
    db.session.add(TrustedContact(user_id=priya.id, name="Ananya", relation="Roommate"))

    # --- perks, venues, events, cities ---
    perks = [
        Perk(partner="Movie night", category="events", icon="film", title="₹150 off 2 tickets",
             description="Any show at partner cinemas. Monthly Plus credit.", plus_only=True, value_inr=150),
        Perk(partner="First-date café", category="dates", icon="coffee", title="Free dessert for two",
             description="Unlocks when you both accept a date plan.", requires_date=True, value_inr=180),
        Perk(partner="Pottery studio", category="dates", icon="palette", title="Couple workshop at 30% off",
             description="Weekend slots. Book through the studio with your code.", plus_only=True, value_inr=600, status="review"),
        Perk(partner="Safe ride home", category="safety", icon="car", title="₹100 ride credit",
             description="On nights you have a confirmed date.", requires_date=True, value_inr=100),
        Perk(partner="Covalent Run Club", category="events", icon="run", title="Free court and coffee",
             description="Sunday mornings with verified members.", value_inr=150),
        Perk(partner="Board-game café", category="dates", icon="users", title="20% off for two",
             description="Weekday evenings. Plus members.", plus_only=True, value_inr=200),
    ]
    db.session.add_all(perks); db.session.flush()
    venues = [
        Venue(city="Hyderabad", name="Garden café near KBR Park", area="Jubilee Hills", notes="Busy in the evening · near metro", perk_id=perks[1].id),
        Venue(city="Hyderabad", name="Board-game café", area="Madhapur", notes="Good for a first meeting", perk_id=perks[5].id),
        Venue(city="Hyderabad", name="Lakeside bookstore café", area="Gachibowli", notes="Quiet, well lit, open late"),
        Venue(city="Bengaluru", name="Garden café, 12th Main", area="Indiranagar", notes="Busy on weekends · near metro", perk_id=perks[1].id),
        Venue(city="Bengaluru", name="Board-game café", area="Koramangala", notes="Good for a first meeting", perk_id=perks[5].id),
        Venue(city="Bengaluru", name="Rooftop café", area="HSR Layout", notes="Open air, well lit"),
    ]
    db.session.add_all(venues); db.session.flush()

    plan = DatePlan(match_id=m1.id, proposer_id=arjun.id, when=(now + timedelta(days=2)).replace(hour=11, minute=30, second=0, microsecond=0),
                    venue_id=venues[0].id, status="proposed")
    db.session.add(plan)

    nxt = now + timedelta(days=1)
    db.session.add_all([
        Event(city="Hyderabad", title="Covalent Premiere Night", kind="premiere", starts_at=nxt.replace(hour=15, minute=0) + timedelta(days=1), place="Partner cinema, Hitec City", price_inr=299, capacity=120),
        Event(city="Hyderabad", title="Class of 2022 mixer", kind="mixer", starts_at=nxt.replace(hour=12, minute=30) + timedelta(days=2), place="Rooftop café, Jubilee Hills", price_inr=349, capacity=80),
        Event(city="Hyderabad", title="Sunday run club", kind="club", starts_at=nxt.replace(hour=1, minute=0) + timedelta(days=3), place="Gachibowli stadium", price_inr=0, capacity=60, balanced=False),
        Event(city="Bengaluru", title="Covalent Premiere Night", kind="premiere", starts_at=nxt.replace(hour=15, minute=0) + timedelta(days=1), place="Partner cinema, Koramangala", price_inr=299, capacity=120),
        Event(city="Bengaluru", title="Double-date board games", kind="double", starts_at=nxt.replace(hour=13, minute=0) + timedelta(days=2), place="Board-game café, Koramangala", price_inr=249, capacity=40),
    ])
    db.session.add_all([City(name="Bengaluru", phase="live", target_women_pct=40), City(name="Hyderabad", phase="live", target_women_pct=40),
                        City(name="Pune", phase="opening", opens_on="15 Jan", target_women_pct=35),
                        City(name="Chennai", phase="waitlist", target_women_pct=35)])

    # --- moderation queue ---
    reports = [
        Report(reporter_id=priya.id, reported_id=scammer.id, match_id=m2.id, reason="scam", severity="High",
               details="Asked me to send money for a crypto group.", created_at=now - timedelta(minutes=72)),
        Report(reporter_id=None, reported_id=scammer.id, match_id=m2.id, reason="scam", severity="High", source="auto",
               details="Auto-flag: money + investment pattern in first messages.", created_at=now - timedelta(minutes=60)),
        Report(reporter_id=by["Ananya"].id, reported_id=by["Tarun"].id, reason="ncii", severity="Critical",
               details="Threatened to share private photos.", created_at=now - timedelta(minutes=41)),
        Report(reporter_id=by["Kavya"].id, reported_id=by["Yash"].id, reason="harass", severity="High",
               details="Repeated abusive messages after I unmatched.", created_at=now - timedelta(hours=3), status="in_review"),
        Report(reporter_id=by["Rohan"].id, reported_id=by["Fatima"].id, reason="fake", severity="Medium",
               details="Photos look AI-generated.", created_at=now - timedelta(hours=5)),
        Report(reporter_id=None, reported_id=by["Joseph"].id, reason="other", severity="Low", source="auto",
               details="Auto-flag: phone number in bio.", created_at=now - timedelta(hours=9)),
    ]
    db.session.add_all(reports)

    # --- some perk redemptions & payments for the partner dashboard ---
    for _ in range(40):
        p = rng.choice(perks[:2] + perks[3:5])
        db.session.add(PerkCode(perk_id=p.id, user_id=rng.choice(pool).id, redeemed=rng.random() > 0.6,
                                created_at=now - timedelta(days=rng.randint(0, 20))))
    for u in rng.sample(pool, 6):
        db.session.add(Payment(user_id=u.id, product="monthly", amount_inr=249, status="paid", autorenew=True,
                               renews_at=now + timedelta(days=20)))
        u.plus_until = now + timedelta(days=20)

    db.session.commit()
    return True
