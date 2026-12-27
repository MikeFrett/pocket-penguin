import sys
import os
import warnings
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
warnings.filterwarnings("ignore", message="Your system is avx2 capable")
import pygame
import json
import math
import random
import time

# 1. INITIALIZE ENGINE
pygame.init()
pygame.display.set_caption("Pocket Penguin")

# 2. TUNABLE TIME & GROWTH CONFIGURATION (In Seconds)
EGG_HATCH_SECONDS = 15 * 60       # 15 minutes
BABY_TO_ADULT_SECONDS = 2 * 86400 # 2 days

HUNGER_DECAY_RATE = 2.0 / 300.0    # Drops 2% hunger every 5 minutes
CLEAN_DECAY_RATE = 2.0 / 60.0      # Drops 2% cleanliness PER MINUTE per poop
MAX_OFFLINE_SECONDS = 3 * 86400    # Cap offline stat drain at 3 days
AUTOSAVE_INTERVAL = 30             # Autosave state every 30 seconds

NATURAL_DEATH_SECONDS = 365 * 86400       # Dies of old age after 1 real year of life
SICKNESS_NEGLECT_THRESHOLD = 180.0        # Seconds of continuous 0% hunger/cleanliness before falling sick

# Sleep Schedule Configuration (24-hour clock)
SLEEP_START_HOUR = 22             # 10:00 PM
SLEEP_END_HOUR = 7                # 7:00 AM

# 3. MINI-GADGET SCREEN CONFIGURATION (450w x 600h)
SCREEN_WIDTH = 450
SCREEN_HEIGHT = 600
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
clock = pygame.time.Clock()

# 4. COLOR PALETTE
BG_COLOR = (43, 52, 65)       # Soft slate blue
UI_BAR_COLOR = (32, 39, 49)   # Dark slate for UI containers
TEXT_COLOR = (245, 245, 240)   # Off-white
EGG_COLOR = (245, 240, 220)    # Cream
PENGUIN_BLACK = (25, 25, 30)  # Sleek dark gray/black
PENGUIN_WHITE = (255, 255, 255)
BEAK_ORANGE = (255, 140, 0)
POOP_BROWN = (110, 75, 45)
HEART_RED = (235, 64, 52)
BUTTON_COLOR = (58, 71, 89)
BUTTON_HOVER = (75, 92, 115)
SICK_COLOR = (140, 168, 110)  # Pale sickly green skin tint
MEDICINE_RED = (200, 55, 55)

# 5. SAVE SYSTEM & STATS INITIALIZATION
# The save lives next to this script, so it is found no matter how the game is launched
SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pet_data.json")
# Older versions saved into whatever folder the game was started from
OLD_SAVE_FILE = "pet_data.json"
SAVE_VERSION = 2
DEFAULT_STATS = {
    "stage": "egg",             # egg -> baby -> adult -> dead
    "hunger": 100.0,            # 100.0 to 0.0
    "cleanliness": 100.0,       # 100.0 to 0.0
    "affection": 50.0,          # 100.0 to 0.0
    "size": 40,                 # Visual scale
    "age_seconds": 0.0,         # Cumulative real-time age
    "sick": False,              # True if currently sick from harsh neglect
    "neglect_zero_since": None, # Real-world timestamp when hunger & cleanliness both first hit 0%; None if not currently at rock bottom
    "last_update_time": time.time()
}
pet_stats = dict(DEFAULT_STATS)

messes = []                     # Coordinate tuples for poop
food_items = []                 # Coordinate list for fish [x, y]
hearts = []                     # Heart particles [{x, y, alpha, speed}]
zzz_particles = []              # Sleeping Zzz particles [{x, y, alpha}]
is_minimized = False

def note_neglect_start(candidate_start_time):
    """Record the earliest known moment harsh neglect began. Never moves the
    clock's start time later than what's already on file -- only earlier,
    if we discover evidence (e.g. offline reconstruction) that it actually
    started sooner than we'd previously recorded."""
    if pet_stats["neglect_zero_since"] is None or candidate_start_time < pet_stats["neglect_zero_since"]:
        pet_stats["neglect_zero_since"] = candidate_start_time

def check_sickness(now_wall_time):
    """Sickness is driven by real-world clock time, not simulated frame/offline
    deltas, so it survives being closed and reopened any number of times.
    If hunger and cleanliness are both sitting at 0%, we remember the actual
    moment that started (neglect_zero_since) and compare it to the current
    real time -- whether that comparison happens seconds or days later."""
    if pet_stats["stage"] in ("egg", "dead") or pet_stats["sick"]:
        return
    harsh_neglect = pet_stats["hunger"] <= 0.0 and pet_stats["cleanliness"] <= 0.0
    if harsh_neglect:
        note_neglect_start(now_wall_time)
        if now_wall_time - pet_stats["neglect_zero_since"] >= SICKNESS_NEGLECT_THRESHOLD:
            pet_stats["sick"] = True
            pet_stats["neglect_zero_since"] = None
    else:
        pet_stats["neglect_zero_since"] = None

def backdate_offline_neglect(now_wall_time, offline_elapsed, starting_hunger, starting_cleanliness):
    """Called once at startup, before check_sickness. Works out how far back
    into the time we were away hunger AND cleanliness first both hit 0%, so a
    pet that's been neglected for days doesn't get a free pass just because
    nobody was watching when it happened."""
    if pet_stats["stage"] in ("egg", "dead") or pet_stats["sick"]:
        return
    if not (pet_stats["hunger"] <= 0.0 and pet_stats["cleanliness"] <= 0.0):
        return  # not currently at rock bottom, nothing to backdate

    if starting_hunger <= 0.0:
        time_since_hunger_zero = offline_elapsed  # was already at 0 before we went offline
    elif HUNGER_DECAY_RATE > 0:
        time_to_zero = starting_hunger / HUNGER_DECAY_RATE
        time_since_hunger_zero = max(0.0, offline_elapsed - time_to_zero) if time_to_zero <= offline_elapsed else 0.0
    else:
        time_since_hunger_zero = 0.0

    if starting_cleanliness <= 0.0:
        time_since_clean_zero = offline_elapsed  # was already at 0 before we went offline
    else:
        # Walk forward through the time away, adding poops as they appeared
        new_poops = min(int(offline_elapsed // 10800), 5)
        count = max(0, len(messes) - new_poops)
        remaining, clock_at, zero_at = starting_cleanliness, 0.0, offline_elapsed
        for step in [n * 10800 for n in range(1, len(messes) - count + 1)] + [offline_elapsed]:
            drain = count * CLEAN_DECAY_RATE * (step - clock_at)
            if drain >= remaining and count > 0:
                zero_at = clock_at + remaining / (count * CLEAN_DECAY_RATE)
                break
            remaining, clock_at, count = remaining - drain, step, count + 1
        time_since_clean_zero = max(0.0, offline_elapsed - zero_at)

    overlap = min(time_since_hunger_zero, time_since_clean_zero)
    if overlap > 0.0:
        note_neglect_start(now_wall_time - overlap)

def load_game():
    """Returns the save version found (0 if there was no usable save)."""
    global messes
    path = SAVE_FILE if os.path.exists(SAVE_FILE) else OLD_SAVE_FILE
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r") as f:
            data = json.load(f)
        loaded_messes = [(int(m[0]), int(m[1])) for m in data.pop("messes", [])]
        version = data.pop("version", 1)
        for key, default in DEFAULT_STATS.items():
            if isinstance(default, float) and key in data:
                data[key] = float(data[key])
        messes = loaded_messes
        pet_stats.update(data)
        return version
    except Exception as e:
        # Keep the damaged file instead of silently overwriting it with a new egg
        print(f"Failed to load save file: {e}")
        try:
            os.replace(path, path + ".broken")
        except OSError:
            pass
        return 0

def save_game():
    try:
        pet_stats["last_update_time"] = time.time()
        save_data = pet_stats.copy()
        save_data["messes"] = messes
        save_data["version"] = SAVE_VERSION
        # Write to a temporary file first, so a crash or power cut can't ruin the save
        temp_file = SAVE_FILE + ".tmp"
        with open(temp_file, "w") as f:
            json.dump(save_data, f, indent=4)
        os.replace(temp_file, SAVE_FILE)
    except Exception as e:
        print(f"Failed to save game: {e}")

# Load game state
save_version = load_game()

# Process offline time elapsed since last session
now = time.time()
last_time = pet_stats.get("last_update_time", now)
real_elapsed = max(0.0, now - last_time)
offline_elapsed = min(real_elapsed, MAX_OFFLINE_SECONDS)  # caps stat drain only
# Aging counts all the real time away. Saves from the old version keep the cap once,
# so a long-forgotten pet isn't declared dead the first time you open the new version.
age_elapsed = offline_elapsed if save_version < 2 else real_elapsed

if offline_elapsed > 0:
    pet_stats["age_seconds"] += age_elapsed
    if pet_stats["stage"] not in ("egg", "dead"):
        starting_hunger = pet_stats["hunger"]
        starting_cleanliness = pet_stats["cleanliness"]

        # 1. Hunger decay
        pet_stats["hunger"] = max(0.0, pet_stats["hunger"] - (offline_elapsed * HUNGER_DECAY_RATE))
        
        # 2. Offline Poop Generation (Drops 1 poop every ~3 hours spent offline, max 5)
        offline_poops = int(offline_elapsed // 10800)
        poop_seconds = len(messes) * offline_elapsed  # poops already there when we left
        for number in range(1, offline_poops + 1):
            if len(messes) < 5:
                messes.append((random.randint(40, SCREEN_WIDTH - 60), random.randint(410, 440)))
                poop_seconds += offline_elapsed - number * 10800
        
        # 3. Cleanliness decay ONLY if messes exist
        pet_stats["cleanliness"] = max(0.0, pet_stats["cleanliness"] - (poop_seconds * CLEAN_DECAY_RATE))
            
        # 4. Affection decay
        pet_stats["affection"] = max(0.0, pet_stats["affection"] - (offline_elapsed * (5.0 / 3600.0)))

        # 5. Sickness check, anchored to the real clock. First work out how far
        # back into the offline gap the neglect actually started (so days of
        # being ignored aren't wiped away just because nobody was watching),
        # then check whether that's crossed the threshold.
        backdate_offline_neglect(now, offline_elapsed, starting_hunger, starting_cleanliness)
        check_sickness(now)

# Check startup evolution stage based on age
if pet_stats["stage"] == "egg" and pet_stats["age_seconds"] >= EGG_HATCH_SECONDS:
    pet_stats["stage"] = "baby"
    pet_stats["size"] = 35

if pet_stats["stage"] == "baby" and pet_stats["age_seconds"] >= BABY_TO_ADULT_SECONDS:
    pet_stats["stage"] = "adult"
    pet_stats["size"] = 60

# Natural death of old age -- checked last so it overrides baby/adult if a full year has passed
if pet_stats["stage"] in ("baby", "adult") and pet_stats["age_seconds"] >= NATURAL_DEATH_SECONDS:
    pet_stats["stage"] = "dead"

if pet_stats["stage"] == "dead":
    messes.clear()

# 6. PET POSITION & AI STATE VARIABLES
pet_x = SCREEN_WIDTH // 2
pet_y = 400
target_x = pet_x
ai_timer = 0
ai_state = "idle"

# 7. BUTTON BOUNDARIES FOR CLICK DETECTION
new_egg_btn = pygame.Rect(SCREEN_WIDTH // 2 - 65, 545, 130, 40)  # Only shown once the pet has died
feed_btn = pygame.Rect(60, 520, 130, 45)
clean_btn = pygame.Rect(260, 520, 130, 45)
medicine_btn = pygame.Rect(SCREEN_WIDTH - 60, 112, 44, 44)  # Only shown/clickable while sick

def draw_heart(surface, x, y, size, color, alpha=255):
    heart_surf = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
    c_x, c_y = size, size
    r = size * 0.45
    pygame.draw.circle(heart_surf, (*color, int(alpha)), (int(c_x - r/1.4), int(c_y - r/2)), int(r))
    pygame.draw.circle(heart_surf, (*color, int(alpha)), (int(c_x + r/1.4), int(c_y - r/2)), int(r))
    pts = [(c_x - r * 1.5, c_y - r / 4), (c_x + r * 1.5, c_y - r / 4), (c_x, c_y + r * 1.2)]
    pygame.draw.polygon(heart_surf, (*color, int(alpha)), pts)
    surface.blit(heart_surf, (x - size, y - size))

# 8. MAIN ENGINE LOOP
running = True
frame_count = 0
font = pygame.font.SysFont(None, 24)
font_small = pygame.font.SysFont(None, 20)
last_frame_time = time.time()
last_autosave_time = time.time()

while running:
    current_time = time.time()
    # Never negative (clock changes), never more than the offline cap (computer suspend)
    dt = max(0.0, min(current_time - last_frame_time, MAX_OFFLINE_SECONDS))
    last_frame_time = current_time
    frame_count += 1

    # Check local clock for sleep schedule
    current_hour = time.localtime().tm_hour
    is_night = (current_hour >= SLEEP_START_HOUR or current_hour < SLEEP_END_HOUR)

    # --- PROCESS OS EVENTS ---
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        
        elif event.type == pygame.ACTIVEEVENT:
            if event.state & pygame.APPACTIVE:
                is_minimized = (event.gain == 0)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not is_minimized:
                mouse_pos = event.pos
                
                # Button Clicks
                if pet_stats["stage"] == "dead":
                    if new_egg_btn.collidepoint(mouse_pos):
                        pet_stats.update(DEFAULT_STATS)
                        messes.clear()
                        food_items.clear()
                        hearts.clear()
                        zzz_particles.clear()
                        pet_x = target_x = SCREEN_WIDTH // 2
                        ai_state, ai_timer = "idle", 0
                        save_game()
                elif pet_stats.get("sick") and medicine_btn.collidepoint(mouse_pos):
                    pet_stats["sick"] = False
                    pet_stats["neglect_zero_since"] = None
                elif feed_btn.collidepoint(mouse_pos) and pet_stats["stage"] not in ("egg", "dead"):
                    if len(food_items) < 5:  # no endless pile of fish
                        food_items.append([random.randint(50, SCREEN_WIDTH - 50), 200])
                elif clean_btn.collidepoint(mouse_pos) and pet_stats["stage"] != "dead":
                    messes.clear()
                    pet_stats["cleanliness"] = min(100.0, pet_stats["cleanliness"] + 40.0)
                
                # Direct Petting/Tapping
                elif pet_stats["stage"] not in ("egg", "dead"):
                    bounce = abs(math.sin(frame_count * 0.1)) * 3 if ai_state in ("upset", "lonely") else 0
                    curr_y = pet_y - bounce
                    dist = math.hypot(mouse_pos[0] - pet_x, mouse_pos[1] - curr_y)
                    
                    if dist <= pet_stats["size"] * 1.2:
                        pet_stats["affection"] = min(100.0, pet_stats["affection"] + 5.0)
                        
                        # Petting a sleeping penguin gives love without waking it
                        if ai_state != "sleeping":
                            ai_state = "idle"
                            ai_timer = 30
                        
                        hearts.append({
                            "x": pet_x + random.randint(-15, 15),
                            "y": curr_y - pet_stats["size"],
                            "alpha": 255,
                            "speed": random.uniform(1.2, 2.2)
                        })

    # --- REAL-TIME STAT & GROWTH ENGINE ---
    pet_stats["age_seconds"] += dt

    # Growth Evolutions
    if pet_stats["stage"] == "egg" and pet_stats["age_seconds"] >= EGG_HATCH_SECONDS:
        pet_stats["stage"] = "baby"
        pet_stats["size"] = 35

    if pet_stats["stage"] == "baby" and pet_stats["age_seconds"] >= BABY_TO_ADULT_SECONDS:
        pet_stats["stage"] = "adult"
        pet_stats["size"] = 60

    # Natural death of old age -- a quiet, permanent state. Clears the scene so it's not
    # cluttered with stray poop/food once the pet is gone.
    if pet_stats["stage"] in ("baby", "adult") and pet_stats["age_seconds"] >= NATURAL_DEATH_SECONDS:
        pet_stats["stage"] = "dead"
        ai_state = "dead"
        messes.clear()
        food_items.clear()

    # Real-Time Stat Degradation (Slower while sleeping, frozen once dead)
    if pet_stats["stage"] not in ("egg", "dead"):
        decay_mult = 0.5 if ai_state == "sleeping" else 1.0
        
        pet_stats["hunger"] = max(0.0, pet_stats["hunger"] - (dt * HUNGER_DECAY_RATE * decay_mult))
        
        if len(messes) > 0:
            pet_stats["cleanliness"] = max(0.0, pet_stats["cleanliness"] - (dt * CLEAN_DECAY_RATE * len(messes)))
            
        # Love should not drain while the pet is asleep -- it's not being neglected,
        # it's just resting. Everything else (hunger/cleanliness) still decays as before.
        if ai_state == "sleeping":
            affection_drain = 0.0
        else:
            affection_drain = 5.0 / 600.0
            if pet_stats["hunger"] < 50.0:
                affection_drain += 15.0 / 600.0
            if pet_stats["cleanliness"] < 50.0:
                affection_drain += 15.0 / 600.0
            
        pet_stats["affection"] = max(0.0, pet_stats["affection"] - (dt * affection_drain))

        # --- SICKNESS ENGINE: triggered by sustained harsh neglect ---
        # "Harsh" here means hunger AND cleanliness have both bottomed out completely
        # (0%), not just dipped low, and it has to stay that way for a while -- a
        # brief dip while you're away doesn't count. See check_sickness for details.
        check_sickness(current_time)

    # Periodic Autosave
    if current_time - last_autosave_time >= AUTOSAVE_INTERVAL:
        save_game()
        last_autosave_time = current_time

    # Passive Pooping Engine (Does not poop while sleeping or dead)
    if pet_stats["stage"] not in ("egg", "dead") and ai_state != "sleeping" and random.randint(1, 4000) == 7:
        if len(messes) < 5:
            messes.append((random.randint(40, SCREEN_WIDTH - 60), random.randint(410, 440)))

    # --- AUTONOMOUS WEIGHTED UTILITY BRAIN AI ENGINE ---
    if pet_stats["stage"] not in ("egg", "dead"):
        if is_night:
            ai_state = "sleeping"
        else:
            if ai_state == "sleeping":
                ai_state = "idle" # Wake up when day comes

            # INSTANT INTERRUPT: Target fish immediately when dropped
            if food_items and ai_state != "walking":
                ai_state = "walking"
                target_x = food_items[0][0]
                ai_timer = 120

            ai_timer -= 1
            if ai_timer <= 0:
                utilities = {}

                # Food Search Utility
                if food_items:
                    utilities["seek_food"] = 0.95
                else:
                    utilities["seek_food"] = 0.0

                # Upset Utility ONLY triggers when stats dip into low warning zones (< 35%)
                hunger_urgency = (35.0 - pet_stats["hunger"]) / 35.0 if pet_stats["hunger"] < 35 else 0.0
                clean_urgency = (35.0 - pet_stats["cleanliness"]) / 35.0 if pet_stats["cleanliness"] < 35 else 0.0
                utilities["upset"] = max(hunger_urgency, clean_urgency)

                # Lonely Utility ONLY triggers when love dips (< 40%)
                utilities["lonely"] = (40.0 - pet_stats["affection"]) / 40.0 if pet_stats["affection"] < 40 else 0.0

                # Normal Baseline drives when happy
                utilities["curious"] = 0.35
                utilities["idle"] = 0.25

                # Add small random noise for natural variation
                for action in utilities:
                    if utilities[action] > 0:
                        utilities[action] += random.uniform(0.0, 0.05)

                chosen_action = max(utilities, key=utilities.get)

                if chosen_action == "seek_food" and food_items:
                    ai_state = "walking"
                    target_x = food_items[0][0]
                    ai_timer = 120
                elif chosen_action == "upset":
                    ai_state = "upset"
                    target_x = pet_x + random.choice([-30, 30])
                    ai_timer = random.randint(60, 120)
                elif chosen_action == "lonely":
                    ai_state = "lonely"
                    target_x = SCREEN_WIDTH // 2 + random.randint(-20, 20)
                    ai_timer = random.randint(100, 180)
                elif chosen_action == "curious":
                    ai_state = "curious"
                    target_x = random.randint(60, SCREEN_WIDTH - 60)
                    ai_timer = random.randint(90, 180)
                else:
                    ai_state = "idle"
                    target_x = pet_x
                    ai_timer = random.randint(80, 160)

        # Movement Logic
        if ai_state in ["walking", "upset", "lonely", "curious"] or food_items:
            if ai_state != "sleeping":
                speed = 3 if ai_state == "curious" else 2
                
                if abs(pet_x - target_x) <= speed:
                    pet_x = target_x
                    if ai_state in ["walking", "curious"] and not food_items:
                        ai_state = "idle"
                elif pet_x < target_x:
                    pet_x += speed
                elif pet_x > target_x:
                    pet_x -= speed
                
                if food_items and abs(pet_x - food_items[0][0]) < 15:
                    pet_stats["hunger"] = min(100.0, pet_stats["hunger"] + 25.0)
                    food_items.pop(0)
                    ai_state = "idle"
                    ai_timer = 60

        pet_x = max(50, min(SCREEN_WIDTH - 50, pet_x))

    # Update Heart Particles
    for heart in hearts[:]:
        heart["y"] -= heart["speed"]
        heart["alpha"] -= 3.5
        if heart["alpha"] <= 0:
            hearts.remove(heart)

    # Update Zzz Sleeping Particles
    if ai_state == "sleeping" and frame_count % 80 == 0:
        zzz_particles.append({"x": pet_x + 10, "y": pet_y - pet_stats["size"] - 10, "alpha": 255})

    for zzz in zzz_particles[:]:
        zzz["y"] -= 0.6
        zzz["x"] += 0.3
        zzz["alpha"] -= 2.0
        if zzz["alpha"] <= 0:
            zzz_particles.remove(zzz)

    # --- RENDERING ENGINE ---
    if not is_minimized:
        screen.fill(BG_COLOR)

        # 1. UI Containers
        pygame.draw.rect(screen, UI_BAR_COLOR, (0, 0, SCREEN_WIDTH, 100))
        pygame.draw.rect(screen, UI_BAR_COLOR, (0, 500, SCREEN_WIDTH, 100))
        pygame.draw.line(screen, BUTTON_COLOR, (0, 450), (SCREEN_WIDTH, 450), 3)

        # 2. Text Meters Display
        stage_label = f"Stage: {pet_stats['stage'].upper()}"
        if ai_state == "sleeping":
            stage_label += " (Zzz...)"
            
        stage_txt = font.render(stage_label, True, TEXT_COLOR)
        hunger_txt = font.render(f"Hunger: {round(pet_stats['hunger'])}%", True, TEXT_COLOR)
        love_txt = font.render(f"Love: {round(pet_stats['affection'])}%", True, TEXT_COLOR)
        clean_txt = font.render(f"Cleanliness: {round(pet_stats['cleanliness'])}%", True, TEXT_COLOR)
        
        screen.blit(stage_txt, (20, 20))
        screen.blit(hunger_txt, (20, 55))
        screen.blit(love_txt, (260, 20))
        screen.blit(clean_txt, (260, 55))

        # 3. Environment Items
        for idx, fish in enumerate(food_items):
            food_items[idx][1] = min(435, fish[1] + 4)
            pygame.draw.polygon(screen, BEAK_ORANGE, [(fish[0], fish[1]), (fish[0]-12, fish[1]-6), (fish[0]-12, fish[1]+6)])
        
        for mess in messes:
            pygame.draw.circle(screen, POOP_BROWN, (mess[0], mess[1]), 12)
            pygame.draw.circle(screen, POOP_BROWN, (mess[0]+8, mess[1]+4), 9)

        # 4. Character Rendering
        if pet_stats["stage"] == "egg":
            rocking = math.sin(frame_count * 0.08) * 6
            egg_surf = pygame.Surface((160, 200), pygame.SRCALPHA)
            pygame.draw.ellipse(egg_surf, EGG_COLOR, (10, 10, 130, 170))
            pygame.draw.line(egg_surf, UI_BAR_COLOR, (40, 90), (60, 105), 3)
            pygame.draw.line(egg_surf, UI_BAR_COLOR, (60, 105), (80, 85), 3)
            pygame.draw.line(egg_surf, UI_BAR_COLOR, (80, 85), (110, 100), 3)
            
            rotated_egg = pygame.transform.rotate(egg_surf, rocking)
            egg_rect = rotated_egg.get_rect(center=(pet_x, pet_y))
            screen.blit(rotated_egg, egg_rect.topleft)
        elif pet_stats["stage"] == "dead":
            # Adult penguin, resting on its side, motionless, with X eyes.
            size = 60
            body_w, body_h = size * 2, int(size * 1.25)
            top = pet_y - body_h // 2 + 20
            # Shadow
            pygame.draw.ellipse(screen, UI_BAR_COLOR, (pet_x - size, top + body_h - 6, body_w, 14))
            # Body, squashed flat to read as "lying down" rather than standing
            pygame.draw.ellipse(screen, PENGUIN_BLACK, (pet_x - size, top, body_w, body_h))
            pygame.draw.ellipse(screen, PENGUIN_WHITE, (pet_x - size * 0.55, top + body_h * 0.15, size * 1.3, body_h * 0.7))
            # X eyes
            eye_y = top + body_h * 0.35
            for ex in (pet_x - 12, pet_x + 12):
                pygame.draw.line(screen, PENGUIN_BLACK, (ex - 6, eye_y - 6), (ex + 6, eye_y + 6), 3)
                pygame.draw.line(screen, PENGUIN_BLACK, (ex - 6, eye_y + 6), (ex + 6, eye_y - 6), 3)
            # Small sideways beak
            beak_y = top + body_h * 0.55
            pygame.draw.polygon(screen, BEAK_ORANGE, [
                (pet_x + size * 0.6, beak_y), (pet_x + size * 0.85, beak_y - 6), (pet_x + size * 0.85, beak_y + 6)])
        else:
            size = int(pet_stats["size"])
            waddle = math.sin(frame_count * 0.15) * 4 if ai_state in ["walking", "upset", "curious"] else 0
            bounce = abs(math.sin(frame_count * 0.1)) * 3 if ai_state in ("upset", "lonely") else 0
            
            curr_y = pet_y - bounce
            color_skin = PENGUIN_BLACK if pet_stats["stage"] == "adult" else BUTTON_HOVER
            if pet_stats["sick"]:
                color_skin = SICK_COLOR

            # Proportional Body Dimensions
            body_w = int(size * 1.62)
            body_h = int(size * 1.92)
            body_x = pet_x - body_w // 2
            body_y = int(curr_y - body_h // 2)
            waddle_offset = int(waddle)

            # 1. Shadow
            pygame.draw.ellipse(screen, UI_BAR_COLOR, (pet_x - body_w // 2, pet_y + body_h // 2 - 10, body_w, 14))

            # 2. Main Body Outer Shell
            pygame.draw.ellipse(screen, color_skin, (body_x, body_y, body_w, body_h))

            # 3. White Torso / Belly
            belly_w = int(body_w * 0.72)
            belly_h = int(body_h * 0.55)
            belly_x = pet_x - belly_w // 2
            belly_y = body_y + int(body_h * 0.38)
            pygame.draw.ellipse(screen, PENGUIN_WHITE, (belly_x, belly_y, belly_w, belly_h))

            # Head positions
            eye_y = body_y + int(body_h * 0.22)
            beak_y = body_y + int(body_h * 0.34)

            # 5. Eye Expressions
            if ai_state == "sleeping":
                pygame.draw.line(screen, TEXT_COLOR, (pet_x - 14 + waddle_offset, eye_y), (pet_x - 6 + waddle_offset, eye_y), 3)
                pygame.draw.line(screen, TEXT_COLOR, (pet_x + 6 + waddle_offset, eye_y), (pet_x + 14 + waddle_offset, eye_y), 3)
            else:
                pygame.draw.circle(screen, PENGUIN_WHITE, (pet_x - 10 + waddle_offset, eye_y), 6)
                pygame.draw.circle(screen, PENGUIN_WHITE, (pet_x + 10 + waddle_offset, eye_y), 6)

                if ai_state == "upset":
                    pygame.draw.line(screen, PENGUIN_BLACK, (pet_x - 14 + waddle_offset, eye_y - 4), (pet_x - 4 + waddle_offset, eye_y), 3)
                    pygame.draw.line(screen, PENGUIN_BLACK, (pet_x + 14 + waddle_offset, eye_y - 4), (pet_x + 4 + waddle_offset, eye_y), 3)
                elif ai_state == "lonely":
                    pygame.draw.circle(screen, PENGUIN_BLACK, (pet_x - 10 + waddle_offset, eye_y + 1), 3.5)
                    pygame.draw.circle(screen, PENGUIN_BLACK, (pet_x + 10 + waddle_offset, eye_y + 1), 3.5)
                    pygame.draw.line(screen, PENGUIN_BLACK, (pet_x - 14 + waddle_offset, eye_y - 3), (pet_x - 6 + waddle_offset, eye_y - 1), 2)
                    pygame.draw.line(screen, PENGUIN_BLACK, (pet_x + 6 + waddle_offset, eye_y - 1), (pet_x + 14 + waddle_offset, eye_y - 3), 2)
                else:
                    if frame_count % 180 > 10:
                        pygame.draw.circle(screen, PENGUIN_BLACK, (pet_x - 10 + waddle_offset, eye_y), 3.5)
                        pygame.draw.circle(screen, PENGUIN_BLACK, (pet_x + 10 + waddle_offset, eye_y), 3.5)
                    else:
                        pygame.draw.line(screen, PENGUIN_BLACK, (pet_x - 14 + waddle_offset, eye_y), (pet_x - 6 + waddle_offset, eye_y), 2)
                        pygame.draw.line(screen, PENGUIN_BLACK, (pet_x + 6 + waddle_offset, eye_y), (pet_x + 14 + waddle_offset, eye_y), 2)

            pygame.draw.polygon(screen, BEAK_ORANGE, [(pet_x + waddle_offset, beak_y + 8), (pet_x - 8 + waddle_offset, beak_y), (pet_x + 8 + waddle_offset, beak_y)])

            # Santa hat, worn on Christmas Eve and Christmas Day
            if time.localtime().tm_mon == 12 and time.localtime().tm_mday in (24, 25):
                hat_x, hat_y = pet_x + waddle_offset, body_y + int(body_h * 0.08)
                half = int(size * 0.42)
                tip = (hat_x - half - 6, hat_y - int(size * 0.3))
                pygame.draw.polygon(screen, MEDICINE_RED, [(hat_x - half, hat_y), (hat_x + half, hat_y), (hat_x, hat_y - int(size * 0.55)), tip])
                pygame.draw.rect(screen, PENGUIN_WHITE, (hat_x - half - 3, hat_y - 4, half * 2 + 6, 9), border_radius=4)
                pygame.draw.circle(screen, PENGUIN_WHITE, tip, 6)

            # 4b. Synchronized Thought Bubble Engine
            if ai_state != "sleeping":
                need_icon = None
                if pet_stats["sick"]:
                    need_icon = "sick"
                elif pet_stats["hunger"] < 35 or (ai_state == "upset" and pet_stats["hunger"] <= pet_stats["cleanliness"]):
                    need_icon = "hunger"
                elif pet_stats["cleanliness"] < 35 or ai_state == "upset":
                    need_icon = "clean"
                elif pet_stats["affection"] < 40 or ai_state == "lonely":
                    need_icon = "love"

                if need_icon:
                    bob = math.sin(frame_count * 0.12) * 3
                    bx = pet_x + waddle_offset + 16
                    by = int(curr_y - size - 26 + bob)

                    pygame.draw.circle(screen, TEXT_COLOR, (bx - 14, by + 20), 3)
                    pygame.draw.circle(screen, UI_BAR_COLOR, (bx - 14, by + 20), 3, 1)
                    
                    pygame.draw.circle(screen, TEXT_COLOR, (bx - 8, by + 10), 5)
                    pygame.draw.circle(screen, UI_BAR_COLOR, (bx - 8, by + 10), 5, 1)

                    bubble_rect = pygame.Rect(bx - 22, by - 15, 44, 30)
                    pygame.draw.ellipse(screen, TEXT_COLOR, bubble_rect)
                    pygame.draw.ellipse(screen, UI_BAR_COLOR, bubble_rect, 2)

                    if need_icon == "hunger":
                        pygame.draw.polygon(screen, BEAK_ORANGE, [
                            (bx + 8, by), (bx - 6, by - 6), (bx - 6, by + 6)])
                    elif need_icon == "clean":
                        pygame.draw.circle(screen, POOP_BROWN, (bx - 2, by + 2), 6)
                        pygame.draw.circle(screen, POOP_BROWN, (bx + 4, by + 4), 4)
                    elif need_icon == "love":
                        draw_heart(screen, bx, by, 8, HEART_RED)
                    elif need_icon == "sick":
                        pygame.draw.circle(screen, SICK_COLOR, (bx - 4, by - 3), 2)
                        pygame.draw.circle(screen, SICK_COLOR, (bx + 4, by - 3), 2)
                        pygame.draw.arc(screen, SICK_COLOR, (bx - 7, by, 14, 8), 3.4, 6.0, 2)

        # 5. Render Particles (Hearts & Zzz)
        for heart in hearts:
            draw_heart(screen, heart["x"], heart["y"], 14, HEART_RED, heart["alpha"])

        for zzz in zzz_particles:
            zzz_txt = font_small.render("z", True, TEXT_COLOR)
            zzz_surf = pygame.Surface(zzz_txt.get_size(), pygame.SRCALPHA)
            zzz_surf.blit(zzz_txt, (0, 0))
            zzz_surf.set_alpha(int(zzz["alpha"]))
            screen.blit(zzz_surf, (zzz["x"], zzz["y"]))

        # 6. Render UI Buttons
        if pet_stats["stage"] == "dead":
            epitaph_txt = font.render("A life well lived. Rest in peace.", True, TEXT_COLOR)
            screen.blit(epitaph_txt, (SCREEN_WIDTH // 2 - epitaph_txt.get_width() // 2, 515))
            color = BUTTON_HOVER if new_egg_btn.collidepoint(pygame.mouse.get_pos()) else BUTTON_COLOR
            pygame.draw.rect(screen, color, new_egg_btn, border_radius=6)
            egg_txt = font.render("NEW EGG", True, TEXT_COLOR)
            screen.blit(egg_txt, egg_txt.get_rect(center=new_egg_btn.center))
        else:
            m_pos = pygame.mouse.get_pos()
            for btn, label in [(feed_btn, "FEED"), (clean_btn, "CLEAN")]:
                color = BUTTON_HOVER if btn.collidepoint(m_pos) else BUTTON_COLOR
                pygame.draw.rect(screen, color, btn, border_radius=6)
                txt = font.render(label, True, TEXT_COLOR)
                screen.blit(txt, (btn.x + (btn.width - txt.get_width()) // 2, btn.y + 14))

            # Medicine button -- only appears while sick, cures sickness only (not the other stats)
            if pet_stats["sick"]:
                pygame.draw.rect(screen, MEDICINE_RED, medicine_btn, border_radius=8)
                pygame.draw.rect(screen, TEXT_COLOR, medicine_btn, 2, border_radius=8)
                cx, cy = medicine_btn.center
                pygame.draw.rect(screen, TEXT_COLOR, (cx - 3, medicine_btn.top + 8, 6, medicine_btn.height - 16))
                pygame.draw.rect(screen, TEXT_COLOR, (medicine_btn.left + 8, cy - 3, medicine_btn.width - 16, 6))

        pygame.display.flip()
    else:
        pygame.time.wait(16)

    clock.tick(60)

# --- CLEAN EXIT & SAVE ---
save_game()
pygame.quit()
sys.exit()
