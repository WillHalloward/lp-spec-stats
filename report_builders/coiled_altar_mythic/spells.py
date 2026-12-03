"""Names the Mythic page keys off. Names, not ids: the report's own ability
table resolves them, so a patch that re-issues ids does not break the build.

Several names cover more than one id (a cast, its damage and a debuff share a
name), so the analysis always narrows by event type as well as by name.
"""

ENCOUNTER_ID = 3429

PHASES = {1: "P1", 2: "P2", 3: "INT", 4: "P3"}

# --- spinning axes ----------------------------------------------------------
AXE = "Axegrinder"
# Ticks land every 0.25s while you stand in an axe; a gap longer than this
# starts a new axe (the tick-gap histogram has 6009 gaps at 0.25s, 265 at 0.5s
# and a long flat tail after 0.75s).
AXE_BOUT_GAP_MS = 750
# Time-in-phase buckets for the night's exposure curve. Axes pile up through
# stage one, so a later second of the phase is worth more ticks than an early
# one and a raw per-minute rate would just track how long the pull lasted.
AXE_BUCKET_MS = 10_000
# A pull's stage needs this many raid-minutes alive before its rate is drawn or
# trended: a pull that wiped two seconds into stage two has no rate worth reading.
AXE_MIN_ALIVE_MIN = 5

# --- orbs -------------------------------------------------------------------
GREEN = "Volatile Venom"  # carrying a normal orb
PURPLE = "Mutagenic Venom"  # carrying a Virulent Mutation
RUPTURE = "Venom Rupture"
DELUGE = "Toxic Deluge"
# An explosion this close to a Toxic Deluge cast is a Mutation left on the
# ground (it blows on the cast), not one carried into another orb.
DELUGE_GRACE_MS = 1500
# A Virulent Mutation touching another orb puts 20 Rupture stacks on everyone at
# once. A Sever never adds more than 10 (the push at the end of P1), so any
# single jump of this many stacks is an explosion.
EXPLOSION_STACKS = 15
# Holders counted around an explosion: anyone carrying a purple, or who put
# one down, this long before it went off.
EXPLOSION_HOLD_MS = 3000

# Orbs on the ground come from the spawner actors' casts (one per orb, with
# x/y): on a Deluge, and wherever a carry ends. Fetched by sourceID.
ORB_ACTORS = {"Coalesced Venom Stalker": "green", "Virulent Mutation": "purple"}
# A carried orb is in contact inside this. At explosions a carried purple sits
# 4-6 yd from a ground orb (contact happens on the way in, so it never gets
# nearer); at quiet moments that band holds only ~6% of the time.
ORB_TOUCH_YD = 6.0
# A contact is fresh if the pair was further apart than ORB_TOUCH_YD this long
# before the explosion, or one of the two was not there yet.
ORB_FRESH_MS = 700
# ...and "further apart" means beyond this. Contact can read a little over
# 6 yd once positions lag (26 Nov pull 25 on POV: 6.0 yd), but a pair already
# inside 6 yd 0.7s before was not this moment's contact.
ORB_FRESH_YD = 6.0
# An orb put down (a carry ending) inside another player's carried purple
# detonates: a green at once (19-51ms), a purple after about a second
# (984-1538ms; seen on POV, 26 Nov pull 11). Two carried purples overlapping
# do not. A placement counts this long before the explosion.
ORB_PLACED_MS = 1700
# A carry that ends this soon before the explosion (the contact ended it) or
# starts this soon before/at it (a Demonic Gateway picks orbs up on the way)
# still counts as carried. Both seen on POV, 26 Nov pulls 26 and 32.
CARRY_EDGE_MS = 150
# Measured over 19-29 Nov with false_rate.py: quiet stage-one 0.7s windows
# with a purple carried that still show a contact. 5.5% once double-logged
# purples are dropped (8.9% with them, same script; the earlier hand
# measurement said 10.1%). Every POV-checked contact matches. The page quotes
# it; re-measure if the contact rules change.
CONTACT_FALSE_RATE = 0.055
# A pickup takes the nearest live orb of its colour within this.
ORB_PICKUP_YD = 6.0
# A frontal's orbs are the ones in a cone from Zul'jan through its tank (his
# position comes from the raid's hits on him), nearest the centre line first,
# never further than FRONTAL_REACH_YD from him. 0 falls back to nearest the tank.
FRONTAL_HALF_ANGLE = 45.0
FRONTAL_REACH_YD = 40.0
# A carrier's position counts up to this long after the explosion too: a
# Demonic Gateway is a jump, and interpolation trails it (26 Nov pull 28 on
# POV: 6.9 yd at the explosion, 5.9 yd 0.1s later).
POS_LEAD_MS = 100
# Two position samples further apart than this speed allows are a jump (a
# Demonic Gateway, a blink, Alter Time), and orbs along the line between them
# count: on POV, 22 Nov pull 10 (Alter Time back across a green) and pull 14
# (gateway past a green) both set an orb off on the way.
JUMP_YD_PER_S = 14.0
# Two orb spawns of one colour this close in time and place are one orb logged twice.
ORB_DUP_MS = 400
ORB_DUP_YD = 1.0
# A Deluge purple nobody picked up counts toward a later Deluge's explosion
# once it is this old (the explosion's own Deluge drops new ones).
ORB_UNPICKED_MIN_MS = 5000
# A carrier's position is the nearest hit they took, within this.
POS_MAX_AGE_MS = 600

# --- Guillotine spots -------------------------------------------------------
# An axe's usual spot is the night's median landing among axes with this many
# soakers placed. Stage one lands within ~2 yd of it (the misses that drift
# do so by 7-12 yd); the out-of-position Grim on 29 Nov pull 15 landed 35 yd
# off. Further than G_OFF_SPOT_YD is out of position: not checked against the teams.
G_SPOT_MIN_SOAKERS = 4
# An axe with fewer than G_SPOT_MIN_LANDINGS such landings in the night (2 Dec
# Grim 2: one, 11 yd from the rest) takes its spot from landings with
# G_SPOT_FALLBACK_SOAKERS or more placed instead.
G_SPOT_MIN_LANDINGS = 3
G_SPOT_FALLBACK_SOAKERS = 2
# The platform, (x0, y0, x1, y1) in the log's yards: a square about 90 yd
# across with Zul'jan at (0, 1158) in stage one and a narrow walkway off the
# low-y and high-y sides. Measured on a 3-yd grid of the positions on the
# raid's hits as the rows and columns at least half the median width (the
# walkways are narrower); all five nights 19-29 Nov agree within 3 yd.
PLATFORM = (-45, 1113, 45, 1206)
G_OFF_SPOT_YD = 15.0

# --- frontals ---------------------------------------------------------------
FRONTALS = ("Sever", "Soul Sever", "Blighted Sever")
# Soul Sever leaves a DoT under the same name that ticks every 2s for ~48s,
# and WCL does not flag those ticks as `tick`. They are not frontal hits.
FRONTAL_DOTS = {1312630}
# Rupture stacks from a frontal land this soon after its cast.
FRONTAL_GRACE_MS = 1500

# --- Gloombomb and the souls ----------------------------------------------
# Gloombomb marks four players (debuff GLOOM_MARK); 5s later each explodes
# (GLOOM_BLAST) on everyone near them. Everyone it hits, and everyone a Soul
# Sever or Blighted Sever hits, gets Gravebound: three souls to collect, one
# stack each. A player hit twice at once gets six. Each soul collected is a
# GRAVE_PICKUP hit (a stack removed); 13.0s after the first hit any souls
# still out are GRAVE_EXPIRE, which kills (3 Dec: every one, bar Restitution).
GLOOM = "Gloombomb"
GLOOM_MARK = 1310881
GLOOM_BLAST = 1310883
GLOOM_FUSE_MS = (4500, 5500)
GRAVE = "Gravebound"
GRAVE_PICKUP = 1308330
GRAVE_EXPIRE = 1297906
GRAVE_SOULS = 3
GRAVE_EXPIRE_S = 13.0
# the frontal debuffs that come with a Soul Sever / Blighted Sever hit
FRONTAL_MARK = {1307959: "Soul Sever", 1307403: "Blighted Sever"}
# a Gravebound hit lines up with its bomb or frontal inside this
GRAVE_MATCH_MS = 150

# --- Guillotine -------------------------------------------------------------
GUILLOTINES = ("Guillotine", "Grim Guillotine")
EXECUTIONS = {"Guillotine": "Execution", "Grim Guillotine": "Grim Execution"}

# --- stage two shield and adds ---------------------------------------------
VEIL = "Veil of Twilight"
NIGHTFALL = "Eternal Nightfall"
USURPER = "Hex Lord Malacrass"
# Venom Rupture deaths this long after a Blighted Sever are put down to its
# orbs (2 Dec pull 10: four inside 10s of a seven-orb Sever)
P3_RUPTURE_DEATH_MS = 10_000
SERPENT = "Zul'jan"
SPIRITCACKLE = "Spiritcackle"
SOULCOILER = "Spiteful Soulcoiler"
SPIRIT_SHIELD = "Spirit Shield"
DREADMARCH = "Dreadmarch"

# --- the resets -------------------------------------------------------------
# Cast by Malacrass about ten seconds into a pull that is being reset. Not the
# Guillotine failure (that is Execution, at 48s/133s); it lands before any
# Guillotine exists. Pulls carrying it are left out of every rate.
RESET = "Unworthy"
RESET_MAX_SEC = 35

# --- wipes ------------------------------------------------------------------
# Same rule as the Twin Fangs page: a wipe starts at the first death of the
# first run of CASCADE_N deaths inside CASCADE_S seconds. Nothing after it counts.
CASCADE_N = 4
CASCADE_S = 8.0
# ...and only if the deaths then keep coming with no gap this long until the
# pull ends. Pull 9 lost four to the first Guillotine at 48s and played on to
# 133s; without this it was cut at 48s.
RECOVER_S = 20.0

# --- the intermission -------------------------------------------------------
# Zul'jan comes back on 1 HP and regenerates 2% a second. Each Fragment of
# Malacrass is body-blocked (SPIRIT ERASURE on every living player) or reaches
# him (RECLAIM: 10% of his health, plus a heal on Malacrass, one heal on each).
REGEN = "Ghastly Regeneration"
RECLAIM = "Reclaim Essence"
INT_AURA = "Spirit Erasure"
# A volley counts as fragments only when it lands on this many players at once.
GHOST_BLAST_MIN_TARGETS = 8
from report_builders.coiled_altar.spells import LUST  # noqa: E402,F401

# --- what ended each pull ---------------------------------------------------
# Deaths grouped by the mechanic behind the killing blow. Anything not listed
# shows under its own ability name.
DEATH_GROUPS = {
    "Venom Rupture": "Orbs and venom",
    "Mutagenic Venom": "Orbs and venom",
    "Volatile Venom": "Orbs and venom",
    "Coalesced Venom": "Orbs and venom",
    "Toxic Deluge": "Orbs and venom",
    "Noxious Ground": "Orbs and venom",
    "Axegrinder": "Spinning axes",
    "Sever": "Frontals",
    "Soul Sever": "Frontals",
    "Blighted Sever": "Frontals",
    "Guillotine": "Guillotine",
    "Execution": "Guillotine",
    "Grim Guillotine": "Guillotine",
    "Grim Execution": "Guillotine",
    # the zone a Grim Guillotine leaves where it lands, 6.0s after on every
    # one over 19-29 Nov; placed in a corner so the raid can run from it
    "Death's Embrace": "Guillotine",
    "Eternal Nightfall": "Shield not broken",
    "Malevolent Resonance": "Ghosts touching (Malevolent Resonance)",
    "Gravebound": "Souls (Gravebound)",
    "Spirit Erasure": "Intermission fragments (Spirit Erasure)",
}
# Deaths with no killing ability are people going off the platform.
FALL_MARCH = "Walked off by Dreadmarch"
FALL_CAUGHT = "Caught by a ghost, walked off"
FALL_KNOCKBACK = "Knocked off at the handover"
FALL_OTHER = "Fell or jumped off"
# An explosion or a Guillotine miss counts as the wipe's cause from this long
# before its first death to the end of its opening (WIPE_OPEN_MS): a Grim
# Guillotine missed seven seconds into a collapse still kills twelve.
WIPE_LEAD_MS = 2500
# The opening of the wipe that decides its cause: deaths this long after the
# first one.
WIPE_OPEN_MS = 8000
# A wipe that opens with this share of falls nobody was marched or caught into
# is the raid jumping to reset.
RESET_FALL_SHARE = 0.5
# Deaths this close together are one event (the run a reset was called for).
SAME_EVENT_MS = 3000
# Wail of Terror: the Soulcoiler's cast, which the raid kicks. When it gets
# through, its fear debuff lands on most of the raid at once (15-20 players);
# FEAR_MIN_PLAYERS or more in one second is a raid-wide fear. Over 19-29 Nov
# no pull lived more than 21s past one (the raid: never past 20-30s), so one
# from FEAR_WINDOW_MS before the wipe to just into it is the cause.
WAIL = "Wail of Terror"
FEAR_MIN_PLAYERS = 8
FEAR_WINDOW_MS = 30_000
# A wipe with this many of the raid dead when it started is "bled
# out": the pull was lost to the deaths before, whatever finished it (the raid's
# call: with eight dead the damage check can't be met).
BLED_OUT_DEAD = 8
# ... or this many dead with no battle res ready (the raid's call too).
BLED_OUT_DEAD_NO_BREZ = 4
# Battle res: Rebirth, Intercession, Raise Ally, Soulstone share the raid's
# charges; Reincarnation is the shaman's own.
BREZ = {20484, 391054, 61999, 20707}
SELF_RES = {21169}

# --- deaths with axes, and the stage-one pool ------------------------------
AXE = "Axegrinder"
# A death with an axe hit this soon before it had the axes in it, whatever the
# killing blow (3s and 5s count 80 and 83 of 400 deaths over 19-29 Nov).
AXE_DEATH_MS = 3000
# The pool after the 87s Deluge: Noxious Ground ticks 88-116s in stage one.
POOL = "Noxious Ground"
POOL_WINDOW = (85, 125)
# A pool tick counts as part of an orb run while carrying, this long before
# a pickup (orbs spawn in the pool) or this long after putting one down.
# 3s each way, the raid's call: slower classes, and stepping into the pool to
# dodge an axe or an orb already down. (The log alone suggested 2s and 1s:
# pool ticks bunch up in the 2s before a pickup and not after a drop.)
POOL_PRE_MS = 3000
POOL_POST_MS = 3000
