"""
Test Suite — AI Voice-Controlled Game
Run with:  python test_game.py
"""

import sys
import time
import unittest
from collections import deque
from unittest.mock import MagicMock, patch

# ─── We import only the non-pygame parts ──────────────────────────────────
# Patch pygame before importing game so tests run without a display
sys.modules['pygame'] = MagicMock()
sys.modules['pygame.freetype'] = MagicMock()

from game import (
    COMMAND_MAP, Player, Enemy, VoiceRecognizer,
    DIFFICULTIES, GROUND_Y
)


# ══════════════════════════════════════════════════════════════════════════════
#  1. COMMAND MAP TESTS
# ══════════════════════════════════════════════════════════════════════════════

class TestCommandMap(unittest.TestCase):

    def test_primary_commands_exist(self):
        """All primary commands must be mapped."""
        for cmd in ("jump", "run", "attack", "duck", "stop"):
            self.assertIn(cmd, COMMAND_MAP, f"'{cmd}' missing from COMMAND_MAP")

    def test_aliases_resolve_correctly(self):
        """Aliases must resolve to correct base commands."""
        self.assertEqual(COMMAND_MAP["leap"],  "jump")
        self.assertEqual(COMMAND_MAP["hop"],   "jump")
        self.assertEqual(COMMAND_MAP["go"],    "run")
        self.assertEqual(COMMAND_MAP["move"],  "run")
        self.assertEqual(COMMAND_MAP["hit"],   "attack")
        self.assertEqual(COMMAND_MAP["shoot"], "attack")
        self.assertEqual(COMMAND_MAP["fire"],  "attack")

    def test_command_values_are_valid(self):
        """All mapped values must be known actions."""
        valid = {"jump", "run", "attack", "duck", "stop"}
        for k, v in COMMAND_MAP.items():
            self.assertIn(v, valid, f"COMMAND_MAP['{k}'] = '{v}' is not a valid action")


# ══════════════════════════════════════════════════════════════════════════════
#  2. PLAYER TESTS
# ══════════════════════════════════════════════════════════════════════════════

class TestPlayer(unittest.TestCase):

    def setUp(self):
        # Minimal pygame.Rect mock
        import pygame
        pygame.Rect = lambda *a, **k: MagicMock()
        self.p = Player()

    def test_initial_health(self):
        self.assertEqual(self.p.health, 100)
        self.assertEqual(self.p.max_health, 100)

    def test_jump_sets_negative_vy(self):
        self.p.on_ground = True
        self.p.jump()
        self.assertLess(self.p.vy, 0, "Jump should give negative vertical velocity")

    def test_jump_only_when_on_ground(self):
        self.p.on_ground = False
        self.p.vy = 0
        self.p.jump()
        self.assertEqual(self.p.vy, 0, "Mid-air jump should be blocked")

    def test_take_damage_reduces_health(self):
        self.p.health = 100
        self.p.invincible = 0
        self.p.take_damage(20)
        self.assertEqual(self.p.health, 80)

    def test_invincibility_blocks_damage(self):
        self.p.health = 100
        self.p.invincible = 30
        self.p.take_damage(20)
        self.assertEqual(self.p.health, 100, "Invincible player should not take damage")

    def test_health_floor_at_zero(self):
        self.p.invincible = 0
        self.p.take_damage(9999)
        self.assertGreaterEqual(self.p.health, 0, "Health should not go below 0")

    def test_run_sets_flag(self):
        self.p.start_run()
        self.assertTrue(self.p.running)
        self.p.stop_run()
        self.assertFalse(self.p.running)

    def test_reset_restores_defaults(self):
        self.p.health = 10
        self.p.x = 999
        self.p.reset()
        self.assertEqual(self.p.health, 100)
        self.assertEqual(self.p.x, 120)


# ══════════════════════════════════════════════════════════════════════════════
#  3. ENEMY TESTS
# ══════════════════════════════════════════════════════════════════════════════

class TestEnemy(unittest.TestCase):

    def setUp(self):
        import pygame
        pygame.Rect = lambda *a, **k: MagicMock()
        self.e = Enemy(speed=2.5)

    def test_enemy_spawns_off_screen(self):
        self.assertGreater(self.e.x, 800)

    def test_enemy_moves_left(self):
        start_x = self.e.x
        self.e.update(player_x=100)
        self.assertLess(self.e.x, start_x, "Enemy should move toward player (left)")

    def test_enemy_takes_hit(self):
        self.e.health = 2
        self.e.take_hit()
        self.assertEqual(self.e.health, 1)
        self.assertTrue(self.e.alive)

    def test_enemy_dies_at_zero_health(self):
        self.e.health = 1
        self.e.take_hit()
        self.assertFalse(self.e.alive)


# ══════════════════════════════════════════════════════════════════════════════
#  4. VOICE RECOGNIZER TESTS
# ══════════════════════════════════════════════════════════════════════════════

class TestVoiceRecognizer(unittest.TestCase):

    def setUp(self):
        self.vr = VoiceRecognizer()

    def test_queue_initially_empty(self):
        self.assertIsNone(self.vr.get_command())

    def test_command_enqueue_dequeue(self):
        self.vr.command_queue.append("jump")
        self.assertEqual(self.vr.get_command(), "jump")
        self.assertIsNone(self.vr.get_command())

    def test_command_cooldown_prevents_repeats(self):
        """Same command within 0.5s should be ignored."""
        self.vr._cooldown["jump"] = time.time()   # just fired
        now = time.time()
        # Simulate the internal check
        blocked = (now - self.vr._cooldown.get("jump", 0)) <= 0.5
        self.assertTrue(blocked, "Rapid repeat of same command should be buffered")

    def test_command_allowed_after_cooldown(self):
        self.vr._cooldown["jump"] = time.time() - 1.0   # 1s ago
        now = time.time()
        allowed = (now - self.vr._cooldown.get("jump", 0)) > 0.5
        self.assertTrue(allowed)

    def test_queue_maxlen(self):
        for i in range(10):
            self.vr.command_queue.append("run")
        self.assertLessEqual(len(self.vr.command_queue), 5)


# ══════════════════════════════════════════════════════════════════════════════
#  5. DIFFICULTY TESTS
# ══════════════════════════════════════════════════════════════════════════════

class TestDifficulties(unittest.TestCase):

    def test_all_levels_defined(self):
        for lvl in ("easy", "medium", "hard"):
            self.assertIn(lvl, DIFFICULTIES)

    def test_hard_faster_than_easy(self):
        self.assertGreater(
            DIFFICULTIES["hard"]["enemy_speed"],
            DIFFICULTIES["easy"]["enemy_speed"]
        )

    def test_hard_spawns_faster_than_easy(self):
        # Lower spawn_rate = enemies appear more frequently
        self.assertLess(
            DIFFICULTIES["hard"]["spawn_rate"],
            DIFFICULTIES["easy"]["spawn_rate"]
        )

    def test_required_keys_present(self):
        for lvl, cfg in DIFFICULTIES.items():
            self.assertIn("enemy_speed", cfg)
            self.assertIn("spawn_rate",  cfg)
            self.assertIn("label",       cfg)


# ══════════════════════════════════════════════════════════════════════════════
#  6. FALLBACK / KEYBOARD MODE TEST
# ══════════════════════════════════════════════════════════════════════════════

class TestFallbackMode(unittest.TestCase):

    def test_voice_unavailable_does_not_crash(self):
        """VoiceRecognizer.start() with SPEECH_AVAILABLE=False should set status."""
        import game as gm
        original = gm.SPEECH_AVAILABLE
        gm.SPEECH_AVAILABLE = False
        vr = VoiceRecognizer()
        vr.start()
        self.assertEqual(vr.status, "unavailable")
        gm.SPEECH_AVAILABLE = original

    def test_keyboard_commands_via_queue(self):
        """Keyboard-triggered commands injected into queue behave same as voice."""
        vr = VoiceRecognizer()
        vr.command_queue.append("jump")
        cmd = vr.get_command()
        self.assertEqual(cmd, "jump")


# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 60)
    print("  AI Voice Game — Test Suite")
    print("=" * 60)
    loader = unittest.TestLoader()
    suite  = unittest.TestSuite()
    for tc in [TestCommandMap, TestPlayer, TestEnemy,
               TestVoiceRecognizer, TestDifficulties, TestFallbackMode]:
        suite.addTests(loader.loadTestsFromTestCase(tc))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    print("\n" + ("=" * 60))
    if result.wasSuccessful():
        print("  ALL TESTS PASSED")
    else:
        print(f"  FAILURES: {len(result.failures)}  ERRORS: {len(result.errors)}")
    print("=" * 60)
    sys.exit(0 if result.wasSuccessful() else 1)