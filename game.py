"""
AI Voice-Controlled Action Game
================================
A 2D Pygame game controlled by voice commands using Vosk offline speech recognition.
Fallback: Keyboard controls (SPACE=jump, RIGHT=run, F=attack)

Author: SPPU Mini Project
"""

import pygame
import pygame.freetype
import sys
import threading
import time
import random
import math
from collections import deque

# ─── Try importing Vosk for offline speech recognition ──────────────────────
try:
    import vosk
    import sounddevice as sd
    import json as _json
    import queue as _queue
    vosk.SetLogLevel(-1)   # suppress Vosk verbose logging
    SPEECH_AVAILABLE = True
except ImportError:
    SPEECH_AVAILABLE = False
    print("[INFO] Vosk/sounddevice not installed. Using keyboard-only mode.")
    print("[INFO] Install with: pip install vosk sounddevice")


# ══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS
# ══════════════════════════════════════════════════════════════════════════════

SCREEN_W, SCREEN_H = 900, 500
FPS = 60
GRAVITY = 0.6
GROUND_Y = 390

# Colors
WHITE      = (255, 255, 255)
BLACK      = (0,   0,   0)
BG_SKY     = (30,  30,  50)
GROUND_COL = (60,  40,  20)
GRASS_COL  = (50, 130,  50)

PLAYER_COL = (80, 160, 255)
ENEMY_COL  = (220, 60,  60)
ATTACK_COL = (255, 200,  50)
PARTICLE_COLS = [(255,200,50),(255,150,30),(255,100,20)]

HUD_BG     = (20,  20,  35, 180)
TEXT_WHITE = (230, 230, 230)
TEXT_GREEN = (80,  220, 120)
TEXT_RED   = (220,  80,  80)
TEXT_AMBER = (255, 200,  50)

# Voice commands mapping
COMMAND_MAP = {
    "jump":   "jump",
    "run":    "run",
    "attack": "attack",
    "stop":   "stop",
    "duck":   "duck",
    # aliases
    "leap":   "jump",
    "hop":    "jump",
    "go":     "run",
    "move":   "run",
    "hit":    "attack",
    "shoot":  "attack",
    "fire":   "attack",
    "W":      "jump",
    "w":    "jump",
    "A":      "attack",
    "a":    "attack",
}

DIFFICULTIES = {
    "easy":   {"enemy_speed": 1.5, "spawn_rate": 180, "label": "Easy"},
    "medium": {"enemy_speed": 2.5, "spawn_rate": 120, "label": "Medium"},
    "hard":   {"enemy_speed": 3.8, "spawn_rate":  75, "label": "Hard"},
}


# ══════════════════════════════════════════════════════════════════════════════
#  PARTICLE SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

class Particle:
    def __init__(self, x, y, col):
        self.x = x
        self.y = y
        self.vx = random.uniform(-3, 3)
        self.vy = random.uniform(-5, -1)
        self.life = random.randint(15, 30)
        self.max_life = self.life
        self.col = col
        self.size = random.randint(3, 7)

    def update(self):
        self.x += self.vx
        self.y += self.vy
        self.vy += 0.2
        self.life -= 1

    def draw(self, surf):
        alpha = int(255 * (self.life / self.max_life))
        r, g, b = self.col
        size = max(1, int(self.size * self.life / self.max_life))
        pygame.draw.circle(surf, (r, g, b), (int(self.x), int(self.y)), size)


# ══════════════════════════════════════════════════════════════════════════════
#  PLAYER
# ══════════════════════════════════════════════════════════════════════════════

class Player:
    W, H = 36, 48

    def __init__(self):
        self.reset()

    def reset(self):
        self.x     = 120.0
        self.y     = float(GROUND_Y - self.H)
        self.vx    = 0.0
        self.vy    = 0.0
        self.on_ground = True
        self.health    = 100
        self.max_health = 100
        self.is_attacking = False
        self.attack_timer = 0
        self.attack_range = pygame.Rect(0, 0, 60, self.H)
        self.invincible   = 0       # frames of invincibility after hit
        self.anim_tick    = 0
        self.running      = False
        self.ducking      = False

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.W, self.H)

    def jump(self):
        if self.on_ground:
            self.vy = -14
            self.on_ground = False

    def start_run(self):
        self.running = True

    def stop_run(self):
        self.running = False

    def attack(self, particles):
        if not self.is_attacking:
            self.is_attacking = True
            self.attack_timer = 20
            # spawn particles
            for _ in range(12):
                col = random.choice(PARTICLE_COLS)
                particles.append(Particle(self.x + self.W + 20,
                                          self.y + self.H // 2, col))

    def duck(self):
        self.ducking = not self.ducking

    def update(self):
        # Horizontal movement
        if self.running:
            self.vx = min(self.vx + 0.8, 5.0)
        else:
            self.vx = max(self.vx - 0.5, 0.0)

        self.x += self.vx

        # Keep player on screen
        if self.x < 20:
            self.x = 20
        if self.x > SCREEN_W - 150:
            self.x = SCREEN_W - 150

        # Gravity
        self.vy += GRAVITY
        self.y  += self.vy

        if self.y >= GROUND_Y - self.H:
            self.y  = float(GROUND_Y - self.H)
            self.vy = 0
            self.on_ground = True

        # Attack cooldown
        if self.attack_timer > 0:
            self.attack_timer -= 1
        else:
            self.is_attacking = False

        # Invincibility frames
        if self.invincible > 0:
            self.invincible -= 1

        self.anim_tick += 1

        # Update attack hitbox
        self.attack_range.topleft = (int(self.x) + self.W, int(self.y))

    def take_damage(self, dmg):
        if self.invincible == 0:
            self.health -= dmg
            self.invincible = 40
            if self.health < 0:
                self.health = 0

    def draw(self, surf):
        blink = (self.invincible > 0 and self.anim_tick % 6 < 3)
        if blink:
            return

        # Body
        body_col = PLAYER_COL
        body_rect = pygame.Rect(int(self.x), int(self.y) + 16, self.W, self.H - 16)
        if self.ducking:
            body_rect = pygame.Rect(int(self.x), int(self.y) + 24, self.W, self.H - 24)
        pygame.draw.rect(surf, body_col, body_rect, border_radius=5)

        # Head
        head_cx = int(self.x) + self.W // 2
        head_cy = int(self.y) + 10
        pygame.draw.circle(surf, (240, 200, 160), (head_cx, head_cy), 13)
        # Eyes
        pygame.draw.circle(surf, BLACK, (head_cx - 4, head_cy - 2), 3)
        pygame.draw.circle(surf, BLACK, (head_cx + 4, head_cy - 2), 3)

        # Legs (animated when running)
        if self.running and self.on_ground:
            t = self.anim_tick
            leg_offset = int(math.sin(t * 0.3) * 8)
        else:
            leg_offset = 0
        bx, by = int(self.x), int(self.y)
        pygame.draw.line(surf, (50,80,160), (bx+10, by+self.H-8), (bx+10, by+self.H+leg_offset), 5)
        pygame.draw.line(surf, (50,80,160), (bx+26, by+self.H-8), (bx+26, by+self.H-leg_offset), 5)

        # Attack flash
        if self.is_attacking:
            ax = int(self.x) + self.W
            ay = int(self.y) + self.H // 2 - 8
            pygame.draw.ellipse(surf, ATTACK_COL, (ax, ay, 60, 18))
            pygame.draw.ellipse(surf, WHITE, (ax+4, ay+4, 50, 10))

    def draw_health_bar(self, surf, x, y):
        pygame.draw.rect(surf, (60, 0, 0), (x, y, 120, 14), border_radius=4)
        w = int(120 * self.health / self.max_health)
        col = TEXT_GREEN if self.health > 50 else (TEXT_AMBER if self.health > 25 else TEXT_RED)
        if w > 0:
            pygame.draw.rect(surf, col, (x, y, w, 14), border_radius=4)
        pygame.draw.rect(surf, WHITE, (x, y, 120, 14), 1, border_radius=4)


# ══════════════════════════════════════════════════════════════════════════════
#  ENEMY
# ══════════════════════════════════════════════════════════════════════════════

class Enemy:
    W, H = 34, 44

    def __init__(self, speed):
        self.x = float(SCREEN_W + 20)
        self.y = float(GROUND_Y - self.H)
        self.speed = speed + random.uniform(-0.3, 0.3)
        self.health = 2
        self.anim_tick = 0
        self.alive = True

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.W, self.H)

    def update(self, player_x):
        # Always move left (toward player who is on the left side)
        self.x -= self.speed
        self.anim_tick += 1

    def take_hit(self):
        self.health -= 1
        if self.health <= 0:
            self.alive = False

    def draw(self, surf):
        ex, ey = int(self.x), int(self.y)
        # Body
        pygame.draw.rect(surf, ENEMY_COL, (ex, ey+14, self.W, self.H-14), border_radius=4)
        # Head
        pygame.draw.circle(surf, (200, 50, 50), (ex + self.W//2, ey+10), 13)
        # Angry eyes
        pygame.draw.line(surf, BLACK, (ex+7, ey+5), (ex+14, ey+9), 2)
        pygame.draw.line(surf, BLACK, (ex+27, ey+5), (ex+20, ey+9), 2)
        pygame.draw.circle(surf, BLACK, (ex+10, ey+12), 3)
        pygame.draw.circle(surf, BLACK, (ex+24, ey+12), 3)
        # Legs
        t = self.anim_tick
        lo = int(math.sin(t * 0.25) * 6)
        pygame.draw.line(surf, (160,30,30), (ex+10, ey+self.H-8), (ex+10, ey+self.H+lo), 5)
        pygame.draw.line(surf, (160,30,30), (ex+24, ey+self.H-8), (ex+24, ey+self.H-lo), 5)


# ══════════════════════════════════════════════════════════════════════════════
#  OBSTACLE
# ══════════════════════════════════════════════════════════════════════════════

class Obstacle:
    def __init__(self, speed):
        self.w = random.randint(20, 40)
        self.h = random.randint(30, 55)
        self.x = float(SCREEN_W + 10)
        self.y = float(GROUND_Y - self.h)
        self.speed = speed * 0.7

    @property
    def rect(self):
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def update(self):
        self.x -= self.speed

    def draw(self, surf):
        pygame.draw.rect(surf, (120, 60, 20),
                         (int(self.x), int(self.y), self.w, self.h),
                         border_radius=3)
        pygame.draw.rect(surf, (80, 40, 10),
                         (int(self.x), int(self.y), self.w, self.h), 2,
                         border_radius=3)


# ══════════════════════════════════════════════════════════════════════════════
#  VOICE RECOGNIZER  (runs in background thread)
# ══════════════════════════════════════════════════════════════════════════════

class VoiceRecognizer:
    SAMPLE_RATE = 16000
    BLOCK_SIZE  = 4000   # ~250ms chunks — small enough for instant response

    def __init__(self):
        self.command_queue = deque(maxlen=5)
        self.last_command  = ""
        self.last_raw      = ""
        self.status        = "initializing"
        self.running       = False
        self._thread       = None
        self._cooldown     = {}   # command → timestamp
        self._audio_queue  = None
        self._stream       = None

    def start(self):
        if not SPEECH_AVAILABLE:
            self.status = "unavailable"
            return
        self.running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass

    def _listen_loop(self):
        print("[VOICE] Loading Vosk model from ./model ...")
        model_path = "model"
        try:
            model = vosk.Model(model_path)
        except Exception as e:
            self.status = f"model error: {e}"
            print(f"[VOICE] Failed to load model: {e}")
            return

        # Build grammar limited strictly to our command words — blocks all other sounds
        grammar_words = list(COMMAND_MAP.keys()) + ["[unk]"]
        grammar_json  = _json.dumps(grammar_words)
        rec = vosk.KaldiRecognizer(model, self.SAMPLE_RATE)
        rec.SetGrammar(grammar_json)

        self._audio_queue = _queue.Queue()

        def _audio_callback(indata, frames, time_info, status):
            self._audio_queue.put(bytes(indata))

        print("[VOICE] Opening microphone stream...")
        self.status = "listening"
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.SAMPLE_RATE,
                blocksize=self.BLOCK_SIZE,
                dtype="int16",
                channels=1,
                callback=_audio_callback,
            )
            self._stream.start()
        except Exception as e:
            self.status = f"mic error: {e}"
            print(f"[VOICE] Mic open error: {e}")
            return

        print("[VOICE] Listening (offline Vosk)...")
        while self.running:
            try:
                data = self._audio_queue.get(timeout=0.5)
            except _queue.Empty:
                continue

            if rec.AcceptWaveform(data):
                result = _json.loads(rec.Result())
            else:
                result = _json.loads(rec.PartialResult())

            text = result.get("text") or result.get("partial", "")
            text = text.strip().lower()
            if not text or text == "[unk]":
                continue

            print(f"[VOICE] Recognized: '{text}'")
            self.last_raw = text
            for word in text.split():
                if word in COMMAND_MAP:
                    cmd = COMMAND_MAP[word]
                    now = time.time()
                    if now - self._cooldown.get(cmd, 0) > 0.4:
                        self._cooldown[cmd] = now
                        self.command_queue.append(cmd)
                        self.last_command = cmd
                        print(f"[VOICE] Command queued: {cmd}")
                    break

    def get_command(self):
        if self.command_queue:
            return self.command_queue.popleft()
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  BACKGROUND SCROLLER
# ══════════════════════════════════════════════════════════════════════════════

class Background:
    def __init__(self):
        self.stars = [(random.randint(0, SCREEN_W), random.randint(0, GROUND_Y-80))
                      for _ in range(60)]
        self.cloud_x = [random.randint(0, SCREEN_W) for _ in range(5)]
        self.cloud_y = [random.randint(40, 160) for _ in range(5)]
        self.scroll  = 0.0

    def update(self, speed):
        self.scroll += speed * 0.3
        for i in range(len(self.cloud_x)):
            self.cloud_x[i] -= 0.4
            if self.cloud_x[i] < -120:
                self.cloud_x[i] = SCREEN_W + 60
                self.cloud_y[i] = random.randint(40, 160)

    def draw(self, surf):
        surf.fill(BG_SKY)
        # Stars
        for sx, sy in self.stars:
            pygame.draw.circle(surf, (180, 180, 200), (sx, sy), 1)
        # Clouds
        for cx, cy in zip(self.cloud_x, self.cloud_y):
            self._draw_cloud(surf, int(cx), int(cy))
        # Ground
        pygame.draw.rect(surf, GROUND_COL, (0, GROUND_Y, SCREEN_W, SCREEN_H - GROUND_Y))
        pygame.draw.rect(surf, GRASS_COL,  (0, GROUND_Y, SCREEN_W, 8))

    def _draw_cloud(self, surf, x, y):
        col = (70, 70, 90)
        pygame.draw.ellipse(surf, col, (x,    y+10, 80, 30))
        pygame.draw.ellipse(surf, col, (x+15, y,    50, 30))
        pygame.draw.ellipse(surf, col, (x+40, y+5,  60, 28))


# ══════════════════════════════════════════════════════════════════════════════
#  HUD
# ══════════════════════════════════════════════════════════════════════════════

def draw_hud(surf, font_sm, font_med, font_lg,
             player, score, voice, difficulty, elapsed):
    # Semi-transparent top bar
    bar = pygame.Surface((SCREEN_W, 54), pygame.SRCALPHA)
    bar.fill((15, 15, 28, 200))
    surf.blit(bar, (0, 0))

    # Health
    font_sm.render_to(surf, (14, 8), "Health", TEXT_WHITE)
    player.draw_health_bar(surf, 14, 24)

    # Score
    score_txt = font_med.render(f"Score  {score:05d}", True, TEXT_AMBER)
    surf.blit(score_txt, (SCREEN_W//2 - score_txt.get_width()//2, 12))

    # Difficulty
    diff_label = DIFFICULTIES[difficulty]["label"]
    diff_col = TEXT_GREEN if difficulty == "easy" else (TEXT_AMBER if difficulty == "medium" else TEXT_RED)
    font_sm.render_to(surf, (SCREEN_W - 160, 8), f"Level: {diff_label}", diff_col)

    # Time
    font_sm.render_to(surf, (SCREEN_W - 160, 26), f"Time: {elapsed:.0f}s", TEXT_WHITE)

    # Voice command display (bottom bar)
    vbar = pygame.Surface((SCREEN_W, 44), pygame.SRCALPHA)
    vbar.fill((15, 15, 28, 180))
    surf.blit(vbar, (0, SCREEN_H - 44))

    mic_col = TEXT_GREEN if voice.status == "listening" else TEXT_AMBER
    status_txt = f"Mic: {voice.status}"
    if not SPEECH_AVAILABLE:
        status_txt = "Mic: keyboard mode"
    font_sm.render_to(surf, (14, SCREEN_H - 32), status_txt, mic_col)

    if voice.last_command:
        cmd_surf = font_med.render(f'"{voice.last_command}"', True, TEXT_AMBER)
        surf.blit(cmd_surf, (SCREEN_W//2 - cmd_surf.get_width()//2, SCREEN_H - 38))

    # Controls hint
    hint = "SPACE=jump  RIGHT=run  F=attack  D=duck  ESC=quit"
    font_sm.render_to(surf, (SCREEN_W - 430, SCREEN_H - 32), hint, (120, 120, 140))


# ══════════════════════════════════════════════════════════════════════════════
#  GAME OVER / MENU SCREENS
# ══════════════════════════════════════════════════════════════════════════════

def draw_menu(surf, font_lg, font_med, font_sm):
    surf.fill(BG_SKY)
    pygame.draw.rect(surf, GRASS_COL, (0, GROUND_Y, SCREEN_W, SCREEN_H - GROUND_Y))

    title = font_lg.render("AI Voice-Controlled Game", True, TEXT_AMBER)
    surf.blit(title, (SCREEN_W//2 - title.get_width()//2, 80))

    sub = font_med.render("Control the hero with your VOICE!", True, TEXT_WHITE)
    surf.blit(sub, (SCREEN_W//2 - sub.get_width()//2, 140))

    commands = [
        ('Say "1" or "jump"',   "→  Hero jumps over enemies"),
        ('Say "run"',           "→  Hero charges forward"),
        ('Say "2" or "attack"', "→  Hero attacks nearby enemies"),
        ('Say "duck"',          "→  Hero ducks under attacks"),
    ]
    for i, (cmd, desc) in enumerate(commands):
        y = 195 + i * 34
        font_sm.render_to(surf, (200, y), cmd,  TEXT_AMBER)
        font_sm.render_to(surf, (380, y), desc, TEXT_WHITE)

    press_txt = font_med.render("Press 1=Easy  2=Medium  3=Hard", True, TEXT_GREEN)
    surf.blit(press_txt, (SCREEN_W//2 - press_txt.get_width()//2, 370))
    hint_txt = font_sm.render_to(surf, (SCREEN_W//2 - 180, 415),
                      "No mic? Use SPACE / RIGHT / F / D keys", (150,150,180))


def draw_gameover(surf, font_lg, font_med, font_sm, score, high_score):
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 170))
    surf.blit(overlay, (0, 0))

    go = font_lg.render("Game Over", True, TEXT_RED)
    surf.blit(go, (SCREEN_W//2 - go.get_width()//2, 130))

    sc = font_med.render(f"Score: {score:05d}", True, TEXT_AMBER)
    surf.blit(sc, (SCREEN_W//2 - sc.get_width()//2, 210))

    hs = font_med.render(f"Best:  {high_score:05d}", True, TEXT_GREEN)
    surf.blit(hs, (SCREEN_W//2 - hs.get_width()//2, 260))

    restart_txt = font_med.render("Press R to restart  /  ESC to quit", True, TEXT_WHITE)
    surf.blit(restart_txt, (SCREEN_W//2 - restart_txt.get_width()//2, 340))


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN GAME LOOP
# ══════════════════════════════════════════════════════════════════════════════

def run_game():
    pygame.init()
    pygame.freetype.init()

    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    pygame.display.set_caption("AI Voice-Controlled Action Game")
    clock = pygame.time.Clock()

    # Fonts
    font_lg  = pygame.font.SysFont("consolas", 38, bold=True)
    font_med = pygame.font.SysFont("consolas", 22, bold=True)

    font_sm = pygame.freetype.SysFont("consolas", 14)

    # Game objects
    player     = Player()
    background = Background()
    voice      = VoiceRecognizer()
    particles  = []
    enemies    = []
    obstacles  = []

    # State
    state      = "menu"        # menu | playing | gameover
    difficulty = "medium"
    score      = 0
    high_score = 0
    spawn_timer = 0
    start_time  = 0
    elapsed     = 0

    voice.start()

    while True:
        dt = clock.tick(FPS)

        # ── EVENT HANDLING ─────────────────────────────────────────────────
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                voice.stop()
                pygame.quit()
                sys.exit()

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    voice.stop()
                    pygame.quit()
                    sys.exit()

                if state == "menu":
                    if event.key == pygame.K_1:
                        difficulty = "easy";   state = "playing"; _init_game(player, enemies, obstacles, particles); score=0; spawn_timer=0; start_time=time.time()
                    if event.key == pygame.K_2:
                        difficulty = "medium"; state = "playing"; _init_game(player, enemies, obstacles, particles); score=0; spawn_timer=0; start_time=time.time()
                    if event.key == pygame.K_3:
                        difficulty = "hard";   state = "playing"; _init_game(player, enemies, obstacles, particles); score=0; spawn_timer=0; start_time=time.time()

                elif state == "playing":
                    if event.key == pygame.K_SPACE:      player.jump()
                    if event.key == pygame.K_f:          player.attack(particles)
                    if event.key == pygame.K_d:          player.duck()
                    if event.key == pygame.K_RIGHT:      player.start_run()

                elif state == "gameover":
                    if event.key == pygame.K_r:
                        state = "playing"
                        _init_game(player, enemies, obstacles, particles)
                        score = 0; spawn_timer = 0; start_time = time.time()

            if event.type == pygame.KEYUP:
                if state == "playing":
                    if event.key == pygame.K_RIGHT:
                        player.stop_run()

        # ── VOICE COMMANDS ─────────────────────────────────────────────────
        if state == "playing":
            cmd = voice.get_command()
            if cmd:
                print(f"[MAIN LOOP] Popped from queue, executing: {cmd}")
                if cmd == "jump":   player.jump()
                elif cmd == "run":  player.start_run()
                elif cmd == "stop": player.stop_run()
                elif cmd == "attack": player.attack(particles)
                elif cmd == "duck": player.duck()

        # ── MENU ────────────────────────────────────────────────────────────
        if state == "menu":
            draw_menu(screen, font_lg, font_med, font_sm)
            pygame.display.flip()
            continue

        # ── PLAYING ─────────────────────────────────────────────────────────
        if state == "playing":
            elapsed     = time.time() - start_time
            diff_cfg    = DIFFICULTIES[difficulty]
            spawn_rate  = diff_cfg["spawn_rate"]
            enemy_speed = diff_cfg["enemy_speed"]

            # Update background scroll based on player speed
            background.update(player.vx)
            player.update()

            # Spawn enemies / obstacles
            spawn_timer += 1
            if spawn_timer >= spawn_rate:
                spawn_timer = 0
                if random.random() < 0.65:
                    enemies.append(Enemy(enemy_speed))
                else:
                    obstacles.append(Obstacle(enemy_speed))

            # Update enemies
            for e in enemies[:]:
                e.update(player.x)
                if e.x < -60:
                    enemies.remove(e)
                    score += 5   # survived this enemy

            # Check attack collisions
            if player.is_attacking:
                for e in enemies[:]:
                    if player.attack_range.colliderect(e.rect):
                        e.take_hit()
                        score += 20
                        for _ in range(8):
                            particles.append(Particle(e.x + e.W//2, e.y + e.H//2,
                                                      random.choice(PARTICLE_COLS)))
                for e in enemies[:]:
                    if not e.alive:
                        enemies.remove(e)

            # Check player-enemy collisions (damage)
            for e in enemies:
                if player.rect.colliderect(e.rect):
                    player.take_damage(1)

            # Check player-obstacle collisions
            for ob in obstacles[:]:
                ob.update()
                if ob.x < -60:
                    obstacles.remove(ob)
                    score += 3
                elif player.rect.colliderect(ob.rect):
                    if player.vy > 0 and player.y < ob.y:
                        # landed on top
                        player.y = ob.y - player.H
                        player.vy = 0
                        player.on_ground = True
                    elif not player.on_ground:
                        pass
                    else:
                        player.take_damage(1)

            # Score: survival time
            score += 1 if int(elapsed * 60) % 60 == 0 else 0

            # Update particles
            for p in particles[:]:
                p.update()
                if p.life <= 0:
                    particles.remove(p)

            # Check game over
            if player.health <= 0:
                state = "gameover"
                if score > high_score:
                    high_score = score

            # ── DRAW ────────────────────────────────────────────────────────
            background.draw(screen)

            for ob in obstacles:
                ob.draw(screen)
            for e in enemies:
                e.draw(screen)
            for p in particles:
                p.draw(screen)
            player.draw(screen)

            draw_hud(screen, font_sm, font_med, font_lg,
                     player, score, voice, difficulty, elapsed)

        # ── GAME OVER ────────────────────────────────────────────────────────
        elif state == "gameover":
            draw_gameover(screen, font_lg, font_med, font_sm, score, high_score)

        pygame.display.flip()


def _init_game(player, enemies, obstacles, particles):
    """Reset all game objects for a new round."""
    player.reset()
    enemies.clear()
    obstacles.clear()
    particles.clear()


# ══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    run_game()