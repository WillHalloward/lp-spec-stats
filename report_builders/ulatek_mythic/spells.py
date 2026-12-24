"""Ids and constants the Mythic analysis keys off.

Ability ids are the ones this encounter logs on Mythic (9 Dec 2026). Several
names are shared by more than one id (four Caustic Waves, three Spectral
Coils), so the id is the key here, not the name. See ../ulatek/MYTHIC.md.
"""

# NPC names (resolved to actor ids from the report).
SPAWN = "Blightscale Spawn"  # the eggs
WRETCH = "Blightscale Wretch"
VIPER = "Blightscale Viper"
RAWLING = "Blightscale Rawling"

# Abilities
NOXIOUS_SHELL = 1307612  # debuff: carrying an egg
NOXIOUS_SPLASH = 1307635  # two carriers within 3 yd
SOUL_CONSTRICTOR = 1300685  # soaked a Spectral Coils slam
COILS_DMG = 1287265  # the slam's raid-wide hit
CAUSTIC_WAVES = 1292403  # the wave's hit (and its DoT, as ticks)
DEADLY_VENOM = 1297338  # the venom pool around the platform (inferred from where it hits)
PUTRID_MEMBRANE = 1301268  # raid-wide DoT each time a Viper hatches
FESTER_BURST = 1310763  # Wretch bubble; a hit (not a tick) = outside it
FESTER_CAST = 1310763
HARDENED = 1299650  # the egg's shell, a buff on the egg
TOXIC_BURN = 1302842  # stood in Toxic Incubation
MOTHERS_WRATH_FAIL = 1301122  # nobody in the pool: raid-wide
WRETCH_AWAKE = 1315342  # Wretch buff 20s after it lands
WRETCH_ENRAGE = 1315343  # Boiling Venom on the Wretch, 50s after it lands
RAWLING_ENRAGE = 1313757  # Boiling Venom on a Rawling, 25s after it spawns
ACIDIC_EXPULSION = 1313531  # an enraged add's raid DoT
SUBMERGE = 1292566  # logged only when she relocates to the +x side
RAGE_OF_THE_SHACKLED = 1286860
HATCHING_DOOM = 1306862  # stage two's first cast

# The fixed stage-one clock (seconds from pull).
SLAMS = [(1, 40.3), (2, 43.9), (3, 134.3), (4, 137.9)]  # Spectral Coils slams
SLAM_TOL = 0.6
SLAM_MIN_ALIVE = 12  # a slam with fewer up is the raid already gone
COIL_SLAM = 1299010  # Spectral Coil's cast: one per slam, gives each pull's own slam time
EGGS_PER_SET = 8
COILS_MAX = 733_397  # a slam's hit with nobody soaking
COILS_STEP = 0.05  # each soaker takes 5% off
COILS_FLOOR_SOAKERS = 8  # 440,038, the floor
EGG_SET2 = 70.0  # eggs from the second Call of the Serpent land after this
STAGE_ONE_END = 166.0  # the heart window closes; stage two follows
SLAM3_WEST = True  # slam 3 lands west (x<0), slam 4 east, every pull

# How a carried egg ended, read off what hit the carrier at the moment it came off.
FATE_TOL = 0.35  # seconds either side of the Shell's removal
FATES = ["soaked", "wave", "pool", "collision", "died, egg hatched", "died", "hatched, cause not logged", "pull ended", "other"]
# A Viper is first seen when it takes damage, which trails the hatch by up to
# ~6s (collision pairs on 10 Dec, 4.7-5.9s), so it is matched to a drop that far back.
VIPER_LAG = 6.0
VIPER_SLACK = 0.15  # drop times are rounded to 0.1s
FLOOR_R = 1.5  # a Viper this close to an egg's spot hatched from it (the spots sit 5.9+ yd apart)
BAD_FATES = {"wave", "pool", "collision", "died, egg hatched", "hatched, cause not logged"}

# Wipe: the first death of the first run of 4 deaths inside 8s that the raid
# never recovers from (Coiled Altar Mythic rule).
CASCADE_N = 4
CASCADE_S = 8.0
RECOVER_S = 20.0  # ... and no 20s without a death from there to the end
FIRST_TIE = 0.5  # deaths this close to a pull's first death are first deaths too

# who killed whom, grouped for the deaths table
DEATH_SOURCE = {"Ula'tek": "Ula'tek", "Gore Rattle": "Tail (Gore Rattle)", "Spectral Coil": "Spectral Coils",
                "Blightscale Viper": "Vipers", "Blightscale Wretch": "Wretch", "Blightscale Rawling": "Rawlings",
                "Environment": "Environment"}
EGG_DEATHS = {"Noxious Shell", "Noxious Splash", "Putrid Membrane"}
VIPER_FROM = {"wave": "hit by a wave", "collision": "cracked by two carriers touching", "pool": "cracked in the venom pool",
              "died, egg hatched": "dropped by a carrier who died",
              "floor": "left on the floor, never picked up", "no carrier drop logged": "with no carrier event in the log"}
# the same, short, for the pulls table's "Wiped by"
VIPER_FROM_SHORT = {"wave": "wave", "collision": "carriers touching", "pool": "venom pool",
                    "died, egg hatched": "carrier died", "floor": "egg left on the floor", "no carrier drop logged": "egg not traced"}

# ---- arena map ----
# WCL x/y are 1/100 yd. +x is east (right on screen) and +y north, checked
# against a pull-1 start-position screenshot (0.9 yd mean error as-is, 5 yd
# mirrored). The platform is a regular octagon; players stay inside an apothem
# of ~36 yd, and direct Deadly Venom hits land just outside it.
ARENA_CX, ARENA_CY = 0, 155330
ARENA_APOTHEM = 36
NOXIOUS_SHELL_DMG = 1307617  # ticks about once a second on a carrier: their path while carrying
POS_GAP = 1.5  # a position more than this far in time from any sample isn't used

# ---- Stage Two ----
NECROTIC_VAPORS = 1286835  # hits the whole raid from ~170s on: everyone's position in Stage Two
S2_SIDE_AT = 15.0  # seconds into Stage Two at which each player's side is read
SIDE_X = 50  # yd east or west of the centre beyond which a player is on a side platform (they stand at ~75-105)
GRASPING_FANGS = 1311611  # debuff: a Warden's tether on a player (3 per Warden, ~23s into Stage Two)
BLIGHT_VEIN = 1311609  # raid-wide debuff when a tether snaps: ticks on the snap, then every 2s
BLIGHT_VEIN_DMG = 1317955
VEIN_DUR = 4.0  # Blight Vein lasts this long after the latest snap
VEIN_TICK = 2.0
FANGS_WINDOW = 5.0  # tethers applied within this of the first belong to the first Grasping Fangs
TETHER_DEATH = 0.5  # a tether coming off within this of its player going down is a death, not a snap
WARDEN = "Doomscale Warden"
CLUTCH = "Blightscale Clutch"
WRITHING_GESTATION = "Writhing Gestation"  # by name: the Warden's cast and the Clutches it makes share it
MALICE = 1290779  # the Warden's kickable cast; a "cast" event means it went through
GESTATION2_FROM = 30.0  # a Clutch first hit before this many s into Stage Two came from the first Gestation (~8-11s)
GESTATION2_TO = 65.0  # ... before this, from the second (~53-56s); later ones are counted apart
WARDEN_GESTATION_IDS = {1302950, 1290990}  # the Warden's Writhing Gestation casts
FANGS_CAST = 1301117  # Grasping Fangs, the Warden's cast
# The cauldrons, yd from the arena centre: where the big eggs that went in were
# dropped (13 Dec, pulls 9, 21, 24 and 30; they don't move)
CAULDRON = {"L": (-114.4, 4.7), "R": (110.8, 9.9)}
CAULDRON_R = 13  # a small egg dropped within this of its side's cauldron counts as at it
DOOMSCALE_SHELL = 1300312  # debuff: carrying a big egg
DEFECT_WEAKENED = 1303410  # cast 1.0s after a big egg goes into the cauldron
HATCHING_DOOM = 1306862
VIPER_GONE = 1.0  # a Viper with no death logged is counted down this long after it was last seen
